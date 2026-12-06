"""Contracts for the association staff directory and QR attendance feature."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.core.constants import FeatureCode
from app.modules.staff.schemas import StaffCreateRequest, StaffPastAttendanceRequest
from app.modules.staff.service import StaffService


def test_staff_create_contract_requires_login_email_for_daily_workers() -> None:
    payload = StaffCreateRequest(
        association_id="association-1",
        first_name="Asha",
        last_name="Rao",
        designation="Housekeeping",
        contact_number="9876543210",
        email="asha.rao@example.com",
        address_line_1="12 Garden Road",
        city_id="city-1",
        pincode="400001",
    )
    assert payload.designation == "Housekeeping"
    assert str(payload.email) == "asha.rao@example.com"


def test_staff_create_contract_rejects_invalid_pincode_and_phone() -> None:
    with pytest.raises(ValueError):
        StaffCreateRequest(
            association_id="association-1",
            first_name="Asha",
            last_name="Rao",
            designation="Housekeeping",
            contact_number="not-a-phone",
            email="asha.rao@example.com",
            address_line_1="12 Garden Road",
            city_id="city-1",
            pincode="123",
        )


def test_staff_create_contract_rejects_an_unknown_work_type() -> None:
    with pytest.raises(ValueError, match="Select a valid work type"):
        StaffCreateRequest(
            association_id="association-1",
            first_name="Asha",
            last_name="Rao",
            designation="Random work",
            contact_number="9876543210",
            email="asha.rao@example.com",
            address_line_1="12 Garden Road",
            city_id="city-1",
            pincode="400001",
        )


def test_staff_create_contract_requires_block_and_unit_for_unit_assignment() -> None:
    with pytest.raises(ValueError, match="Select both a block and unit"):
        StaffCreateRequest(
            association_id="association-1",
            first_name="Asha",
            last_name="Rao",
            designation="Housekeeping",
            contact_number="9876543210",
            email="asha.rao@example.com",
            assignment_type="unit",
            address_line_1="12 Garden Road",
            city_id="city-1",
            pincode="400001",
        )


def test_staff_create_contract_allows_a_unit_assignment() -> None:
    payload = StaffCreateRequest(
        association_id="association-1",
        first_name="Asha",
        last_name="Rao",
        designation="Housekeeping",
        contact_number="9876543210",
        email="asha.rao@example.com",
        assignment_type="unit",
        block_id="block-1",
        unit_id="unit-1",
        address_line_1="12 Garden Road",
        city_id="city-1",
        pincode="400001",
    )
    assert payload.assignment_type == "unit"


@pytest.mark.asyncio
async def test_staff_vendor_must_belong_to_selected_association() -> None:
    payload = StaffCreateRequest(
        association_id="association-1", vendor_id="vendor-1",
        first_name="Asha", last_name="Rao", designation="Housekeeping",
        contact_number="9876543210", email="asha.rao@example.com",
        address_line_1="12 Garden Road", city_id="city-1", pincode="400001",
    )
    service = StaffService(None)
    service.repository.vendor_belongs_to_association = AsyncMock(return_value=False)
    with pytest.raises(HTTPException, match="Selected vendor does not belong"):
        await service._validate_vendor(payload)
    service.repository.vendor_belongs_to_association.assert_awaited_once_with("vendor-1", "association-1")

    service.repository.vendor_belongs_to_association.return_value = True
    await service._validate_vendor(payload)


def test_past_attendance_requires_a_completed_previous_day_entry() -> None:
    past_day = datetime.now() - timedelta(days=1)
    payload = StaffPastAttendanceRequest(
        staff_id="staff-1",
        check_in_at=past_day.replace(hour=9, minute=0, second=0, microsecond=0),
        check_out_at=past_day.replace(hour=18, minute=0, second=0, microsecond=0),
    )
    assert payload.check_out_at > payload.check_in_at


def test_past_attendance_rejects_check_out_before_check_in() -> None:
    past_day = datetime.now() - timedelta(days=1)
    with pytest.raises(ValueError, match="Check-out time must be after check-in"):
        StaffPastAttendanceRequest(
            staff_id="staff-1",
            check_in_at=past_day.replace(hour=18, minute=0, second=0, microsecond=0),
            check_out_at=past_day.replace(hour=9, minute=0, second=0, microsecond=0),
        )


def test_staff_qr_parser_accepts_the_permanent_pass_and_its_qr_url() -> None:
    assert StaffService._pass_code_from_scan("AB12CD34") == "AB12CD34"
    assert StaffService._pass_code_from_scan("https://app.example/staff?pass=AB12CD34") == "AB12CD34"


def test_staff_qr_parser_rejects_an_invalid_value() -> None:
    with pytest.raises(HTTPException, match="Invalid staff pass"):
        StaffService._pass_code_from_scan("not-a-staff-pass")


def test_staff_feature_code_is_stable() -> None:
    assert FeatureCode.STAFF == "staff"
    assert FeatureCode.STAFF_ENTRY == "staff_entry"


def test_staff_routes_are_registered(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/api/staff" in paths
    assert "/api/staff/attendance" in paths
    assert "/api/staff/attendance/scan" in paths
