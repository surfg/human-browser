"""Minimal Chrome DevTools Protocol client.

Sends direct commands and dispatches events without enabling Runtime automatically.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging

from websockets.asyncio.client import connect

log = logging.getLogger("human_browser.cdp")


class CDPError(RuntimeError):
    pass


class CDPSession:
    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self._ws = None
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._reader: asyncio.Task | None = None
        self.on_event = None  # callable(method, params) for CDP events

    @property
    def alive(self) -> bool:
        return self._ws is not None and self._reader is not None and not self._reader.done()

    async def connect(self) -> None:
        self._ws = await connect(self.ws_url, max_size=None, open_timeout=10)
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                if "method" in msg and self.on_event:
                    try:
                        self.on_event(msg["method"], msg.get("params", {}))
                    except Exception as e:
                        log.warning("event handler failed: %s", e)
                    continue
                fut = self._pending.pop(msg.get("id"), None) if "id" in msg else None
                if fut and not fut.done():
                    if "error" in msg:
                        fut.set_exception(CDPError(msg["error"].get("message", str(msg["error"]))))
                    else:
                        fut.set_result(msg.get("result", {}))
        except Exception as e:  # connection closed
            log.debug("cdp reader stopped: %s", e)
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(CDPError("CDP connection closed"))
            self._pending.clear()

    def fail_pending(self, err: Exception) -> None:
        """Cancel pending commands, for example when a JavaScript dialog blocks them."""
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(err)

    async def send(self, method: str, timeout: float = 30, **params) -> dict:
        if not self.alive:
            raise CDPError("CDP session is not connected")
        mid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        try:
            try:
                await self._ws.send(json.dumps({"id": mid, "method": method, "params": params}))
            except Exception as e:
                raise CDPError(f"CDP send failed: {e}") from e
            try:
                return await asyncio.wait_for(fut, timeout)
            except asyncio.TimeoutError as e:
                raise CDPError(f"{method}: no response after {timeout:.0f} s; the page may have an open "
                               f"alert/confirm dialog (close it using handle_dialog) "
                               f"or the tab may be in the background") from e
        finally:
            self._pending.pop(mid, None)

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()
        if self._reader is not None:
            self._reader.cancel()
        self._ws = None
