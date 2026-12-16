"""Reusable authenticated WebSocket transport for targeted portal events."""

from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthContext, get_app_settings, get_auth_context
from app.core.responses import success_response
from app.core.security import create_ws_token, utc_now, verify_ws_token
from app.db.session import session_factory
from app.modules.auth.service import AuthService


MessageHandler = Callable[[WebSocket, dict[str, Any]], Awaitable[None]]


class WebSocketManager:
    """Keep connection lifecycle and message delivery in one reusable place."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, websocket: WebSocket, account_id: str) -> None:
        await websocket.accept()
        self._connections[account_id].add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        for account_id, connections in tuple(self._connections.items()):
            connections.discard(websocket)
            if not connections:
                self._connections.pop(account_id, None)

    async def send(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        await websocket.send_json(message)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Send one event to every active connection."""
        for websocket in self._all_connections():
            try:
                await self.send(websocket, message)
            except Exception:
                self.disconnect(websocket)

    async def send_to_accounts(
        self,
        account_ids: Iterable[str],
        message: dict[str, Any],
    ) -> None:
        """Deliver one event only to authenticated accounts selected by the domain."""
        sockets = {
            websocket
            for account_id in set(account_ids)
            for websocket in self._connections.get(account_id, ())
        }
        for websocket in sockets:
            try:
                await self.send(websocket, message)
            except Exception:
                self.disconnect(websocket)

    def _all_connections(self) -> set[WebSocket]:
        return {
            websocket
            for connections in self._connections.values()
            for websocket in connections
        }


manager = WebSocketManager()
router = APIRouter(tags=["Realtime"])


@router.get("/ws/token")
async def issue_websocket_token(
    context: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Mint a short-lived WebSocket auth token for cross-origin deployments (e.g. Vercel -> Render)."""
    return success_response({"token": create_ws_token(context.account.id, settings)})


async def _authenticate(websocket: WebSocket) -> str:
    """Resolve either the HttpOnly session cookie or a short-lived signed WS token."""
    settings = get_settings()
    raw_token = websocket.cookies.get(settings.session_cookie_name)
    if raw_token:
        async with session_factory() as session:
            auth_session = await AuthService(session, settings).get_authenticated_session(raw_token)
            return auth_session.account.id

    ws_token = websocket.query_params.get("token")
    if ws_token:
        return verify_ws_token(ws_token, settings)

    raise ValueError("Authentication required")


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Authenticate a browser socket and echo a single sample message for connectivity checks."""
    try:
        account_id = await _authenticate(websocket)
    except Exception:
        await websocket.close(code=1008, reason="Authentication required")
        return

    await manager.connect(websocket, account_id)
    try:
        await manager.send(
            websocket,
            {
                "type": "socket.connected",
                "message": "Realtime connection established",
                "account_id": account_id,
            },
        )
        while True:
            payload = await websocket.receive_json()
            if payload.get("type") == "client.sample":
                await manager.send(
                    websocket,
                    {
                        "type": "server.sample",
                        "message": "Sample message received by the server",
                        "received_at": utc_now().isoformat(),
                    },
                )
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)
