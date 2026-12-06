"""Fast contract checks for the association-scoped violations workflow."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.modules.violations.constants import ViolationAction, ViolationStatus
from app.modules.violations.repository import ViolationRepository
from app.modules.violations.schemas import (
    ViolationAdminReviewRequest,
    ViolationBoardDecisionRequest,
    ViolationCreateRequest,
    ViolationMessageRequest,
    ViolatorResponseRequest,
)
from app.modules.violations.service import ViolationService


def test_fine_review_requires_pending_board_but_can_use_the_association_default() -> None:
    review = ViolationAdminReviewRequest(
        offense_count=1,
        action="Fine",
        outcome="Pending Board",
    )
    assert review.fine_amount is None
    with pytest.raises(ValidationError):
        ViolationAdminReviewRequest(
            offense_count=1,
            action="Fine",
            fine_amount="50.00",
            outcome="Rejected",
        )


def test_board_can_only_approve_or_reject() -> None:
    with pytest.raises(ValidationError):
        ViolationBoardDecisionRequest(outcome="Dismissed")


def test_message_requires_content() -> None:
    with pytest.raises(ValidationError):
        ViolationMessageRequest(body=" ", attachment_url="")


def test_homeowner_response_has_only_the_three_supported_options() -> None:
    assert ViolatorResponseRequest(response="Accept").response == "Accept"
    assert ViolatorResponseRequest(response="Discuss with Board").response == "Discuss with Board"
    assert ViolatorResponseRequest(response="Extension").response == "Extension"
    with pytest.raises(ValidationError):
        ViolatorResponseRequest(response="Does Not Accept")


def test_report_requires_picture_and_known_target_only_when_identified() -> None:
    with pytest.raises(ValidationError):
        ViolationCreateRequest(
            knows_violator=True,
            title="Noise",
            category="Noise & Disturbance",
            description="Loud music after quiet hours.",
            proof_url="https://example.test/photo.jpg",
        )
    with pytest.raises(ValidationError):
        ViolationCreateRequest(
            knows_violator=False,
            title="Noise",
            category="Noise & Disturbance",
            description="Loud music after quiet hours.",
            violator_user_id="user-id",
            proof_url="https://example.test/photo.jpg",
        )
    report = ViolationCreateRequest(
        knows_violator=False,
        title="Noise",
        category="Noise & Disturbance",
        description="Loud music after quiet hours.",
        proof_url="https://example.test/photo.jpg",
        audio_url="https://example.test/audio.mp3",
    )
    assert report.violator_user_id is None


def test_report_rejects_an_incident_in_the_future() -> None:
    with pytest.raises(ValidationError):
        ViolationCreateRequest(
            knows_violator=False,
            title="Noise",
            category="Noise & Disturbance",
            description="Loud music after quiet hours.",
            proof_url="https://example.test/photo.jpg",
            incident_at=datetime.now(UTC) + timedelta(minutes=1),
        )


@pytest.mark.asyncio
async def test_admin_review_uses_the_association_violation_fine_by_default() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="violator-user-id",
        violator_account_id=None,
        display_id="VIO-0001",
        status=ViolationStatus.NEW,
        offense_count=None,
        action=None,
        fine_amount=None,
        admin_notes=None,
    )
    service.repository.get = AsyncMock(return_value=violation)
    service.repository.admin_association_ids = AsyncMock(return_value=["association-id"])
    service.repository.active_account_id_for_user = AsyncMock(return_value="violator-account-id")
    service.repository.default_violation_fine = AsyncMock(return_value=Decimal("100.00"))
    service.repository.session.flush = AsyncMock()
    service.repository.board_account_ids = AsyncMock(return_value=[])
    service.repository.notify_many = AsyncMock()
    admin = SimpleNamespace(
        id="admin-account-id",
        user_id="admin-user-id",
        role=SimpleNamespace(code="admin"),
    )
    payload = ViolationAdminReviewRequest(
        offense_count=1,
        action="Fine",
        outcome="Pending Board",
    )

    await service.admin_review("violation-id", payload, admin)

    assert violation.fine_amount == Decimal("100.00")
    service.repository.default_violation_fine.assert_awaited_once_with("association-id")


@pytest.mark.asyncio
async def test_board_approval_notifies_the_reported_homeowner_without_approval_language() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        display_id="VIO-0002",
        status=ViolationStatus.PENDING_BOARD,
        action=ViolationAction.FINE,
        board_notes=None,
    )
    service.repository.get = AsyncMock(return_value=violation)
    service.repository.member_association_id = AsyncMock(return_value="association-id")
    service.repository.active_account_id_for_user = AsyncMock(return_value="homeowner-account-id")
    service.repository.notify = AsyncMock()
    service.repository.session.flush = AsyncMock()
    board_member = SimpleNamespace(
        id="board-account-id",
        user_id="board-user-id",
        role=SimpleNamespace(code="board_member"),
    )

    await service.board_decision(
        "violation-id", ViolationBoardDecisionRequest(outcome="Approved"), board_member
    )

    assert violation.status == ViolationStatus.APPROVED
    service.repository.notify.assert_awaited_once_with(
        "homeowner-account-id",
        violation,
        "A violation has been filed against you",
        "A violation has been filed against you. Please review it and submit "
        "your response.",
    )


@pytest.mark.asyncio
async def test_board_can_force_accept_a_discussed_fine() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        display_id="VIO-0002",
        status=ViolationStatus.APPROVED,
        action=ViolationAction.FINE,
        violator_response="Discuss with Board",
        responded_at=None,
    )
    service.repository.get = AsyncMock(return_value=violation)
    service.repository.member_association_id = AsyncMock(return_value="association-id")
    service.repository.active_account_id_for_user = AsyncMock(return_value="homeowner-account-id")
    service.repository.notify = AsyncMock()
    service.repository.session.flush = AsyncMock()
    board_member = SimpleNamespace(
        id="board-account-id",
        user_id="board-user-id",
        role=SimpleNamespace(code="board_member"),
    )

    await service.force_accept("violation-id", board_member)

    assert violation.violator_response == "Accept"
    assert violation.responded_at is not None
    service.repository.notify.assert_awaited_once_with(
        "homeowner-account-id",
        violation,
        "Violation resolved by the Board",
        "The Board has finalized this violation. The associated fine is now due.",
    )


@pytest.mark.asyncio
async def test_admin_can_waive_a_fine_during_board_discussion() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        display_id="VIO-0002",
        status=ViolationStatus.APPROVED,
        action=ViolationAction.FINE,
        fine_amount=Decimal("100.00"),
        fine_applied=False,
        violator_response="Discuss with Board",
    )
    service.repository.get = AsyncMock(return_value=violation)
    service.repository.admin_association_ids = AsyncMock(return_value=["association-id"])
    service.repository.active_account_id_for_user = AsyncMock(return_value="homeowner-account-id")
    service.repository.board_account_ids = AsyncMock(return_value=["board-account-id"])
    service.repository.notify_many = AsyncMock()
    service.repository.session.flush = AsyncMock()
    admin = SimpleNamespace(id="admin-account-id", user_id="admin-user-id", role=SimpleNamespace(code="admin"))

    await service.waive_after_discussion("violation-id", admin)

    assert violation.action == ViolationAction.WAIVE_OFF
    assert violation.fine_amount is None
    assert violation.violator_response == "Discuss with Board"
    recipients = service.repository.notify_many.await_args.args[0]
    assert set(recipients) == {"reporter-account-id", "homeowner-account-id", "board-account-id"}


@pytest.mark.asyncio
@pytest.mark.parametrize("response,fine_applied", [("Accept", False), ("Discuss with Board", True), (None, False)])
async def test_admin_cannot_waive_an_accepted_applied_or_undiscussed_fine(response: str | None, fine_applied: bool) -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        status=ViolationStatus.APPROVED,
        action=ViolationAction.FINE,
        fine_applied=fine_applied,
        violator_response=response,
    )
    service.repository.get = AsyncMock(return_value=violation)
    service.repository.admin_association_ids = AsyncMock(return_value=["association-id"])
    admin = SimpleNamespace(id="admin-account-id", user_id="admin-user-id", role=SimpleNamespace(code="admin"))

    with pytest.raises(HTTPException) as error:
        await service.waive_after_discussion("violation-id", admin)

    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_homeowner_can_accept_after_discussing_with_the_board() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        display_id="VIO-0002",
        status=ViolationStatus.APPROVED,
        action=ViolationAction.FINE,
        violator_response="Discuss with Board",
        responded_at=None,
    )
    service.repository.get = AsyncMock(return_value=violation)
    service.repository.board_account_ids = AsyncMock(return_value=["board-account-id"])
    service.repository.notify = AsyncMock()
    service.repository.notify_many = AsyncMock()
    service.repository.session.flush = AsyncMock()
    homeowner = SimpleNamespace(
        id="homeowner-account-id",
        user_id="homeowner-user-id",
        role=SimpleNamespace(code="homeowner"),
    )

    await service.respond("violation-id", "Accept", homeowner)

    assert violation.violator_response == "Accept"
    assert violation.responded_at is not None
    service.repository.notify.assert_awaited_once_with(
        "reporter-account-id",
        violation,
        "Response to VIO-0002",
        "The reported homeowner submitted a response.",
    )
    service.repository.notify_many.assert_awaited_once_with(
        ["board-account-id"],
        violation,
        "Response to VIO-0002",
        "The reported homeowner submitted a response.",
        "homeowner-account-id",
    )


@pytest.mark.asyncio
async def test_closed_discussion_rejects_new_messages() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        display_id="VIO-0002",
        status=ViolationStatus.APPROVED,
        violator_response="Accept",
    )
    service.repository.get = AsyncMock(return_value=violation)
    homeowner = SimpleNamespace(
        id="homeowner-account-id",
        user_id="homeowner-user-id",
        role=SimpleNamespace(code="homeowner"),
    )

    with pytest.raises(HTTPException) as error:
        await service.send_message(
            "violation-id",
            ViolationMessageRequest(body="Can we continue this discussion?"),
            homeowner,
        )

    assert error.value.status_code == 409
    assert error.value.detail == "This violation discussion is closed."


@pytest.mark.asyncio
async def test_waived_discussion_rejects_new_messages() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        status=ViolationStatus.APPROVED,
        action=ViolationAction.WAIVE_OFF,
        violator_response="Discuss with Board",
    )
    service.repository.get = AsyncMock(return_value=violation)
    homeowner = SimpleNamespace(
        id="homeowner-account-id",
        user_id="homeowner-user-id",
        role=SimpleNamespace(code="homeowner"),
    )

    with pytest.raises(HTTPException) as error:
        await service.send_message("violation-id", ViolationMessageRequest(body="Follow-up"), homeowner)

    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_homeowner_discussion_message_notifies_active_board_members() -> None:
    service = ViolationService(AsyncMock())
    violation = SimpleNamespace(
        id="violation-id",
        association_id="association-id",
        reporter_account_id="reporter-account-id",
        violator_user_id="homeowner-user-id",
        display_id="VIO-0002",
        status=ViolationStatus.APPROVED,
        action=ViolationAction.FINE,
        violator_response="Discuss with Board",
    )
    persisted_message = {
        "id": "message-id",
        "violation_id": "violation-id",
        "sender_account_id": "homeowner-account-id",
        "body": "I am available on Friday.",
        "attachment_url": None,
    }
    service.repository.get = AsyncMock(return_value=violation)
    service.repository.active_account_id_for_user = AsyncMock(
        return_value="homeowner-account-id"
    )
    service.repository.board_account_ids = AsyncMock(
        return_value=["board-account-id"]
    )
    service.repository.add_message = MagicMock()
    service.repository.session.flush = AsyncMock()
    service.repository.message_row = AsyncMock(return_value=persisted_message)
    service.repository.notify_many = AsyncMock()
    homeowner = SimpleNamespace(
        id="homeowner-account-id",
        user_id="homeowner-user-id",
        role=SimpleNamespace(code="homeowner"),
    )

    event = await service.send_message(
        "violation-id",
        ViolationMessageRequest(body="I am available on Friday."),
        homeowner,
    )

    assert event.message == persisted_message
    assert event.recipient_account_ids == {
        "reporter-account-id",
        "homeowner-account-id",
        "board-account-id",
    }
    notified_accounts, notified_violation, title, body, sender_account_id = (
        service.repository.notify_many.await_args.args
    )
    assert set(notified_accounts) == event.recipient_account_ids
    assert notified_violation is violation
    assert title == "New message: VIO-0002"
    assert body == "There is a new message on a violation."
    assert sender_account_id == "homeowner-account-id"


@pytest.mark.asyncio
async def test_homeowner_cannot_respond_to_a_waived_off_violation() -> None:
    service = ViolationService(AsyncMock())
    service.repository.get = AsyncMock(
        return_value=SimpleNamespace(
            id="violation-id",
            reporter_account_id="reporter-account-id",
            violator_user_id="homeowner-user-id",
            status=ViolationStatus.APPROVED,
            action=ViolationAction.WAIVE_OFF,
        )
    )
    homeowner = SimpleNamespace(
        id="homeowner-account-id",
        user_id="homeowner-user-id",
        role=SimpleNamespace(code="homeowner"),
    )

    with pytest.raises(HTTPException) as error:
        await service.respond("violation-id", "Accept", homeowner)

    assert getattr(error.value, "status_code", None) == 403


@pytest.mark.asyncio
async def test_eligible_residents_require_an_active_account() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.mappings.return_value.all.return_value = []
    session.execute.return_value = result

    await ViolationRepository(session).eligible_residents(
        association_id="association-id",
        reporter_user_id="reporter-user-id",
        reporter_unit_id="reporter-unit-id",
    )

    statement = str(session.execute.await_args.args[0])
    assert "JOIN accounts ac ON ac.user_id = ud.user_id AND ac.status = :status" in statement
    assert "LEFT JOIN accounts ac" not in statement
    assert "r.code IN" in statement


@pytest.mark.asyncio
async def test_homeowner_dues_only_include_accepted_fine_violations() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.mappings.return_value.all.return_value = []
    session.execute.return_value = result

    await ViolationRepository(session).active_fine_rows_for_homeowner("homeowner-user-id")

    statement = str(session.execute.await_args.args[0])
    assert "status = 'Approved'" in statement
    assert "action = 'Fine'" in statement
    assert "violator_response = 'Accept'" in statement
    assert "COALESCE(fine_applied, 0) = 0" in statement


@pytest.mark.asyncio
async def test_homeowner_sees_open_reports_against_them() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.mappings.return_value.all.return_value = []
    session.execute.return_value = result

    await ViolationRepository(session).list_rows(
        association_id="association-id",
        scope="against_me",
        account_id="homeowner-account-id",
        user_id="homeowner-user-id",
    )

    statement = str(session.execute.await_args.args[0])
    assert "v.violator_user_id = :user_id" in statement
    assert "v.status IN ('New', 'Pending Board', 'Approved')" in statement


@pytest.mark.asyncio
async def test_board_member_cannot_decide_a_violation_against_them() -> None:
    service = ViolationService(AsyncMock())
    service.repository.get = AsyncMock(
        return_value=SimpleNamespace(
            id="violation-id",
            association_id="association-id",
            reporter_account_id="reporter-account-id",
            violator_user_id="board-user-id",
            status=ViolationStatus.PENDING_BOARD,
        )
    )
    service.repository.member_association_id = AsyncMock(return_value="association-id")
    board_member = SimpleNamespace(
        id="board-account-id",
        user_id="board-user-id",
        role=SimpleNamespace(code="board_member"),
    )

    with pytest.raises(HTTPException) as error:
        await service.board_decision(
            "violation-id",
            ViolationBoardDecisionRequest(outcome="Approved"),
            board_member,
        )

    assert error.value.status_code == 403


def test_violation_routes_are_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app.main import app

    paths = app.openapi()["paths"]
    routes = {(method.upper(), path) for path, operations in paths.items() for method in operations}
    assert {
        ("GET", "/api/violations/eligible-residents"),
        ("GET", "/api/violations"),
        ("POST", "/api/violations"),
        ("GET", "/api/violations/dues"),
        ("GET", "/api/violations/{violation_id}"),
        ("GET", "/api/violations/{violation_id}/fine-default"),
        ("PATCH", "/api/violations/{violation_id}/admin-review"),
        ("PATCH", "/api/violations/{violation_id}/waive-after-discussion"),
        ("PATCH", "/api/violations/{violation_id}/board-decision"),
        ("PATCH", "/api/violations/{violation_id}/force-accept"),
        ("POST", "/api/violations/{violation_id}/response"),
        ("GET", "/api/violations/{violation_id}/messages"),
        ("POST", "/api/violations/{violation_id}/messages"),
    } <= routes
