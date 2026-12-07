"""FastAPI app: the /ws WebSocket for the browser and /api for the Connect screen.
Run: cd host && .venv/bin/uvicorn bridle_host.app:app --port 8000"""
from __future__ import annotations

import contextlib
import json
from typing import AsyncIterator

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from . import config
from .audit import AuditStore
from .bridge.attacks import AttackRunner
from .bridge.ws import Hub


def create_app(hub: Hub | None = None) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        h = hub or Hub(config.load())
        app.state.hub = h
        app.state.attacks = AttackRunner(h)
        app.state.audit = AuditStore()
        await h.start()
        try:
            yield
        finally:
            await h.stop()

    app = FastAPI(title="Bridle host", lifespan=lifespan)

    @app.get("/api/health")
    async def health() -> dict:
        return app.state.hub.health()

    @app.get("/api/attacks")
    async def attacks() -> list:
        return app.state.attacks.listing()

    @app.post("/api/attacks/{case_id}/run")
    async def run_attack(case_id: str) -> dict:
        return await app.state.attacks.run(case_id)

    # Audit (U-21, D-74): reads a COPY of gate.log on this computer; nothing here writes to the VM.
    @app.get("/api/audit")
    async def audit_view(limit: int = 200, before: int | None = None) -> dict:
        return app.state.audit.view(max(1, min(limit, 1000)), before)

    @app.post("/api/audit/refresh")
    async def audit_refresh() -> dict:
        return await app.state.audit.refresh()

    @app.post("/api/audit/replay")
    async def audit_replay() -> dict:
        return await app.state.audit.replay()

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        h: Hub = app.state.hub
        await ws.accept()
        await h.join(ws)
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict):
                    await h.handle(msg)
        except WebSocketDisconnect:
            pass
        finally:
            h.leave(ws)

    return app


app = create_app()
