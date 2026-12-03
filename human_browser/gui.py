"""Authenticated loopback onboarding shared by Windows and macOS."""
from __future__ import annotations

import asyncio
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
import urllib.request
from urllib.parse import urlsplit
import webbrowser

from .calibration import save_profile
from .config import load_config, PROJECT_DIR
from .desktop import mcp_config, set_chrome, status
from .paths import private_dir, state_dir

ASSETS = Path(__file__).parent / 'assets'
MAX_BODY = 256 * 1024
STATIC = {'/': ('onboarding.html', 'text/html; charset=utf-8'),
          '/onboarding.css': ('onboarding.css', 'text/css; charset=utf-8'),
          '/onboarding.js': ('onboarding.js', 'text/javascript; charset=utf-8'),
          '/icon.svg': ('icon.svg', 'image/svg+xml')}


def motor_profile(value):
    """Accept numerical measurements only; no text, keys, file paths or config."""
    if not isinstance(value, dict) or set(value) - {'typing', 'scroll', 'mouse'}:
        raise ValueError('Send only typing, mouse and scrolling settings.')

    def pair(item, first, second):
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError('Invalid measurement pair.')
        for number, bounds in zip(item, (first, second)):
            if type(number) not in (int, float) or not math.isfinite(number) or not bounds[0] <= number <= bounds[1]:
                raise ValueError('Measurement is outside the allowed range.')
        return list(item)

    typing = value.get('typing', {})
    scroll = value.get('scroll', {})
    if not isinstance(typing, dict) or set(typing) != {'cadence_ms', 'rollover'} or typing['rollover'] is not True:
        raise ValueError('Regular typing intervals are required.')
    samples = typing['cadence_ms']
    if not isinstance(samples, list) or not 20 <= len(samples) <= 2000:
        raise ValueError('Keep typing: at least 20 typing intervals are required.')
    if not isinstance(scroll, dict) or set(scroll) != {'gesture_samples'}:
        raise ValueError('A scrolling sample is required.')
    gestures = scroll['gesture_samples']
    if not isinstance(gestures, list) or not 1 <= len(gestures) <= 60:
        raise ValueError('Scroll in the test area using a wheel or trackpad.')
    result = {'typing': {'cadence_ms': [pair(p, (20, 2000), (20, 500)) for p in samples], 'rollover': True},
              'scroll': {'gesture_samples': []}}
    for gesture in gestures:
        if not isinstance(gesture, list) or not 1 <= len(gesture) <= 500:
            raise ValueError('Invalid scrolling sample.')
        result['scroll']['gesture_samples'].append([pair(p, (.01, 2000), (1, 300)) for p in gesture])
    if 'mouse' in value:
        mouse = value['mouse']
        if not isinstance(mouse, dict) or set(mouse) != {'speed'}:
            raise ValueError('Invalid mouse settings.')
        speed = mouse['speed']
        if type(speed) not in (int, float) or not math.isfinite(speed) or not .35 <= speed <= 3:
            raise ValueError('Invalid mouse pace.')
        result['mouse'] = {'speed': speed}
    return result


class Onboarding:
    def __init__(self):
        self.token = secrets.token_urlsafe(32)
        self.instance = secrets.token_hex(16)
        self.lock = threading.Lock()
        self.last_access = time.monotonic()

    def describe(self):
        data = status()
        return {'instance': self.instance, 'chrome': bool(data['chrome']),
                'calibrated': data['calibrated'], 'data_dir': data['data_dir']}

    def diagnose(self):
        data = self.describe()
        writable = False
        try:
            root = private_dir(state_dir())
            with tempfile.TemporaryFile(dir=root):
                writable = True
            from .browser import HumanBrowser
            HumanBrowser(load_config())._check_profile()
        except (OSError, ValueError):
            writable = False
        entry = next(iter(mcp_config()['mcpServers'].values()))
        ready = Path(entry['command']).is_file()
        return {'checks': [{'id': 'chrome', 'ok': data['chrome'], 'detail': 'Chrome found' if data['chrome'] else 'Install Chrome or choose its location'},
                           {'id': 'profile', 'ok': writable, 'detail': 'Your separate space is available' if writable else 'Check access to the data folder'},
                           {'id': 'client', 'ok': ready, 'detail': 'Ready to connect' if ready else 'Run setup again'}],
                'ok': data['chrome'] and writable and ready}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, controller=None):
        self.controller = controller or Onboarding()
        super().__init__(('127.0.0.1', 0), Handler)
        self.origin = f'http://127.0.0.1:{self.server_port}'


class Handler(BaseHTTPRequestHandler):
    server_version = 'HumanBrowser'

    def log_message(self, *args):
        pass

    def send(self, code, body, content_type='application/json; charset=utf-8'):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
            self.send(421, {'error': 'Invalid request host.'})
            return False
        return True

    def authorized(self, write=False):
        token = self.headers.get('X-Human-Browser-Token', '')
        if not hmac.compare_digest(token.encode('utf-8'), self.server.controller.token.encode('ascii')):
            self.send(403, {'error': 'Open setup using the project launcher.'})
            return False
        origin = self.headers.get('Origin')
        if (write or origin is not None) and origin != self.server.origin:
            self.send(403, {'error': 'Invalid request origin.'})
            return False
        self.server.controller.last_access = time.monotonic()
        return True

    def do_GET(self):
        if not self.host_ok():
            return
        path = urlsplit(self.path).path
        if path in STATIC:
            filename, mime = STATIC[path]
            self.send(200, (ASSETS / filename).read_bytes(), mime)
        elif path in ('/api/status', '/api/config'):
            if self.authorized():
                self.send(200, self.server.controller.describe() if path == '/api/status' else mcp_config())
        else:
            self.send(404, {'error': 'Not found.'})

    def do_POST(self):
        if not self.host_ok() or not self.authorized(write=True):
            return
        if self.headers.get('Transfer-Encoding') or self.headers.get_content_type() != 'application/json':
            self.send(415, {'error': 'A JSON request is required.'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            self.send(413, {'error': 'Invalid request size.'})
            return
        try:
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('A JSON object is required.')
            path = urlsplit(self.path).path
            with self.server.controller.lock:
                if path == '/api/diagnose':
                    result = self.server.controller.diagnose()
                elif path == '/api/chrome':
                    if set(data) != {'path'} or not isinstance(data['path'], str):
                        raise ValueError('Enter the path to Chrome.')
                    set_chrome(data['path'])
                    result = self.server.controller.diagnose()
                elif path == '/api/calibration':
                    profile = motor_profile(data)
                    save_profile(profile)
                    result = {'ok': True, 'samples': len(profile['typing']['cadence_ms'])}
                elif path == '/api/open-browser':
                    from .cli import open_browser
                    asyncio.run(open_browser('about:blank'))
                    result = {'ok': True}
                elif path == '/api/shutdown':
                    self.send(200, {'ok': True})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return
                else:
                    self.send(404, {'error': 'Not found.'})
                    return
            self.send(200, result)
        except (ValueError, TypeError, KeyError, UnicodeError) as exc:
            self.send(400, {'error': str(exc) if isinstance(exc, ValueError) else 'Invalid data.'})
        except Exception:
            self.send(500, {'error': 'Action failed. Check Chrome and access to the data folder.'})


def _ready_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.onboarding-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def running_gui(path):
    try:
        data = json.loads(path.read_text())
        parsed = urlsplit(data['url'])
        if parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or not parsed.port:
            return None
        request = urllib.request.Request(f'http://127.0.0.1:{parsed.port}/api/status',
                                         headers={'X-Human-Browser-Token': data['token']})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=1) as response:
            alive = json.load(response)
        if alive.get('instance') != data['instance']:
            return None
        if data.get('project') != str(PROJECT_DIR.resolve()):
            raise RuntimeError('Setup is already open from another project folder. Close it first.')
        return data['url']
    except (OSError, ValueError, KeyError):
        return None


def main(*, no_browser=False, ready_file=None, idle_timeout=300):
    path = Path(ready_file) if ready_file else private_dir(state_dir()) / 'onboarding.json'
    active = running_gui(path)
    if active:
        if not no_browser:
            webbrowser.open(active, new=1)
        return
    server = LocalServer()
    url = f'{server.origin}/#{server.controller.token}'
    _ready_file(path, {'url': url, 'token': server.controller.token, 'instance': server.controller.instance,
                       'pid': os.getpid(), 'project': str(PROJECT_DIR.resolve())})
    stopped = threading.Event()

    def idle_guard():
        while not stopped.wait(10):
            if time.monotonic() - server.controller.last_access > idle_timeout:
                server.shutdown()
                return

    threading.Thread(target=idle_guard, daemon=True).start()
    try:
        if not no_browser:
            webbrowser.open(url, new=1)
        server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:
        pass
    finally:
        stopped.set()
        server.server_close()
        try:
            if json.loads(path.read_text()).get('instance') == server.controller.instance:
                path.unlink()
        except (OSError, ValueError):
            pass
