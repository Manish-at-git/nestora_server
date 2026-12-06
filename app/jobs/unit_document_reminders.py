"""Send one reminder to the uploader of each due unit document."""

from datetime import date
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.service import create_notification


async def send_due_unit_document_reminders(session: AsyncSession, *, reminder_date: date) -> int:
    rows = await session.execute(
        text(
            "SELECT ud.id, ud.user_id, ud.association_id, ud.name "
            "FROM unit_documents ud JOIN accounts a ON a.account_id = ud.user_id "
            "WHERE ud.is_deleted = 0 AND a.status = 'active' AND ud.reminder_date = :reminder_date"
        ),
        {"reminder_date": reminder_date},
    )
    sent = 0
    for document in rows.mappings().all():
        delivery_id = str(uuid4())
        reserved = await session.execute(
            text(
                "INSERT IGNORE INTO unit_document_reminder_deliveries "
                "(id, unit_document_id, account_id, reminder_date) "
                "VALUES (:id, :document_id, :account_id, :reminder_date)"
            ),
            {"id": delivery_id, "document_id": document["id"], "account_id": document["user_id"], "reminder_date": reminder_date},
        )
        if reserved.rowcount != 1:
            continue
        message = f"Reminder for your unit document: {document['name']}."
        notification = await create_notification(
            session, document["user_id"], title="Unit document reminder", message=message,
            notification_type="unit_document_reminder", association_id=document["association_id"],
            entity_type="unit_document", entity_id=document["id"], action_url="/unit-documents",
            metadata={"unit_document_id": document["id"], "reminder_date": reminder_date.isoformat()},
        )
        if notification is None:
            await session.execute(text("DELETE FROM unit_document_reminder_deliveries WHERE id = :id"), {"id": delivery_id})
            continue
        await session.execute(
            text("UPDATE unit_document_reminder_deliveries SET notification_id = :notification_id WHERE id = :id"),
            {"notification_id": notification["id"], "id": delivery_id},
        )
        sent += 1
    return sent
