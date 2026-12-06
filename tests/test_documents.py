"""Contract checks for association, resident, and unit document APIs."""

import asyncio
from datetime import date
from unittest.mock import AsyncMock, MagicMock

from app.modules.documents.schemas import (
    DocumentRequest,
    DocumentUpdateRequest,
    UnitDocumentRequest,
    UnitDocumentUpdateRequest,
)
from app.jobs import unit_document_reminders


def test_document_request_accepts_legacy_fields() -> None:
    payload = DocumentRequest(
        association_id="association-1",
        title="House Rules",
        issue_date=date(2026, 1, 1),
        visibility="Residents",
    )
    assert payload.issue_date == date(2026, 1, 1)
    assert payload.visibility == "Residents"


def test_document_update_does_not_require_association_id() -> None:
    payload = DocumentUpdateRequest(title="Updated Rules")
    assert payload.title == "Updated Rules"


def test_association_document_accepts_reminder_date() -> None:
    payload = DocumentRequest(
        association_id="association-1",
        title="Insurance policy",
        reminder_date=date(2026, 12, 20),
    )
    assert payload.reminder_date == date(2026, 12, 20)
    assert "reminder_before_expiry_days" not in payload.model_dump()


def test_document_routes_are_registered(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/api/admin/documents" in paths
    assert "/api/unit-documents/{document_id}" in paths
    assert "/api/board-visible-unit-documents" in paths
    assert "/api/admin/associations/{association_id}/all-units" in paths


def test_unit_document_request_defaults_to_private_board_visibility() -> None:
    payload = UnitDocumentRequest(name="Title deed", type="Property Document", file_url="https://example.test/deed.pdf")
    assert payload.is_visible_to_board is False


def test_unit_document_update_accepts_replacement_file_details() -> None:
    payload = UnitDocumentUpdateRequest(
        name="Rent Agreement",
        type="Rent Agreement",
        file_url="https://example.test/replacement.pdf",
        file_name="replacement.pdf",
        file_type="PDF",
        file_size_kb=128,
    )
    assert payload.file_name == "replacement.pdf"


def test_unit_document_request_accepts_reminder_date() -> None:
    payload = UnitDocumentRequest(
        name="Insurance",
        type="Property Document",
        reminder_date=date(2026, 12, 1),
    )
    assert payload.reminder_date == date(2026, 12, 1)


def test_unit_reminder_job_reserves_delivery_before_sending(monkeypatch) -> None:
    rows = MagicMock()
    rows.mappings.return_value.all.return_value = [{
        "id": "doc-1", "user_id": "account-1", "association_id": "assoc-1",
        "name": "Insurance",
    }]
    reserved = MagicMock(rowcount=1)
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[rows, reserved, MagicMock()])
    notify = AsyncMock(return_value={"id": "notification-1"})
    monkeypatch.setattr(unit_document_reminders, "create_notification", notify)
    result = asyncio.run(unit_document_reminders.send_due_unit_document_reminders(session, reminder_date=date(2026, 12, 1)))
    assert result == 1
    assert notify.await_args.args[1] == "account-1"

    duplicate = MagicMock(rowcount=0)
    session.execute = AsyncMock(side_effect=[rows, duplicate])
    notify.reset_mock()
    assert asyncio.run(unit_document_reminders.send_due_unit_document_reminders(session, reminder_date=date(2026, 12, 1))) == 0
    notify.assert_not_awaited()
