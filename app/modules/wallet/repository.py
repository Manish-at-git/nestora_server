import uuid
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.associations.assessment import AssessmentAmount, resolve_assessment_amount


class WalletRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def maintenance_payees(self, account_id: str) -> list[dict]:
        result = await self.session.execute(
            text(
                "SELECT a.name AS association_name, ba.account_holder_name, ba.upi_id, ba.is_default "
                "FROM accounts ac JOIN user_details ud ON ud.user_id = ac.user_id AND ud.is_deleted = 0 "
                "LEFT JOIN units u ON u.id = ud.unit_id "
                "LEFT JOIN blocks b ON b.id = u.block_id "
                "JOIN associations a ON a.id = COALESCE(ud.association_id, b.association_id) "
                "JOIN association_bank_accounts ba ON ba.association_id = a.id "
                "WHERE ac.account_id = :account_id AND COALESCE(ba.is_deleted, 0) = 0 "
                "AND ba.status = 'Active' ORDER BY ba.is_default DESC, ba.id"
            ),
            {"account_id": account_id},
        )
        return [dict(row) for row in result.mappings().all()]

    async def wallet(self, account_id: str, for_update: bool = False) -> dict | None:
        query = (
            "SELECT id, balance, reward_points, security_pin FROM wallets "
            "WHERE account_id = :account_id AND COALESCE(is_deleted, 0) = 0"
        )
        if for_update:
            query += " FOR UPDATE"
        row = (await self.session.execute(text(query), {"account_id": account_id})).mappings().first()
        return dict(row) if row else None

    async def transactions(self, wallet_id: str, limit: int | None = None, offset: int = 0) -> list[dict]:
        query = (
            "SELECT id, type, amount, status, description, created_at FROM wallet_transactions "
            "WHERE wallet_id = :wallet_id AND COALESCE(is_deleted, 0) = 0 "
            "ORDER BY created_at DESC, id DESC"
        )
        params: dict[str, object] = {"wallet_id": wallet_id}
        if limit is not None:
            query += " LIMIT :limit OFFSET :offset"
            params.update({"limit": limit, "offset": offset})
        result = await self.session.execute(
            text(query),
            params,
        )
        return [dict(row) for row in result.mappings().all()]

    async def account_id_by_email(self, email: str) -> str | None:
        return await self.session.scalar(
            text("SELECT account_id FROM accounts WHERE LOWER(email) = :email AND status = 'active' LIMIT 1"),
            {"email": email.lower()},
        )

    async def update_balance(self, wallet_id: str, amount: object) -> None:
        await self.session.execute(
            text("UPDATE wallets SET balance = balance + :amount WHERE id = :wallet_id"),
            {"wallet_id": wallet_id, "amount": amount},
        )

    async def set_pin(self, wallet_id: str, pin: str) -> None:
        await self.session.execute(
            text("UPDATE wallets SET security_pin = :pin WHERE id = :wallet_id"),
            {"wallet_id": wallet_id, "pin": pin},
        )

    async def add_transaction(self, wallet_id: str, payment_type: str, amount: object, description: str) -> str:
        transaction_id = str(uuid.uuid4())
        await self.session.execute(
            text(
                "INSERT INTO wallet_transactions "
                "(id, wallet_id, type, amount, status, description, is_deleted) "
                "VALUES (:id, :wallet_id, :type, :amount, 'Completed', :description, 0)"
            ),
            {"id": transaction_id, "wallet_id": wallet_id, "type": payment_type, "amount": amount, "description": description},
        )
        return transaction_id

    async def dues_paid_this_month(self, wallet_id: str) -> bool:
        return bool(
            await self.session.scalar(
                text(
                    "SELECT id FROM wallet_transactions WHERE wallet_id = :wallet_id "
                    "AND type IN ('Debit', 'UPI') AND description = 'Maintenance Dues Paid' "
                    "AND COALESCE(is_deleted, 0) = 0 AND created_at >= DATE_FORMAT(CURRENT_DATE, '%Y-%m-01') LIMIT 1"
                ),
                {"wallet_id": wallet_id},
            )
        )

    async def assessment_amount(self, account_id: str) -> AssessmentAmount | None:
        """Load the resident's rate from the association and unit, not from the client."""
        row = (
            await self.session.execute(
                text(
                    "SELECT ar.default_amount, ar.is_advanced_enabled, "
                    "ar.owner_occupied_amount, ar.rented_amount, COALESCE(u.is_rented, 0) AS is_rented "
                    "FROM accounts ac "
                    "JOIN user_details ud ON ud.user_id = ac.user_id AND ud.is_deleted = 0 "
                    "LEFT JOIN units u ON u.id = ud.unit_id "
                    "LEFT JOIN blocks b ON b.id = u.block_id "
                    "LEFT JOIN associations a ON a.id = COALESCE(ud.association_id, b.association_id) "
                    "LEFT JOIN assessment_rules ar ON ar.association_id = a.id "
                    "WHERE ac.account_id = :account_id LIMIT 1"
                ),
                {"account_id": account_id},
            )
        ).mappings().first()
        if row is None or row["default_amount"] is None:
            return None
        return resolve_assessment_amount(
            default_amount=Decimal(row["default_amount"]),
            advanced_enabled=bool(row["is_advanced_enabled"]),
            owner_occupied_amount=(
                Decimal(row["owner_occupied_amount"])
                if row["owner_occupied_amount"] is not None
                else None
            ),
            rented_amount=(
                Decimal(row["rented_amount"])
                if row["rented_amount"] is not None
                else None
            ),
            is_rented=bool(row["is_rented"]),
        )

    async def active_violation_fines(self, homeowner_user_id: str, for_update: bool = False) -> list[dict]:
        """Return accepted, unpaid Fine violations for a homeowner."""
        query = (
            "SELECT id, display_id, fine_amount FROM violations "
            "WHERE violator_user_id = :homeowner_user_id AND status = 'Approved' "
            "AND action = 'Fine' AND violator_response = 'Accept' "
            "AND COALESCE(fine_applied, 0) = 0 ORDER BY created_at ASC"
        )
        if for_update:
            query += " FOR UPDATE"
        result = await self.session.execute(text(query), {"homeowner_user_id": homeowner_user_id})
        return [dict(row) for row in result.mappings().all()]

    async def mark_violation_fine_paid(self, violation_id: str, transaction_id: str) -> None:
        await self.session.execute(
            text(
                "UPDATE violations SET fine_applied = 1, fine_transaction_id = :transaction_id "
                "WHERE id = :violation_id AND COALESCE(fine_applied, 0) = 0"
            ),
            {"violation_id": violation_id, "transaction_id": transaction_id},
        )
