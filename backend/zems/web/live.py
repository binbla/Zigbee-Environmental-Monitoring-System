import asyncio
import logging
from contextlib import suppress

import psycopg
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from starlette.concurrency import run_in_threadpool

from .auth import COOKIE, lookup_user, valid_origin
from .queries import snapshot


log = logging.getLogger("zems.web.live")
router = APIRouter()


class Live:
    def __init__(self, engine, preferences):
        self.preferences = preferences
        self.engine = engine
        self.listeners = set()
        self.pending = asyncio.Event()
        self.connected = False
        self.connection_url = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)

    def read(self):
        with self.engine.connect() as connection:
            return snapshot(connection.execution_options(isolation_level="REPEATABLE READ"), self.preferences.current)

    async def listen(self):
        while True:
            try:
                connection = await psycopg.AsyncConnection.connect(
                    self.connection_url, autocommit=True, connect_timeout=4,
                )
                async with connection:
                    await connection.execute("LISTEN zems_changed")
                    self.connected = True
                    self.pending.set()
                    async for _ in connection.notifies():
                        self.pending.set()
            except (OSError, psycopg.Error) as error:
                log.warning("Realtime listener interrupted (%s)", type(error).__name__)
            finally:
                self.connected = False
            await asyncio.sleep(2)

    async def distribute(self):
        while True:
            await self.pending.wait()
            self.pending.clear()
            await asyncio.sleep(0.2)
            if not self.listeners:
                continue
            try:
                data = await run_in_threadpool(self.read)
            except Exception:
                log.exception("Could not read the realtime snapshot")
                continue
            for queue in tuple(self.listeners):
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(data)


@router.websocket("/api/v1/live")
async def live_socket(socket: WebSocket):
    view = socket.app.state.live
    token = socket.cookies.get(COOKIE)

    def authorized():
        with view.engine.connect() as connection:
            return lookup_user(connection, token) is not None

    if not valid_origin(socket) or not await run_in_threadpool(authorized):
        await socket.close(code=1008)
        return
    await socket.accept()
    queue = asyncio.Queue(maxsize=1)
    view.listeners.add(queue)
    disconnect = asyncio.create_task(socket.receive())
    waiting = None
    try:
        data = await run_in_threadpool(view.read)
        while True:
            if not await run_in_threadpool(authorized):
                await socket.close(code=1008)
                return
            await asyncio.wait_for(socket.send_json({
                "type": "snapshot", "realtime": view.connected, "data": jsonable_encoder(data),
            }), timeout=5)
            waiting = asyncio.create_task(queue.get())
            ready, _ = await asyncio.wait(
                (disconnect, waiting), timeout=view.preferences.current.ws_idle_refresh_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if disconnect in ready:
                return
            if waiting in ready:
                data = waiting.result()
            else:
                waiting.cancel()
                with suppress(asyncio.CancelledError):
                    await waiting
                data = await run_in_threadpool(view.read)
    except (TimeoutError, WebSocketDisconnect, OSError):
        pass
    finally:
        view.listeners.discard(queue)
        disconnect.cancel()
        if waiting:
            waiting.cancel()
        await asyncio.gather(disconnect, *([waiting] if waiting else []), return_exceptions=True)
