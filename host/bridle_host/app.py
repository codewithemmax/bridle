"""FastAPI app: the /ws WebSocket for the browser and /api for the Connect screen.
Run: cd host && .venv/bin/uvicorn bridle_host.app:app --port 8000"""
from __future__ import annotations

import contextlib
import json
from typing import AsyncIterator

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from . import config
from .bridge.attacks import AttackRunner
from .bridge.ws import Hub


def create_app(hub: Hub | None = None) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        h = hub or Hub(config.load())
        app.state.hub = h
        app.state.attacks = AttackRunner(h)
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
