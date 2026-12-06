from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.subscriptions.schemas import SubscriptionPlanRequest
from app.modules.subscriptions.service import SubscriptionService


class _ScalarRows:
    def __init__(self, rows: list[object]) -> None:
        self.rows = rows

    def __iter__(self):
        return iter(self.rows)


@pytest.mark.asyncio
async def test_updating_trial_days_refreshes_associated_end_dates() -> None:
    session = AsyncMock()
    session.flush = AsyncMock()
    associations = [
        SimpleNamespace(subscription_start=date(2026, 11, 17), subscription_end=date(2026, 11, 20)),
        SimpleNamespace(subscription_start=None, subscription_end=date(2026, 11, 20)),
    ]
    session.scalars = AsyncMock(return_value=_ScalarRows(associations))
    service = SubscriptionService(session)
    plan = SimpleNamespace(id="gold", trial_days=3)
    service.repository.get = AsyncMock(return_value=plan)
    service.repository.name_exists = AsyncMock(return_value=False)
    service.repository.code_exists = AsyncMock(return_value=False)
    payload = SubscriptionPlanRequest(
        name="Gold",
        code="GLP",
        country="IN",
        trial_days=365,
    )

    await service.update("gold", payload)

    assert plan.trial_days == 365
    assert associations[0].subscription_end == date(2027, 11, 17)
    assert associations[1].subscription_end == date(2026, 11, 20)
    session.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_resaving_a_plan_repairs_an_obsolete_association_end_date() -> None:
    session = AsyncMock()
    session.flush = AsyncMock()
    association = SimpleNamespace(
        subscription_start=date(2026, 11, 17), subscription_end=date(2026, 11, 20)
    )
    session.scalars = AsyncMock(return_value=_ScalarRows([association]))
    service = SubscriptionService(session)
    plan = SimpleNamespace(id="gold", trial_days=365)
    service.repository.get = AsyncMock(return_value=plan)
    service.repository.name_exists = AsyncMock(return_value=False)
    service.repository.code_exists = AsyncMock(return_value=False)
    payload = SubscriptionPlanRequest(name="Gold", code="GLP", country="IN", trial_days=365)

    await service.update("gold", payload)

    assert association.subscription_end == date(2027, 11, 17)


@pytest.mark.asyncio
async def test_zero_trial_days_clears_associated_end_dates() -> None:
    session = AsyncMock()
    session.flush = AsyncMock()
    association = SimpleNamespace(
        subscription_start=date(2026, 11, 17), subscription_end=date(2026, 11, 20)
    )
    session.scalars = AsyncMock(return_value=_ScalarRows([association]))
    service = SubscriptionService(session)
    plan = SimpleNamespace(id="gold", trial_days=3)
    service.repository.get = AsyncMock(return_value=plan)
    service.repository.name_exists = AsyncMock(return_value=False)
    service.repository.code_exists = AsyncMock(return_value=False)
    payload = SubscriptionPlanRequest(name="Gold", code="GLP", country="IN", trial_days=0)

    await service.update("gold", payload)

    assert association.subscription_end is None
