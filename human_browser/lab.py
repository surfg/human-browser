"""Local input recorder and CDP replay, restricted to lab/recorder.html."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
from pathlib import Path

from .browser import HumanBrowser
from .config import load_config
from .calibration import analyze, save_profile

PAGE = (Path(__file__).resolve().parent.parent / 'human_browser' / 'assets' / 'recorder.html').as_uri()
INPUT_TYPES = {'mousemove', 'mousedown', 'mouseup', 'wheel', 'keydown', 'keyup'}


def validate(recording):
    if not isinstance(recording, dict) or recording.get('version') != 1:
        raise ValueError('No suitable recording was found.')
    events = recording.get('events', [])
    if not events or len(events) > 30000:
        raise ValueError('The recording is empty or too large.')
    last = -1
    for event in events:
        t = event.get('t')
        if not isinstance(t, (int, float)) or not math.isfinite(t) or not last <= t <= 121000:
            raise ValueError('Invalid event timing.')
        last = t
        if event.get('composing') or event.get('inputType') in {'insertFromPaste', 'insertFromDrop'}:
            raise ValueError('Replay does not support IME, paste or text dragging in this version. Record regular typing.')
        if event['type'] == 'wheel' and event.get('deltaMode') != 0:
            raise ValueError('Wheel events measured in lines are not supported yet.')
    return [event for event in events if event['type'] in INPUT_TYPES]


def command(event):
    kind = event['type']
    if kind in {'mousemove', 'mousedown', 'mouseup', 'wheel'}:
        params = {'type': {'mousemove': 'mouseMoved', 'mousedown': 'mousePressed',
                          'mouseup': 'mouseReleased', 'wheel': 'mouseWheel'}[kind],
                  'x': event['x'], 'y': event['y'], 'buttons': event['buttons'],
                  'modifiers': event.get('modifiers', 0)}
        if kind in {'mousedown', 'mouseup'}:
            params.update(button={0: 'left', 1: 'middle', 2: 'right'}.get(event['button'], 'none'),
                          clickCount=max(1, event.get('detail', 1)))
        if kind == 'wheel':
            params.update(deltaX=event['dx'], deltaY=event['dy'])
        return 'Input.dispatchMouseEvent', params
    key, mods = event['key'], event['modifiers']
    params = dict(type='keyUp' if kind == 'keyup' else 'rawKeyDown', key=key,
                  code=event['code'], windowsVirtualKeyCode=event['keyCode'],
                  modifiers=mods, autoRepeat=event.get('repeat', False),
                  location=event.get('location', 0))
    if kind == 'keydown':
        if not mods & 6 and (len(key) == 1 or key == 'Enter'):
            params.update(type='keyDown', text='\r' if key == 'Enter' else key)
        if mods & (4 if __import__('sys').platform == 'darwin' else 2) and key.lower() == 'a':
            params['commands'] = ['selectAll']
    return 'Input.dispatchKeyEvent', params


async def replay(browser, recording):
    events = validate(recording)
    if await browser.js('location.href') != PAGE:
        raise ValueError('Replay is allowed only in the local test area.')
    await browser.js('window.lab.begin()')
    session = browser.session
    interrupted = asyncio.Event()
    old_handler = session.on_event

    def on_event(method, params):
        if method in {'Page.frameNavigated', 'Page.navigatedWithinDocument', 'Page.javascriptDialogOpening'}:
            interrupted.set()
        if old_handler:
            old_handler(method, params)

    session.on_event = on_event
    held = {}
    mouse_buttons = {}
    lateness = []
    error = None

    async def guard():
        while not interrupted.is_set():
            try:
                state = await browser.js(
                    '({url:location.href,cancel:!window.lab||window.lab.cancel,'
                    'focus:document.hasFocus(),visible:document.visibilityState==="visible"})')
                if state['url'] != PAGE or state['cancel'] or not state['focus'] or not state['visible']:
                    interrupted.set()
                    break
                await browser.js('window.lab.heartbeat()')
            except Exception:
                interrupted.set()
                break
            await asyncio.sleep(.05)

    monitor = asyncio.create_task(guard())
    start = time.monotonic()
    try:
        for event in events:
            wait = start + event['t'] / 1000 - time.monotonic()
            if wait > 0:
                try:
                    await asyncio.wait_for(interrupted.wait(), timeout=wait)
                except asyncio.TimeoutError:
                    pass
            if interrupted.is_set():
                raise RuntimeError('Replay stopped: cancelled, tab changed or focus lost.')
            method, params = command(event)
            lateness.append(max(0, round((time.monotonic()-start)*1000-event['t'], 1)))
            if event['type'] == 'keydown':
                held[event['code']] = params
            elif event['type'] == 'keyup':
                held.pop(event['code'], None)
            elif event['type'] == 'mousedown':
                mouse_buttons[params['button']] = params
            elif event['type'] == 'mouseup':
                mouse_buttons.pop(params['button'], None)
            await session.send(method, **params)
        # Let asynchronous wheel rendering and input handlers settle.
        await asyncio.sleep(.2)
    except Exception as exc:
        error = str(exc)
    finally:
        monitor.cancel()
        await asyncio.gather(monitor, return_exceptions=True)
        # Never send cleanup input after navigation to another document.
        if not interrupted.is_set() or await browser.js('location.href') == PAGE:
            for params in held.values():
                await session.send('Input.dispatchKeyEvent', type='keyUp', key=params['key'],
                                   code=params['code'], windowsVirtualKeyCode=params['windowsVirtualKeyCode'], modifiers=0)
            for params in mouse_buttons.values():
                await session.send('Input.dispatchMouseEvent', type='mouseReleased', x=params['x'],
                                   y=params['y'], button=params['button'], buttons=0, clickCount=1)
        session.on_event = old_handler
    report = {'sent': len(lateness), 'lateP95': sorted(lateness)[min(len(lateness)-1, int(len(lateness)*.95))] if lateness else 0,
              'error': error}
    if await browser.js('location.href') == PAGE:
        await browser.js(f'window.lab.finish({json.dumps(report)})')
    return report


async def serve():
    cfg = load_config(overrides={'chrome': {'background': False}})
    browser = HumanBrowser(cfg)
    await browser.new_tab(PAGE)
    print('Input lab is open. Record actions in the test area, then click Replay.', flush=True)
    print('Keep this process running. Press Ctrl+C to stop the replay runner.', flush=True)
    try:
        while browser.session and browser.session.alive:
            if await browser.js('location.href') != PAGE:
                break
            state = await browser.js('window.lab ? (window.lab.heartbeat(), {requested:window.lab.requested,apply:window.lab.applyRequested}) : null')
            if state and state.get('apply'):
                recording = await browser.js('window.lab.applyRequested=false; window.lab.getRecording()')
                try:
                    validate(recording)
                    summary, profile = analyze(recording)
                    save_profile(profile)
                    browser.cfg = load_config(overrides={'chrome': {'background': False}})
                    message = 'Settings applied. Your text was not saved. Restart MCP to load the new profile.'
                except (ValueError, KeyError, TypeError) as exc:
                    message = str(exc)
                await browser.js(f'window.lab.calibrated({json.dumps(message)})')
            if state and state['requested']:
                recording = await browser.js('window.lab.requested=false; window.lab.getRecording()')
                try:
                    await replay(browser, recording)
                except Exception as exc:
                    if await browser.js('location.href') == PAGE:
                        await browser.js(f'window.lab.finish({json.dumps({"error": str(exc)})})')
            await asyncio.sleep(.15)
    finally:
        if browser.session:
            await browser.session.close()


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
