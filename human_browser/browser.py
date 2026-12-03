"""Control a dedicated Chrome profile over CDP with human-paced input."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import random
import subprocess
import secrets
import socket
import os
import tempfile
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .paths import chrome_binary, private_dir
from .privacy import SAFE_LABEL_JS

from .cdp import CDPError, CDPSession
from .humanize import mouse_path, point_in_box, scroll_plan, typing_plan
from .keyboard import KEYMAP, MODIFIERS, SPECIAL_KEYS

log = logging.getLogger("human_browser")

# Cmd+letter on Mac needs an explicit CDP editing command.
MAC_COMMANDS = {"a": "selectAll", "c": "copy", "v": "paste", "x": "cut", "z": "undo"}

_LOCATE_JS = r"""
((q) => {
__SAFE_LABEL__
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity || '1') > 0.05;
  };
  const label = (el) => safeLabel(el)
      .trim().replace(/\s+/g, ' ');
  const CLICKABLE = 'a,button,input,textarea,select,label,summary,[role=button],[role=link],[role=tab],' +
      '[role=menuitem],[role=option],[role=checkbox],[role=radio],[role=switch],[role=searchbox],' +
      '[role=textbox],[role=combobox],[contenteditable=""],[contenteditable=true],[onclick],[tabindex]';
  let cands = [];
  if (q.selector) {
    cands = [...document.querySelectorAll(q.selector)];
  } else {
    const needle = q.text.toLowerCase().replace(/\s+/g, ' ').trim();
    const match = (l) => { l = l.toLowerCase(); return q.exact ? l === needle : l.includes(needle); };
    cands = [...document.querySelectorAll(CLICKABLE)].filter((el) => match(label(el)));
    if (!cands.length) {
      // Fallback: text node to the nearest clickable ancestor, or its parent.
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      const seen = new Set();
      while (w.nextNode()) {
        const t = w.currentNode.textContent.replace(/\s+/g, ' ').trim();
        if (!t || !match(t)) continue;
        const p = w.currentNode.parentElement;
        if (!p) continue;
        const el = p.closest(CLICKABLE) || p;
        if (!seen.has(el)) { seen.add(el); cands.push(el); }
      }
    }
    // Prefer shorter labels for a more specific match.
    cands.sort((a, b) => label(a).length - label(b).length);
  }
  cands = cands.filter(vis);
  if (q.near) {
    const nn = q.near.toLowerCase();
    const scored = [];
    for (const el of cands) {
      let a = el, d = 0;
      while (a && d < 10) {
        if ((a.innerText || '').toLowerCase().includes(nn)) { scored.push([d, el]); break; }
        a = a.parentElement; d++;
      }
    }
    scored.sort((x, y) => x[0] - y[0]);
    cands = scored.map((x) => x[1]);
  }
  const el = cands[q.nth || 0];
  if (!el) return {found: false, count: cands.length};
  const r = el.getBoundingClientRect();
  return {found: true, count: cands.length, x: r.x, y: r.y, width: r.width, height: r.height,
          vw: innerWidth, vh: innerHeight, label: label(el).slice(0, 80), tag: el.tagName.toLowerCase()};
})(%s)
""".replace("__SAFE_LABEL__", SAFE_LABEL_JS)

_ELEMENTS_JS = r"""
((q) => {
__SAFE_LABEL__
  const sel = 'a,button,input,textarea,select,summary,[role=button],[role=link],[role=tab],[role=menuitem],' +
      '[role=option],[role=checkbox],[role=searchbox],[role=textbox],[role=combobox],[contenteditable=true],[onclick]';
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) continue;
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.display === 'none') continue;
    const l = safeLabel(el).trim().replace(/\s+/g, ' ').slice(0, 70);
    if (q.filter && !l.toLowerCase().includes(q.filter.toLowerCase())) continue;
    const kind = el.tagName.toLowerCase() + (el.type ? ':' + el.type : '');
    out.push(`${kind} "${l}" @(${Math.round(r.x + r.width / 2)},${Math.round(r.y + r.height / 2)})`);
    if (out.length >= q.limit) break;
  }
  return out;
})(%s)
""".replace("__SAFE_LABEL__", SAFE_LABEL_JS)


def free_loopback_port() -> int:
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        return reservation.getsockname()[1]


class HumanBrowser:
    def __init__(self, cfg: dict, seed: int | None = None):
        self.cfg = cfg
        self.rng = random.Random(seed)
        self.session: CDPSession | None = None
        self.target_id: str | None = None
        self.cursor: tuple[float, float] | None = None
        self.notices: list[str] = []
        self.dialog: dict | None = None

    # ------------------------------------------------------------ Chrome and tabs

    def _endpoint(self):
        active = Path(self.cfg['chrome']['profile_dir']) / 'DevToolsActivePort'
        lines = active.read_text().splitlines()
        if len(lines) != 2:
            raise ValueError('Invalid profile debugging endpoint')
        port = int(lines[0])
        if not 1 <= port <= 65535 or not lines[1].startswith('/devtools/browser/'):
            raise ValueError('Invalid profile debugging endpoint')
        configured = self.cfg['chrome']['port']
        if configured and configured != port:
            raise ValueError('Profile port does not match configuration')
        return port, lines[1]

    @property
    def base_url(self) -> str:
        port, _ = self._endpoint()
        return f"http://127.0.0.1:{port}"

    def validate_url(self, url: str) -> None:
        parsed = urlsplit(url)
        lab = (Path(__file__).parent / 'assets' / 'recorder.html').resolve().as_uri()
        if url == 'about:blank' or url == lab:
            return
        if parsed.scheme in {'http', 'https'} and parsed.hostname:
            return
        if parsed.scheme == 'file' and self.cfg['security']['allow_file_urls']:
            return
        raise ValueError('Only HTTP/HTTPS URLs are allowed. Local file access is disabled by default.')

    async def _http(self, path: str, method: str = "GET"):
        def go():
            req = urllib.request.Request(self.base_url + path, method=method)
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
                body = r.read().decode()
            try:
                return json.loads(body)
            except json.JSONDecodeError:
                return body
        return await asyncio.to_thread(go)

    async def is_up(self) -> bool:
        self._check_profile()
        try:
            _, expected = self._endpoint()
            version = await self._http("/json/version")
            parsed = urlsplit(version.get('webSocketDebuggerUrl', ''))
            return parsed.hostname in {'127.0.0.1', 'localhost'} and parsed.path == expected and parsed.port == self._endpoint()[0]
        except Exception:
            return False

    def _check_profile(self):
        profile = Path(self.cfg['chrome']['profile_dir']).resolve()
        forbidden = [Path.home() / '.chrome-human',
                     Path.home() / 'Library/Application Support/Google/Chrome',
                     Path.home() / '.config/google-chrome']
        if os.environ.get('LOCALAPPDATA'):
            forbidden.append(Path(os.environ['LOCALAPPDATA']) / 'Google/Chrome/User Data')
        if any(profile == p.resolve() or p.resolve() in profile.parents for p in forbidden):
            raise ValueError('Use a dedicated profile; existing personal profiles are protected.')
        if profile.exists() and any(profile.iterdir()) and not (profile / '.human-browser-profile').is_file():
            raise ValueError('Existing directory is not a Human Browser community profile; choose an empty directory.')

    async def _bootstrap(self, port: int, nonce: str) -> bool:
        # A random startup URL proves this is the Chrome just launched for us,
        # before recording its endpoint. Never attach to a well-known shared port.
        def read(path):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f'http://127.0.0.1:{port}{path}', timeout=1) as response:
                return json.load(response)
        try:
            targets = await asyncio.to_thread(read, '/json/list')
            target = next((t for t in targets if t.get('url') == nonce), None)
            if target is None:
                return False
            version = await asyncio.to_thread(read, '/json/version')
            parsed = urlsplit(version['webSocketDebuggerUrl'])
            if parsed.hostname not in {'127.0.0.1', 'localhost'} or parsed.port != port or not parsed.path.startswith('/devtools/browser/'):
                return False
        except (OSError, ValueError, KeyError):
            return False
        profile = Path(self.cfg['chrome']['profile_dir'])
        fd, temporary = tempfile.mkstemp(prefix='.endpoint-', dir=profile)
        try:
            with os.fdopen(fd, 'w') as stream:
                stream.write(f'{port}\n{parsed.path}\n')
            os.replace(temporary, profile / 'DevToolsActivePort')
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        page = CDPSession(target['webSocketDebuggerUrl'])
        await page.connect()
        try:
            await page.send('Page.navigate', url=self.cfg['chrome'].get('start_url') or 'about:blank')
        finally:
            await page.close()
        return True

    async def ensure_chrome(self) -> str:
        self._check_profile()
        if await self.is_up():
            return "running"
        c = self.cfg["chrome"]
        profile = Path(c['profile_dir']).resolve()
        private_dir(profile)
        (profile / '.human-browser-profile').touch(mode=0o600, exist_ok=True)
        binary = chrome_binary(c.get('binary'))
        w, h = c["window_size"]
        port = free_loopback_port()
        nonce = 'data:text/plain,human-browser-' + secrets.token_hex(24)
        args = [binary, "--remote-debugging-address=127.0.0.1", f"--remote-debugging-port={port}", f"--user-data-dir={c['profile_dir']}",
                "--no-first-run", "--no-default-browser-check", f"--window-size={w},{h}"]
        if c.get("headless"):
            args.append("--headless=new")
        self.validate_url(c.get("start_url") or "about:blank")
        args.append(nonce)
        if c.get("background", True) and sys.platform == "darwin" and not c.get("headless"):
            app = next((p for p in Path(binary).parents if p.suffix == ".app"), Path(binary))
            args = ["/usr/bin/open", "-g", "-n", "-a", str(app), "--args", *args[1:]]
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if await self._bootstrap(port, nonce):
                return "launched"
            if await self.is_up():
                return "running"
            await asyncio.sleep(0.3)
        raise RuntimeError("Chrome did not start with its dedicated profile. Check Chrome installation and native Python architecture.")

    async def _create_tab(self) -> dict:
        version = await self._http("/json/version")
        session = CDPSession(version["webSocketDebuggerUrl"])
        await session.connect()
        try:
            result = await session.send("Target.createTarget", url="about:blank",
                                        background=self.cfg["chrome"].get("background", True))
            return {"id": result["targetId"]}
        finally:
            await session.close()

    async def tabs(self) -> list[dict]:
        items = await self._http("/json/list")
        return [t for t in items if t.get("type") == "page" and not t.get("url", "").startswith("devtools://")]

    async def attach(self, target_id: str | None = None) -> dict:
        pages = await self.tabs()
        if not pages:
            await self._create_tab()
            pages = await self.tabs()
        tab = next((t for t in pages if t["id"] == target_id), None) if target_id else pages[0]
        if tab is not None:
            self.validate_url(tab.get("url", "about:blank"))
        if tab is None:
            raise RuntimeError(f"tab not found {target_id}")
        if self.session:
            await self.session.close()
        self.session = CDPSession(tab["webSocketDebuggerUrl"])
        self.session.on_event = self._on_event
        await self.session.connect()
        self.target_id = tab["id"]
        self.cursor = None
        self.dialog = None
        # Page.enable is needed to observe and dismiss alert/confirm dialogs.
        # Runtime.enable is not needed for this dialog handler.
        await self.session.send("Page.enable")
        if not self.cfg["chrome"].get("background", True):
            await self.session.send("Page.bringToFront")
        return tab

    def _on_event(self, method: str, params: dict) -> None:
        if method == "Page.javascriptDialogOpening":
            self.dialog = params
            self.session.fail_pending(CDPError(self._dialog_msg()))
        elif method == "Page.javascriptDialogClosed":
            self.dialog = None

    def _dialog_msg(self) -> str:
        d = self.dialog or {}
        return (f"the page has an open dialog {d.get('type', '?')}: {d.get('message', '')[:200]!r} — "
                f"call handle_dialog(accept=True/False)")

    async def ensure_session(self) -> CDPSession:
        await self.ensure_chrome()
        if not (self.session and self.session.alive):
            prev = self.target_id
            alive = prev in {t["id"] for t in await self.tabs()}
            tab = await self.attach(prev if alive else None)
            if prev and not alive:
                self.notices.append(f"⚠ the previous tab was closed; switched to [{tab['id'][:8]}] "
                                    f"{tab.get('title', '')[:50]} — {tab.get('url', '')[:80]}")
        if self.dialog:
            return self.session
        current = await self.session.send('Runtime.evaluate', expression='location.href', returnByValue=True)
        self.validate_url(current.get('result', {}).get('value', 'about:blank'))
        return self.session

    def pop_notices(self) -> str:
        out, self.notices = "\n".join(self.notices), []
        return out

    async def new_tab(self, url: str) -> dict:
        await self.ensure_chrome()
        # Open a blank tab, then Page.navigate to preserve fragments and percent encoding.
        tab = await self._create_tab()
        await self.attach(tab["id"])
        await self.navigate(url)
        return tab

    async def resolve_tab(self, ref: str) -> dict:
        """Find a tab by ID, by the ID prefix from status, or by index."""
        tabs = await self.tabs()
        for t in tabs:
            if t["id"].startswith(ref):
                return t
        if ref.isdigit() and int(ref) < len(tabs):
            return tabs[int(ref)]
        raise LookupError(f"tab not found {ref!r}")

    async def handle_dialog(self, accept: bool = True, prompt_text: str | None = None) -> str:
        await self.ensure_chrome()
        if not (self.session and self.session.alive):
            await self.attach(self.target_id)
        if not self.dialog:
            return "no open dialogs"
        params = {"accept": accept}
        if prompt_text is not None:
            params["promptText"] = prompt_text
        d = self.dialog
        await self.session.send("Page.handleJavaScriptDialog", timeout=5, **params)
        self.dialog = None
        return f"dialog {d.get('type')} {d.get('message', '')[:100]!r} " + ("accepted" if accept else "dismissed")

    async def close_tab(self, target_id: str) -> None:
        await self._http(f"/json/close/{target_id}")
        if target_id == self.target_id:
            self.session and await self.session.close()
            self.session, self.target_id = None, None

    # ------------------------------------------------------------ page

    async def js(self, expr: str, timeout: float = 30):
        s = await self.ensure_session()
        if self.dialog:
            raise CDPError(self._dialog_msg())
        r = await s.send("Runtime.evaluate", timeout=timeout, expression=expr,
                         returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise CDPError(d.get("exception", {}).get("description") or d.get("text", "JS error"))
        return r.get("result", {}).get("value")

    async def wait_ready(self, timeout: float = 20) -> str:
        await asyncio.sleep(0.3)
        deadline = time.monotonic() + timeout
        state = "?"
        while time.monotonic() < deadline:
            try:
                state = await self.js("document.readyState", timeout=5)
                if state == "complete":
                    break
            except (CDPError, asyncio.TimeoutError):
                pass
            await asyncio.sleep(0.25)
        await asyncio.sleep(self.rng.uniform(0.3, 0.8))
        return state

    async def navigate(self, url: str) -> str:
        self.validate_url(url)
        s = await self.ensure_session()
        r = await s.send("Page.navigate", url=url)
        if r.get("errorText"):
            raise RuntimeError(f"could not open {url}: {r['errorText']}")
        await self.wait_ready()
        return await self.js("location.href")

    async def back(self) -> str:
        s = await self.ensure_session()
        h = await s.send("Page.getNavigationHistory")
        i = h["currentIndex"]
        if i == 0:
            return "no previous page"
        entry = h["entries"][i - 1]
        self.validate_url(entry["url"])
        origin = await self.js("performance.timeOrigin")
        await s.send("Page.navigateToHistoryEntry", entryId=entry["id"])
        # Wait for a document or URL change (including SPAs and bfcache).
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            await asyncio.sleep(0.2)
            try:
                if await self.js("performance.timeOrigin", timeout=5) != origin or \
                        await self.js("location.href", timeout=5) == entry["url"]:
                    break
            except CDPError:
                pass
        await self.wait_ready()
        return await self.js("location.href")

    async def viewport(self) -> dict:
        s = await self.ensure_session()
        m = await s.send("Page.getLayoutMetrics")
        v = m["cssVisualViewport"]
        return {"w": v["clientWidth"], "h": v["clientHeight"], "px": v["pageX"], "py": v["pageY"]}

    async def screenshot(self, quality: int = 70) -> bytes:
        s = await self.ensure_session()
        v = await self.viewport()
        r = await s.send("Page.captureScreenshot", format="jpeg", quality=quality,
                         clip={"x": v["px"], "y": v["py"], "width": v["w"], "height": v["h"], "scale": 1})
        return base64.b64decode(r["data"])

    async def text(self, max_chars: int = 6000) -> str:
        t = await self.js("document.title + '\\n' + location.href + '\\n\\n' + (document.body ? document.body.innerText : '')")
        return t[:max_chars] + ("\n…[truncated]" if len(t) > max_chars else "")

    async def elements(self, filter_text: str = "", limit: int = 60) -> list[str]:
        return await self.js(_ELEMENTS_JS % json.dumps({"filter": filter_text, "limit": limit}))

    async def _find(self, text: str, selector: str, nth: int, exact: bool, near: str) -> dict:
        q = {"text": text, "selector": selector, "nth": nth, "exact": exact, "near": near}
        return await self.js(_LOCATE_JS % json.dumps(q, ensure_ascii=False))

    async def locate(self, text: str = "", selector: str = "", nth: int = 0, exact: bool = False,
                     near: str = "") -> dict:
        """Find an element, scrolling with the wheel if it is outside the viewport."""
        if not text and not selector:
            raise ValueError("text or selector is required")
        box = await self._find(text, selector, nth, exact, near)
        stuck = 0
        for _ in range(10):
            if not box.get("found"):
                raise LookupError(f"element not found: {text or selector!r} (candidates {box.get('count', 0)})")
            top, bottom, vh = box["y"], box["y"] + box["height"], box["vh"]
            if top >= 40 and bottom <= vh - 40 or (box["height"] > vh - 80 and top < vh / 2 and bottom > vh / 2):
                return box
            if 0 <= top + box["height"] / 2 <= vh and stuck:
                return box  # Visible near the edge; scrolling cannot improve a sticky element, so use it as is.
            dy = (top + box["height"] / 2) - vh * self.rng.uniform(0.35, 0.55)
            await self.scroll(dy)
            await asyncio.sleep(self.rng.uniform(0.2, 0.45))
            new = await self._find(text, selector, nth, exact, near)
            if new.get("found") and abs(new["y"] - box["y"]) < 2:
                stuck += 1
                if stuck >= 2:
                    box = new
                    break  # The fixed/sticky element is not moving; stop scrolling.
                # The wheel may have scrolled a nested container; move the pointer elsewhere.
                v = await self.viewport()
                await self.move_to(v["w"] * self.rng.uniform(0.4, 0.6), v["h"] * self.rng.uniform(0.3, 0.7), 200)
            box = new
        if box.get("found") and 0 <= box["y"] + box["height"] / 2 <= box["vh"]:
            return box
        raise LookupError(f"could not scroll to element {text or selector!r}")

    # ------------------------------------------------------------ mouse

    async def _mouse(self, type_: str, x: float, y: float, **extra) -> None:
        if self.dialog:
            raise CDPError(self._dialog_msg())
        await self.session.send("Input.dispatchMouseEvent", type=type_, x=x, y=y, **extra)

    async def _ensure_cursor(self) -> None:
        if self.cursor is None:
            v = await self.viewport()
            self.cursor = (round(v["w"] * self.rng.uniform(0.3, 0.7)), round(v["h"] * self.rng.uniform(0.3, 0.7)))
            await self._mouse("mouseMoved", *self.cursor)

    async def move_to(self, x: float, y: float, width: float = 30) -> dict:
        await self.ensure_session()
        await self._ensure_cursor()
        path = mouse_path(self.cursor, (x, y), width, self.cfg["mouse"], self.rng)
        t0 = next_at = time.monotonic()
        sent = 0
        for i, p in enumerate(path):
            next_at += p.delay_ms / 1000
            late = time.monotonic() - next_at
            if late > 0.012 and i < len(path) - 1:
                continue  # Skip a point when behind schedule, as input events may be coalesced.
            await asyncio.sleep(max(0.0, -late))
            await self._mouse("mouseMoved", p.x, p.y)
            sent += 1
        self.cursor = (round(x), round(y))
        return {"moves": sent, "ms": round((time.monotonic() - t0) * 1000)}

    async def _target_point(self, text, selector, nth, exact, near, x, y):
        if x is not None and y is not None:
            return (float(x), float(y)), 24.0, f"({x},{y})"
        box = await self.locate(text, selector, nth, exact, near)
        return point_in_box(box, self.rng), min(box["width"], box["height"]), f"{box['tag']} \"{box['label']}\""

    async def _hit_label(self, x: float, y: float) -> str:
        return await self.js(
            f"(() => {{ {SAFE_LABEL_JS} const e = document.elementFromPoint({x},{y}); if (!e) return '-';"
            f" const t = safeLabel(e).trim().replace(/\\s+/g,' ');"
            f" return e.tagName.toLowerCase() + ' \"' + t.slice(0,50) + '\"'; }})()")

    async def click(self, text: str = "", selector: str = "", nth: int = 0, exact: bool = False,
                    near: str = "", x=None, y=None, double: bool = False) -> str:
        await self.ensure_session()
        (px, py), width, what = await self._target_point(text, selector, nth, exact, near, x, y)
        mv = await self.move_to(px, py, width)
        m = self.cfg["mouse"]
        await asyncio.sleep(self.rng.uniform(*m["hover_before_click_ms"]) / 1000)
        hit = await self._hit_label(px, py)
        try:
            for n in range(1, 3 if double else 2):
                await self._mouse("mousePressed", px, py, button="left", buttons=1, clickCount=n)
                await asyncio.sleep(self.rng.uniform(*m["click_hold_ms"]) / 1000)
                await self._mouse("mouseReleased", px, py, button="left", buttons=0, clickCount=n)
                if double and n == 1:
                    await asyncio.sleep(self.rng.uniform(0.07, 0.14))
        except BaseException:
            await self._release_all()
            raise
        return f"clicked {what} at ({round(px)},{round(py)}); under pointer: {hit}; path {mv['moves']} movements in {mv['ms']} ms"

    async def hover(self, text: str = "", selector: str = "", nth: int = 0, exact: bool = False,
                    near: str = "", x=None, y=None) -> str:
        await self.ensure_session()
        (px, py), width, what = await self._target_point(text, selector, nth, exact, near, x, y)
        mv = await self.move_to(px, py, width)
        return f"hovered over {what} ({round(px)},{round(py)}), {mv['moves']} movements in {mv['ms']} ms"

    async def scroll(self, dy: float) -> float:
        await self.ensure_session()
        await self._ensure_cursor()
        v = await self.viewport()
        cx, cy = self.cursor
        if not (0 <= cx < v["w"] and 0 <= cy < v["h"]):
            await self.move_to(v["w"] * 0.5, v["h"] * 0.5, 200)
        for delta, gap in scroll_plan(dy, self.cfg["scroll"], self.rng):
            await asyncio.sleep(gap / 1000)
            await self._mouse("mouseWheel", *self.cursor, deltaX=0, deltaY=delta)
        await asyncio.sleep(0.15)
        return await self.js("scrollY")

    async def _release_all(self) -> None:
        """Release mouse buttons and modifiers after a timeout or cancellation
        to keep them from affecting the next input action."""
        async def go():
            if self.cursor:
                await self._mouse("mouseReleased", *self.cursor, button="left", buttons=0, clickCount=1)
            for name in MODIFIERS:
                await self._mod(name, False, 0)
        try:
            await asyncio.wait_for(go(), 3)
        except BaseException:
            pass

    # ------------------------------------------------------------ keyboard

    async def _key(self, type_: str, **params) -> None:
        if self.dialog:
            raise CDPError(self._dialog_msg())
        await self.session.send("Input.dispatchKeyEvent", type=type_, **params)

    async def _mod(self, name: str, down: bool, mods_after: int) -> None:
        key, code, vk, _ = MODIFIERS[name]
        await self._key("rawKeyDown" if down else "keyUp", key=key, code=code,
                        windowsVirtualKeyCode=vk, modifiers=mods_after)

    async def _char(self, ch: str, hold_ms: float) -> None:
        code, vk, shift = (KEYMAP[ch][:3]) if ch in KEYMAP else ("", 0, False)
        mods = 8 if shift else 0
        if shift:
            await self._mod("Shift", True, 8)
            await asyncio.sleep(self.rng.uniform(0.02, 0.06))
        p = dict(key=ch, code=code, windowsVirtualKeyCode=vk, modifiers=mods)
        await self._key("keyDown", text=ch, unmodifiedText=ch, **p)
        await asyncio.sleep(hold_ms / 1000)
        await self._key("keyUp", **p)
        if shift:
            await asyncio.sleep(self.rng.uniform(0.01, 0.04))
            await self._mod("Shift", False, 0)

    async def _special(self, name: str, hold_ms: float, modifiers: int = 0) -> None:
        key, vk, text = SPECIAL_KEYS[name]
        p = dict(key=key, code=key, windowsVirtualKeyCode=vk, modifiers=modifiers)
        if text and not modifiers:
            await self._key("keyDown", text=text, unmodifiedText=text, **p)
        else:
            await self._key("rawKeyDown", **p)
        await asyncio.sleep(hold_ms / 1000)
        await self._key("keyUp", **p)

    async def press(self, key: str, modifiers: list[str] | None = None) -> str:
        await self.ensure_session()
        modifiers = modifiers or []
        try:
            return await self._press(key, modifiers)
        except BaseException:
            await self._release_all()
            raise

    async def _press(self, key: str, modifiers: list[str]) -> str:
        bits = 0
        for m in modifiers:
            bits |= MODIFIERS[m][3]
            await self._mod(m, True, bits)
            await asyncio.sleep(self.rng.uniform(0.03, 0.08))
        hold = self.rng.uniform(*self.cfg["typing"]["key_hold_ms"])
        if key in SPECIAL_KEYS:
            await self._special(key, hold, bits)
        elif len(key) == 1 and bits:
            code, vk, _ = KEYMAP.get(key.lower(), ("", 0, False))[:3]
            p = dict(key=key, code=code, windowsVirtualKeyCode=vk, modifiers=bits)
            extra = {}
            if ("Meta" if sys.platform == "darwin" else "Control") in modifiers and key.lower() in MAC_COMMANDS:
                extra["commands"] = [MAC_COMMANDS[key.lower()]]
            await self._key("rawKeyDown", **p, **extra)
            await asyncio.sleep(hold / 1000)
            await self._key("keyUp", **p)
        elif len(key) == 1:
            await self._char(key, hold)
        else:
            raise ValueError(f"unknown key {key!r}; supported: {', '.join(SPECIAL_KEYS)} or a single character")
        for m in reversed(modifiers):
            bits &= ~MODIFIERS[m][3]
            await asyncio.sleep(self.rng.uniform(0.02, 0.06))
            await self._mod(m, False, bits)
        return f"pressed {'+'.join(modifiers + [key])}"

    async def _type_plan(self, plan) -> None:
        """Schedule plain keys independently; serialize modifier changes and corrections."""
        pending = {}
        pressed = {}
        next_at = time.monotonic()

        async def release(code, params, deadline):
            await asyncio.sleep(max(0, deadline - time.monotonic()))
            await self._key("keyUp", **params)
            pressed.pop(code, None)

        async def flush():
            if pending:
                await asyncio.gather(*pending.values())
                pending.clear()

        try:
            for step in plan:
                next_at += step.delay_ms / 1000
                await asyncio.sleep(max(0, next_at - time.monotonic()))
                info = KEYMAP.get(step.key)
                overlap = self.cfg["typing"].get("rollover", False) and info and not info[2]
                if overlap:
                    code, vk = info[:2]
                    if code in pending:
                        await pending.pop(code)
                    params = dict(key=step.key, code=code, windowsVirtualKeyCode=vk, modifiers=0)
                    pressed[code] = params
                    down_at = time.monotonic()
                    await self._key("keyDown", text=step.key, unmodifiedText=step.key, **params)
                    pending[code] = asyncio.create_task(release(code, params, down_at + step.hold_ms / 1000))
                    next_at = max(next_at, down_at)
                else:
                    await flush()
                    if step.key in ("Backspace", "\n"):
                        await self._special("Backspace" if step.key == "Backspace" else "Enter", step.hold_ms)
                    else:
                        await self._char(step.key, step.hold_ms)
                    next_at = max(next_at, time.monotonic() - step.hold_ms / 1000)
            await flush()
        finally:
            for task in pending.values():
                task.cancel()
            await asyncio.gather(*pending.values(), return_exceptions=True)
            for params in list(pressed.values()):
                try:
                    await self._key("keyUp", **params)
                except Exception:
                    pass

    async def type_text(self, text: str, into: str = "", selector: str = "", clear: bool = False,
                        submit: bool = False) -> str:
        await self.ensure_session()
        notes = []
        if into or selector:
            notes.append(await self.click(text=into, selector=selector))
            await asyncio.sleep(self.rng.uniform(0.15, 0.45))
        if clear:
            await self.press("a", ["Meta" if sys.platform == "darwin" else "Control"])
            await asyncio.sleep(self.rng.uniform(0.08, 0.2))
            await self.press("Backspace")
            await asyncio.sleep(self.rng.uniform(0.15, 0.35))
        plan = typing_plan(text, self.cfg["typing"], self.rng)
        typos = sum(1 for s in plan if s.key == "Backspace")
        # Absolute scheduling absorbs CDP latency into the gaps between keys
        # instead of adding it on top, which would make typing slower than configured.
        t0 = time.monotonic()
        try:
            await self._type_plan(plan)
        except BaseException:
            await self._release_all()
            raise
        secs = time.monotonic() - t0
        if submit:
            await asyncio.sleep(self.rng.uniform(0.3, 0.8))
            await self.press("Enter")
        cpm = round(len(text) / secs * 60) if secs else 0
        notes.append(f"typed {len(text)} characters in {secs:.1f} s (~{cpm} chars/min), corrections {typos}"
                     + (", Enter" if submit else ""))
        return "\n".join(notes)

    # ------------------------------------------------------------ pauses

    async def pause(self, lo: float | None = None, hi: float | None = None) -> str:
        await self.ensure_session()
        r = self.cfg["reading"]
        lo = r["pause_s"][0] if lo is None else lo
        hi = r["pause_s"][1] if hi is None else max(hi, lo)
        total = self.rng.uniform(lo, hi)
        end = time.monotonic() + total
        drifts = 0
        while time.monotonic() < end:
            left = end - time.monotonic()
            if left > 0.8 and self.rng.random() < r["drift_rate"]:
                await self._ensure_cursor()
                v = await self.viewport()
                cx, cy = self.cursor
                ang = self.rng.uniform(0, 2 * math.pi)
                d = self.rng.uniform(20, 140)
                nx = min(max(cx + math.cos(ang) * d, 5), v["w"] - 5)
                ny = min(max(cy + math.sin(ang) * d, 5), v["h"] - 5)
                await self.move_to(nx, ny, 80)
                drifts += 1
            await asyncio.sleep(min(left, self.rng.uniform(0.4, 1.2)))
        return f"pause {total:.1f} s, idle mouse movements: {drifts}"
