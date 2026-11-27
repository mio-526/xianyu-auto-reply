"""Serve the built SPA, HTTP API, uploads and chat WebSockets on Altare PORT."""
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles
from websockets.legacy.client import connect as websocket_connect

ROOT = Path(__file__).resolve().parents[2]
BACKEND = "http://127.0.0.1:8089"
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
               "te", "trailer", "transfer-encoding", "upgrade"}


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=5), trust_env=False) as client:
        app.state.client = client
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/frontend-health")
async def frontend_health():
    return {"success": True}


@app.get("/health")
async def health(request: Request):
    try:
        responses = await asyncio.gather(*(
            request.app.state.client.get(f"http://127.0.0.1:{port}/health", timeout=3)
            for port in (8089, 8090, 8091)
        ))
        ready = all(response.status_code == 200 for response in responses)
    except httpx.HTTPError:
        ready = False
    return JSONResponse({"success": ready}, status_code=200 if ready else 503)


async def proxy(request: Request):
    try:
        length = int(request.headers.get("content-length", "0"))
    except ValueError:
        return JSONResponse({"message": "Invalid Content-Length"}, status_code=400)
    if length > 50 * 1024 * 1024:
        return JSONResponse({"message": "Upload exceeds 50 MiB"}, status_code=413)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 50 * 1024 * 1024:
            return JSONResponse({"message": "Upload exceeds 50 MiB"}, status_code=413)
    headers = [(key, value) for key, value in request.headers.items()
               if key.lower() not in HOP_HEADERS | {"host", "content-length", "x-forwarded-for", "x-real-ip"}]
    headers.extend([("x-real-ip", request.client.host), ("x-forwarded-for", request.client.host)])
    url = BACKEND + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    client = request.app.state.client
    try:
        upstream = await client.send(client.build_request(request.method, url, headers=headers, content=bytes(body)), stream=True)
    except httpx.HTTPError:
        return JSONResponse({"success": False, "message": "后台服务正在启动，请稍后重试"}, status_code=503)
    response = StreamingResponse(upstream.aiter_raw(), status_code=upstream.status_code,
                                 background=BackgroundTask(upstream.aclose))
    response.raw_headers = [(key, value) for key, value in upstream.headers.raw
                            if key.decode().lower() not in HOP_HEADERS]
    return response


for route in ("/api/{path:path}", "/static/{path:path}"):
    app.add_api_route(route, proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])


@app.websocket("/api/{path:path}")
async def socket_proxy(socket: WebSocket, path: str):
    url = "ws://127.0.0.1:8089" + socket.url.path
    if socket.url.query:
        url += "?" + socket.url.query
    headers = [(key, value) for key, value in socket.headers.items()
               if key.lower() not in HOP_HEADERS | {"host", "origin"} and not key.lower().startswith("sec-websocket-")]
    try:
        async with websocket_connect(url, extra_headers=headers, max_size=50 * 1024 * 1024) as upstream:
            await socket.accept()

            async def to_upstream():
                while True:
                    message = await socket.receive()
                    if message["type"] == "websocket.disconnect":
                        return
                    await upstream.send(message.get("text") if message.get("text") is not None else message["bytes"])

            async def to_client():
                async for message in upstream:
                    if isinstance(message, str):
                        await socket.send_text(message)
                    else:
                        await socket.send_bytes(message)

            tasks = {asyncio.create_task(to_upstream()), asyncio.create_task(to_client())}
            try:
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except Exception:
        # Never include upstream URLs containing session tokens in error responses.
        pass
    finally:
        try:
            await socket.close()
        except RuntimeError:
            pass


class SPAFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code == 404 and not Path(path).suffix:
                return FileResponse(ROOT / "frontend/dist/index.html")
            raise


app.mount("/", SPAFiles(directory=ROOT / "frontend/dist", html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "9000")), proxy_headers=False)
