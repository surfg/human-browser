import asyncio
import json
import subprocess

import pytest

from human_browser.browser import HumanBrowser
from human_browser.config import load_config
from human_browser.lab import PAGE
from human_browser.paths import chrome_binary, private_dir, state_dir

pytestmark = pytest.mark.integration


@pytest.fixture
def browser():
    cfg = load_config(overrides={'chrome': {'headless': True, 'background': False},
                                 'typing': {'cpm': 1200, 'typo_rate': 0, 'think_rate': 0},
                                 'scroll': {'tick_px': [10, 10], 'tick_gap_ms': [14, 20], 'burst_ticks': [20, 20]}})
    profile = private_dir(state_dir() / 'chrome')
    (profile / '.human-browser-profile').touch()
    proc = subprocess.Popen([chrome_binary(), '--headless=new', '--remote-debugging-address=127.0.0.1',
                             '--remote-debugging-port=0', f'--user-data-dir={profile}',
                             '--no-first-run', '--no-default-browser-check', 'about:blank'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield HumanBrowser(cfg, seed=42)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def test_passwords_are_not_returned_and_files_are_blocked(browser, tmp_path):
    async def scenario():
        b = browser
        for _ in range(150):
            if await b.is_up():
                break
            await asyncio.sleep(.1)
        assert await b.is_up()
        try:
            session = await b.ensure_session()
            frame = (await session.send('Page.getFrameTree'))['frameTree']['frame']['id']
            await session.send('Page.setDocumentContent', frameId=frame, html='''<html><body>
                <input id="password" type="password" placeholder="Password" value="PRIVATE_PASSWORD">
                <input id="code" autocomplete="one-time-code" value="PRIVATE_CODE">
                <textarea id="notes" placeholder="Notes"></textarea>
                </body></html>''')
            for secret in ('PRIVATE_PASSWORD', 'PRIVATE_CODE'):
                assert secret not in str(await b.elements('', 60))
            box = await b.locate(selector='#password')
            assert 'PRIVATE_PASSWORD' not in str(box)
            assert 'PRIVATE_PASSWORD' not in await b._hit_label(box['x']+3, box['y']+3)
            result = await b.type_text('Z', selector='#password')
            assert 'PRIVATE_PASSWORD' not in result and 'Z' not in result
            assert (await b.js('document.querySelector("#password").value')).replace('Z', '') == 'PRIVATE_PASSWORD'
            result = await b.type_text('VISIBLE_FIXTURE', selector='#notes')
            assert 'VISIBLE_FIXTURE' not in result
            # Genuine field interaction still works despite removing value-based labels.
            assert await b.js('document.querySelector("#notes").value') == 'VISIBLE_FIXTURE'
            private = tmp_path / 'fixture.txt'
            private.write_text('PRIVATE_FILE')
            with pytest.raises(ValueError):
                await b.navigate(private.as_uri())
            # Also block reading a file navigated to outside the MCP tools.
            await session.send('Page.navigate', url=private.as_uri())
            await asyncio.sleep(.2)
            with pytest.raises(ValueError):
                await b.text()
            await session.send('Page.navigate', url='about:blank')
            await asyncio.sleep(.2)
            assert 'PRIVATE_FILE' not in await b.text()
        finally:
            if b.session:
                await b.session.close()
    asyncio.run(scenario())


def test_calibration_page_applies_without_saving_text(browser, monkeypatch):
    async def scenario():
        from human_browser import lab
        b = browser
        for _ in range(150):
            if await b.is_up():
                break
            await asyncio.sleep(.1)
        monkeypatch.setattr(lab, 'HumanBrowser', lambda cfg: b)
        task = asyncio.create_task(lab.serve())
        try:
            for _ in range(100):
                await asyncio.sleep(.1)
                if b.session and b.session.alive:
                    if await b.js('location.href') == PAGE and await b.js('!!window.lab?.ready'):
                        break
            assert await b.js('!!window.lab.ready')
            await b.js('window.lab.record()')
            await b.type_text('private calibration phrase abcdefghijklmnopqrstuvwxyz', selector='#text')
            await b.hover(selector='#scroller')
            await b.scroll(250)
            await b.js('window.lab.stop()')
            click_result = await b.click(selector='#apply')
            path = state_dir() / 'motor-profile.json'
            for _ in range(100):
                if path.exists():
                    break
                await asyncio.sleep(.1)
            assert path.exists(), (click_result, await b.js('({status:document.querySelector("#status").innerText,disabled:document.querySelector("#apply").disabled,requested:window.lab.applyRequested,mode:window.lab.mode()})'), task.done(), str(task.exception()) if task.done() else '')
            data = path.read_text()
            assert 'private' not in data and 'Key' not in data and 'events' not in data
            assert json.loads(data)['typing']['cadence_ms']
            assert load_config()['typing']['cadence_ms']
            assert list(state_dir().glob('*.json')) == [path]
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    asyncio.run(scenario())
