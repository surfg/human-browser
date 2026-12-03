import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from human_browser.browser import HumanBrowser
from human_browser.calibration import analyze, save_profile
from human_browser.config import load_config
from human_browser.paths import chrome_binary, state_dir


def test_defaults_are_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'config.yaml').write_text('chrome:\n  port: 9333\n')
    cfg = load_config()
    assert cfg['chrome']['port'] == 0
    assert Path(cfg['chrome']['profile_dir']) == state_dir() / 'chrome'
    assert cfg['security'] == {'allow_javascript': False, 'allow_file_urls': False}


def test_browser_discovery_uses_explicit_path_and_checks_it(tmp_path):
    exe = tmp_path / 'Chrome path with spaces'
    exe.touch()
    assert chrome_binary(str(exe)) == str(exe)
    with pytest.raises(ValueError, match='not found'):
        chrome_binary(str(tmp_path / 'missing-browser'))


def test_discovery_on_linux_and_windows(tmp_path, monkeypatch):
    with patch('human_browser.paths.sys.platform', 'linux'), patch('human_browser.paths.shutil.which', side_effect=lambda n: '/bin/chromium' if n == 'chromium' else None):
        assert chrome_binary() == '/bin/chromium'
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    exe = tmp_path / 'Google/Chrome/Application/chrome.exe'
    exe.parent.mkdir(parents=True)
    exe.touch()
    with patch('human_browser.paths.sys.platform', 'win32'):
        assert chrome_binary() == str(exe)


@pytest.mark.parametrize('url', ['file:///tmp/private.txt', 'javascript:alert(1)', 'data:text/html,hello', 'chrome://settings', 'https:///missing-host'])
def test_navigation_rejects_non_web_urls_before_connecting(url):
    b = HumanBrowser(load_config())
    b.ensure_session = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(b.navigate(url))
    b.ensure_session.assert_not_awaited()


def test_personal_profiles_cannot_be_reused():
    for path in (Path.home() / '.chrome-human', Path.home() / 'Library/Application Support/Google/Chrome'):
        b = HumanBrowser(load_config(overrides={'chrome': {'profile_dir': str(path)}}))
        with pytest.raises(ValueError, match='protected'):
            asyncio.run(b.is_up())


def test_existing_unrelated_directory_is_rejected(tmp_path):
    (tmp_path / 'personal-data').write_text('fixture')
    b = HumanBrowser(load_config(overrides={'chrome': {'profile_dir': str(tmp_path)}}))
    with pytest.raises(ValueError, match='not a Human Browser'):
        asyncio.run(b.is_up())


def test_endpoint_must_match_own_profile_identity(tmp_path):
    (tmp_path / '.human-browser-profile').touch()
    (tmp_path / 'DevToolsActivePort').write_text('19999\n/devtools/browser/own\n')
    b = HumanBrowser(load_config(overrides={'chrome': {'profile_dir': str(tmp_path)}}))
    b._http = AsyncMock(return_value={'webSocketDebuggerUrl': 'ws://127.0.0.1:19999/devtools/browser/foreign'})
    assert not asyncio.run(b.is_up())
    b._http.return_value = {'webSocketDebuggerUrl': 'ws://127.0.0.1:19999/devtools/browser/own'}
    assert asyncio.run(b.is_up())


def test_bootstrap_does_not_record_an_unrelated_browser(tmp_path):
    b = HumanBrowser(load_config(overrides={'chrome': {'profile_dir': str(tmp_path)}}))
    with patch('human_browser.browser.asyncio.to_thread', new=AsyncMock(return_value=[{'url': 'about:blank'}])):
        assert not asyncio.run(b._bootstrap(49123, 'about:blank#our-random-startup-marker'))
    assert not (tmp_path / 'DevToolsActivePort').exists()


def test_bootstrap_records_only_verified_endpoint(tmp_path):
    b = HumanBrowser(load_config(overrides={'chrome': {'profile_dir': str(tmp_path)}}))
    marker = 'about:blank#our-random-startup-marker'
    targets = [{'url': marker, 'webSocketDebuggerUrl': 'ws://127.0.0.1:49123/devtools/page/own'}]
    version = {'webSocketDebuggerUrl': 'ws://127.0.0.1:49123/devtools/browser/own'}
    with patch('human_browser.browser.asyncio.to_thread', new=AsyncMock(side_effect=[targets, version])), patch('human_browser.browser.CDPSession', return_value=AsyncMock()):
        assert asyncio.run(b._bootstrap(49123, marker))
    assert b._endpoint() == (49123, '/devtools/browser/own')


def test_raw_js_is_denied_without_calling_browser():
    from human_browser import server
    from mcp.server.mcpserver.exceptions import ToolError
    b = HumanBrowser(load_config())
    b.js = AsyncMock()
    with patch.object(server, 'B', return_value=b):
        with pytest.raises(ToolError, match='disabled'):
            asyncio.run(server.run_js('document.querySelector("input").value'))
    b.js.assert_not_awaited()


def test_numeric_motor_profile_is_saved_privately_and_reloaded():
    events = []
    for i in range(26):
        events.extend([dict(type='keydown', t=i*200, key='x', code='KeyX'),
                       dict(type='keyup', t=i*200+80, key='x', code='KeyX')])
    events.extend(dict(type='wheel', t=6000+i*8, dy=10, deltaMode=0) for i in range(10))
    events.extend(dict(type='mousemove', t=7000+i*10, x=i*10, y=50) for i in range(20))
    _, profile = analyze({'events': events, 'duration': 8000, 'final': {'text': 'PRIVATE_FIXTURE'}})
    path = save_profile(profile)
    serialized = path.read_text()
    assert 'PRIVATE_FIXTURE' not in serialized
    assert 'KeyX' not in serialized and 'keydown' not in serialized
    assert set(json.loads(serialized)) == {'typing', 'scroll', 'mouse'}
    assert load_config()['typing']['cadence_ms'] == profile['typing']['cadence_ms']
    assert load_config()['mouse']['speed'] == profile['mouse']['speed']
    import os
    if os.name != 'nt':
        assert path.stat().st_mode & 0o777 == 0o600
