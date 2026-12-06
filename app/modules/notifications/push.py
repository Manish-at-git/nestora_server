"""Expo Push Service delivery for account-scoped inbox notifications."""

import asyncio
import hashlib
import json
import logging
from collections.abc import Iterable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings

logger = logging.getLogger("nestora.server.notifications.push")
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
ANDROID_SOUND_CHANNEL = "nestora-alerts"
ANDROID_SILENT_CHANNEL = "nestora-alerts-silent"


def _send_batch(messages: list[dict[str, Any]], headers: dict[str, str]) -> dict[str, Any]:
    """Send one bounded batch without blocking the async request loop."""
    request = Request(
        EXPO_PUSH_URL,
        data=json.dumps(messages).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urlopen(request, timeout=5.0) as response:
        return json.loads(response.read().decode("utf-8"))


async def _send_batch_async(
    messages: list[dict[str, Any]],
    headers: dict[str, str],
) -> dict[str, Any]:
    """Run the standard-library HTTP request outside the event loop."""
    return await asyncio.to_thread(_send_batch, messages, headers)


def hash_push_token(token: str) -> str:
    """Keep token lookups indexed without exposing tokens in database keys."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def send_push_notifications(
    session: AsyncSession,
    deliveries: Iterable[tuple[str, dict[str, Any]]],
) -> None:
    """Send each persisted inbox notification to that account's active devices."""
    pending: list[tuple[dict[str, Any], str]] = []
    for account_id, notification in deliveries:
        result = await session.execute(
            text(
                "SELECT token_hash, push_token, platform, sound_enabled "
                "FROM notification_push_devices "
                "WHERE account_id = :account_id AND is_active = 1"
            ),
            {"account_id": account_id},
        )
        for row in result.mappings().all():
            device = dict(row)
            message = {
                "to": device["push_token"],
                "title": notification["title"],
                "body": notification.get("message") or "You have a new notification.",
                "priority": "high",
                "channelId": (
                    ANDROID_SOUND_CHANNEL if device["sound_enabled"] else ANDROID_SILENT_CHANNEL
                ),
                "data": {
                    "notificationId": notification["id"],
                    "actionUrl": notification.get("action_url"),
                },
            }
            if device["sound_enabled"]:
                message["sound"] = "default"
            pending.append((message, device["token_hash"]))

    if not pending:
        return

    settings = get_settings()
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if settings.expo_push_access_token:
        headers["Authorization"] = f"Bearer {settings.expo_push_access_token}"

    inactive_hashes: list[str] = []
    try:
        for start in range(0, len(pending), 100):
            batch = pending[start : start + 100]
            result = await _send_batch_async(
                [message for message, _ in batch],
                headers,
            )
            tickets = result.get("data", [])
            for (_, token_hash), ticket in zip(batch, tickets, strict=False):
                details = ticket.get("details") or {}
                if ticket.get("status") == "error":
                    logger.warning(
                        "Expo rejected push ticket: %s",
                        details.get("error", "unknown"),
                    )
                if (
                    ticket.get("status") == "error"
                    and details.get("error") == "DeviceNotRegistered"
                ):
                    inactive_hashes.append(token_hash)
    except (HTTPError, URLError, TimeoutError, ValueError, TypeError):
        logger.exception("Expo push delivery failed; inbox notifications remain available")
        return

    if inactive_hashes:
        for token_hash in inactive_hashes:
            await session.execute(
                text(
                    "UPDATE notification_push_devices SET is_active = 0, "
                    "updated_at = CURRENT_TIMESTAMP WHERE token_hash = :token_hash"
                ),
                {"token_hash": token_hash},
            )
        await session.commit()
