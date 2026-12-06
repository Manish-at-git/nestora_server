"""Contract checks for dues that include accepted violation fines."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.constants import RoleCode
from app.modules.wallet.schemas import PayDuesRequest
from app.modules.wallet.repository import WalletRepository
from app.modules.wallet.service import WalletService


@pytest.mark.asyncio
async def test_wallet_transactions_query_loads_only_the_requested_batch() -> None:
    session = AsyncMock()
    result = MagicMock()
    result.mappings.return_value.all.return_value = [{"id": "transaction-id"}]
    session.execute.return_value = result

    rows = await WalletRepository(session).transactions("wallet-id", limit=10, offset=20)

    statement, params = session.execute.await_args.args
    assert "ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset" in str(statement)
    assert params == {"wallet_id": "wallet-id", "limit": 10, "offset": 20}
    assert rows == [{"id": "transaction-id"}]


@pytest.mark.asyncio
async def test_paying_dues_settles_each_accepted_violation_fine_once() -> None:
    service = WalletService(AsyncMock())
    service.repository.wallet = AsyncMock(
        return_value={"id": "wallet-id", "balance": Decimal("300.00"), "security_pin": "1234"}
    )
    service.repository.assessment_amount = AsyncMock(
        return_value=SimpleNamespace(amount=Decimal("100.00"))
    )
    service.repository.dues_paid_this_month = AsyncMock(return_value=False)
    service.repository.active_violation_fines = AsyncMock(
        return_value=[{"id": "violation-id", "display_id": "VIO-0005", "fine_amount": Decimal("50.00")}]
    )
    service.repository.update_balance = AsyncMock()
    service.repository.add_transaction = AsyncMock(side_effect=["maintenance-transaction", "violation-transaction"])
    service.repository.mark_violation_fine_paid = AsyncMock()
    account = SimpleNamespace(
        id="account-id",
        user_id="homeowner-user-id",
        role=SimpleNamespace(code=RoleCode.HOMEOWNER),
    )

    result = await service.pay_dues(
        account,
        PayDuesRequest(amount=Decimal("150.00"), pin="1234"),
    )

    assert result["balance"] == Decimal("150.00")
    service.repository.update_balance.assert_awaited_once_with("wallet-id", Decimal("-150.00"))
    service.repository.active_violation_fines.assert_awaited_once_with("homeowner-user-id", for_update=True)
    service.repository.mark_violation_fine_paid.assert_awaited_once_with(
        "violation-id", "violation-transaction"
    )


@pytest.mark.asyncio
async def test_multiple_accepted_violation_fines_are_added_to_dues() -> None:
    service = WalletService(AsyncMock())
    service.repository.wallet = AsyncMock(
        return_value={"id": "wallet-id", "balance": Decimal("500.00"), "security_pin": "1234"}
    )
    service.repository.assessment_amount = AsyncMock(
        return_value=SimpleNamespace(amount=Decimal("100.00"))
    )
    service.repository.dues_paid_this_month = AsyncMock(return_value=False)
    service.repository.active_violation_fines = AsyncMock(
        return_value=[
            {"id": "violation-one", "display_id": "VIO-0005", "fine_amount": Decimal("50.00")},
            {"id": "violation-two", "display_id": "VIO-0006", "fine_amount": Decimal("75.00")},
        ]
    )
    service.repository.update_balance = AsyncMock()
    service.repository.add_transaction = AsyncMock(
        side_effect=["maintenance-transaction", "violation-one-transaction", "violation-two-transaction"]
    )
    service.repository.mark_violation_fine_paid = AsyncMock()
    account = SimpleNamespace(
        id="account-id",
        user_id="homeowner-user-id",
        role=SimpleNamespace(code=RoleCode.HOMEOWNER),
    )

    await service.pay_dues(
        account,
        PayDuesRequest(amount=Decimal("225.00"), pin="1234"),
    )

    service.repository.update_balance.assert_awaited_once_with("wallet-id", Decimal("-225.00"))
    assert service.repository.mark_violation_fine_paid.await_args_list[0].args == (
        "violation-one", "violation-one-transaction"
    )
    assert service.repository.mark_violation_fine_paid.await_args_list[1].args == (
        "violation-two", "violation-two-transaction"
    )
