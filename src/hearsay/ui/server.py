"""
Web UI server: FastAPI + WebSocket.

Read-only window onto a Board. Serves a single HTML page (the Cytoscape graph) and a
WebSocket that pushes the current board snapshot to every connected browser. The kernel
calls `broadcast()` after it applies events, so the graph updates live.

The UI never mutates the board — it only renders snapshots.

Commands: the browser can send a command dict back over the WebSocket. The "Run analysis"
button sends {"cmd": "run"}; the control panel sends claim / justify / retract / goal / reset.
The server forwards each dict to the kernel-provided `on_command` coroutine, which routes on
msg["cmd"]. This is how a human decides WHEN the agents reason — evidence arrives continuously,
but the scheduler only runs when the operator asks.

Auth: if a password is set (constructor arg or HEARSAY_UI_PASSWORD), the page shows a login
gate. POST /login returns a session token; the WebSocket's first frame must carry that token.
With no password the UI is open (local dev) and the first frame is ignored.

Usage (wired by the kernel):
    ui = UIServer(board, on_command=kernel.handle_ui_command)   # reads HEARSAY_UI_PASSWORD
    await ui.start(host="127.0.0.1", port=8000)   # runs uvicorn in the background
    ...
    await ui.broadcast()                            # after board changes
"""
import asyncio
import os
import secrets
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.requests import Request
import uvicorn

from hearsay.ui.snapshot import board_snapshot

_WEB_DIR = Path(__file__).parent / "web"


class UIServer:
    def __init__(self, board, on_command=None, status_provider=None, password=None):
        self.board = board
        # on_command: async callable invoked with the full command dict the browser sends
        # (e.g. {"cmd": "run"} or {"cmd": "claim", ...}). The kernel routes on cmd.
        self.on_command = on_command
        # status_provider: zero-arg callable returning a dict of live kernel status
        # (goal, llm_key_present, last_error) merged into each snapshot. Optional.
        self.status_provider = status_provider
        # password: if set, the UI requires login. Read from HEARSAY_UI_PASSWORD if not given.
        # When None/empty, the UI is open (local dev). Never commit a password.
        self.password = password if password is not None else os.environ.get("HEARSAY_UI_PASSWORD")
        self._tokens: set[str] = set()   # valid session tokens issued at login
        self.app = FastAPI()
        self._clients: set[WebSocket] = set()
        self._server: uvicorn.Server | None = None
        self._register_routes()

    @property
    def auth_required(self) -> bool:
        return bool(self.password)

    def _check_token(self, token) -> bool:
        return (not self.auth_required) or (token in self._tokens)

    def _snapshot(self) -> dict:
        snap = board_snapshot(self.board)
        snap["status"] = self.status_provider() if self.status_provider else {}
        return snap

    def _register_routes(self):
        @self.app.get("/")
        async def index() -> HTMLResponse:
            return HTMLResponse((_WEB_DIR / "index.html").read_text(encoding="utf-8"))

        @self.app.get("/auth")
        async def auth_status() -> JSONResponse:
            # The page asks whether a login is required before showing the gate.
            return JSONResponse({"auth_required": self.auth_required})

        @self.app.post("/login")
        async def login(request: Request) -> JSONResponse:
            body = await request.json()
            supplied = (body or {}).get("password", "")
            # Constant-time comparison to avoid timing leaks.
            if self.auth_required and secrets.compare_digest(str(supplied), str(self.password)):
                token = secrets.token_urlsafe(24)
                self._tokens.add(token)
                return JSONResponse({"ok": True, "token": token})
            if not self.auth_required:
                return JSONResponse({"ok": True, "token": ""})  # open mode
            return JSONResponse({"ok": False}, status_code=401)

        @self.app.websocket("/ws")
        async def ws(websocket: WebSocket):
            await websocket.accept()
            # First frame from the client must be the auth token (empty if open mode).
            if self.auth_required:
                try:
                    first = await websocket.receive_json()
                except Exception:
                    await websocket.close(code=1008)
                    return
                if not self._check_token(first.get("token")):
                    await websocket.send_json({"error": "unauthorized"})
                    await websocket.close(code=1008)
                    return

            self._clients.add(websocket)
            await websocket.send_json(self._snapshot())
            try:
                while True:
                    msg = await websocket.receive_json()
                    await self._handle_command(msg)
            except WebSocketDisconnect:
                pass
            except Exception:
                pass
            finally:
                self._clients.discard(websocket)

    async def _handle_command(self, msg: dict):
        """Pass a command dict from the browser to the kernel's handler. The kernel routes
        on msg['cmd'] (run / claim / justify / retract / reset)."""
        if self.on_command is None or not isinstance(msg, dict):
            return
        if msg.get("cmd"):
            await self.on_command(msg)

    async def broadcast(self):
        """Push the current board snapshot to every connected browser."""
        if not self._clients:
            return
        snapshot = self._snapshot()
        dead = set()
        for client in self._clients:
            try:
                await client.send_json(snapshot)
            except Exception:
                dead.add(client)
        self._clients -= dead

    async def start(self, host: str = "127.0.0.1", port: int = 8000):
        config = uvicorn.Config(self.app, host=host, port=port, log_level="warning")
        self._server = uvicorn.Server(config)
        # Run the server as a background task so the caller's event loop keeps going.
        asyncio.create_task(self._server.serve())
