"""Isolated gateway regression checks; does not connect to production storage."""
import importlib.util
from pathlib import Path
import tempfile
import threading
import time

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import Response
from fastapi.testclient import TestClient
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
dist = ROOT / "frontend/dist"
created_dist = not dist.exists()
if created_dist:
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>gateway-smoke-test</html>")

backend = FastAPI()


@backend.post("/api/echo")
async def echo(request: Request):
    return Response(await request.body(), status_code=201, headers={"set-cookie": "test=1; HttpOnly"})


@backend.websocket("/api/chat")
async def chat(socket: WebSocket):
    await socket.accept()
    await socket.send_text(await socket.receive_text())
    await socket.close()


server = uvicorn.Server(uvicorn.Config(backend, host="127.0.0.1", port=8089, log_level="error"))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
try:
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("Mock backend failed to start")
        time.sleep(.05)
    spec = importlib.util.spec_from_file_location("gateway", ROOT / "deploy/altare/gateway.py")
    gateway = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gateway)
    with TestClient(gateway.app) as client:
        assert client.get("/frontend-health").status_code == 200
        assert client.get("/accounts").status_code == 200
        assert client.get("/missing.js").status_code == 404
        response = client.post("/api/echo", content=b"sample")
        assert response.status_code == 201 and response.content == b"sample"
        assert "test=1" in response.headers["set-cookie"]
        assert client.get("/health").status_code == 503
        assert client.post("/api/echo", headers={"Content-Length": str(51*1024*1024)}).status_code == 413
        with client.websocket_connect("/api/chat") as socket:
            socket.send_text("chat-roundtrip")
            assert socket.receive_text() == "chat-roundtrip"
    print("Gateway passed: SPA, API body/status/cookies, readiness, upload limit, chat WebSocket")
finally:
    server.should_exit = True
    thread.join(timeout=5)
    if created_dist:
        (dist / "index.html").unlink()
        dist.rmdir()
