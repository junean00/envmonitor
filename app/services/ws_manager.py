"""
app/services/ws_manager.py
WebSocket 연결 관리 — 연결 추가/제거 및 브로드캐스트
"""
import json
from typing import Any

from fastapi import WebSocket


class WebSocketManager:
    def __init__(self):
        self._connections: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self._connections.append(ws)
        print(f"[WS] 연결 ({len(self._connections)}명 접속 중)")

    def disconnect(self, ws: WebSocket):
        if ws in self._connections:
            self._connections.remove(ws)
        print(f"[WS] 해제 ({len(self._connections)}명 접속 중)")

    async def broadcast(self, data: dict[str, Any]):
        if not self._connections:
            return

        message = json.dumps(data, ensure_ascii=False, default=str)
        dead: list[WebSocket] = []

        for ws in self._connections:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)

        for ws in dead:
            self.disconnect(ws)

    @property
    def count(self) -> int:
        return len(self._connections)


# 싱글턴
ws_manager = WebSocketManager()
