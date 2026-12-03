"""Measure a local lab recording and extract a text-free motor profile."""
from __future__ import annotations

import json
import math
import os
import statistics
import tempfile

from .paths import private_dir, state_dir
from pathlib import Path


def distribution(values):
    a = sorted(values)
    if not a:
        return {'n': 0}
    return {'n': len(a), **{f'p{p}': round(a[round((len(a)-1)*p/100)], 2) for p in (10, 50, 90)}}


def analyze(recording):
    events = recording['events']
    held, holds, pairs = {}, {}, []
    downs, overlap = [], 0
    for i, e in enumerate(events):
        if e['type'] == 'keydown' and not e.get('repeat'):
            if len(e['key']) == 1:
                overlap += any(len(v[1]['key']) == 1 for v in held.values())
                downs.append((i, e))
            held[e['code']] = (i, e)
        elif e['type'] == 'keyup':
            old = held.pop(e['code'], None)
            if old and len(old[1]['key']) == 1:
                holds[old[0]] = e['t'] - old[1]['t']
    # Keep character-to-character cadence, excluding intervening corrections or modifiers.
    for (ia, a), (ib, b) in zip(downs, downs[1:]):
        delay = b['t'] - a['t']
        if ib in holds and 20 <= delay <= 2000 and 20 <= holds[ib] <= 500:
            between = events[ia+1:ib]
            if not any(x['type'] == 'keydown' for x in between):
                pairs.append([round(delay, 1), round(holds[ib], 1)])
    wheels = [e for e in events if e['type'] == 'wheel' and e['dy'] and e.get('deltaMode') == 0]
    gestures, current = [], []
    prev = None
    for e in wheels:
        gap = e['t'] - prev['t'] if prev else 8.3
        if prev and (gap > 100 or e['dy']*prev['dy'] < 0):
            if len(current) >= 8 and sum(x[0] for x in current) >= 50:
                gestures.append(current)
            current = []
        current.append([round(abs(e['dy']), 3), round(max(1, min(gap, 100)) if current else 8.3, 2)])
        prev = e
    if len(current) >= 8 and sum(x[0] for x in current) >= 50:
        gestures.append(current)
    if len(pairs) < 20 or not gestures:
        raise ValueError('Not enough regular typing or scrolling to build a profile.')
    summary = {'duration_s': round(recording['duration']/1000, 2), 'character_downs': len(downs),
               'rollover_count': overlap, 'rollover_percent': round(100*overlap/max(1,len(downs)),1),
               'hold_ms': distribution(list(holds.values())),
               'character_gap_ms': distribution([b[1]['t']-a[1]['t'] for a,b in zip(downs,downs[1:])]),
               'cadence_pairs': len(pairs), 'wheel_delta_px': distribution([abs(e['dy']) for e in wheels]),
               'wheel_gap_ms': distribution([b['t']-a['t'] for a,b in zip(wheels,wheels[1:])]),
               'scroll_gestures': len(gestures)}
    # Estimate movement tempo from bouts separated by pauses or clicks.
    bouts, bout = [], []
    def finish_bout():
        if len(bout) >= 3:
            a, b = bout[0], bout[-1]
            distance = math.hypot(b['x']-a['x'], b['y']-a['y'])
            duration = b['t']-a['t']
            if distance >= 50 and 40 <= duration <= 2500:
                bouts.append((90+120*math.log2(distance/24+1))/duration)
        bout.clear()
    for e in events:
        if e['type'] == 'mousemove':
            if bout and e['t']-bout[-1]['t'] > 150:
                finish_bout()
            bout.append(e)
        elif e['type'] in {'mousedown', 'wheel'}:
            finish_bout()
    finish_bout()
    profile = {'typing': {'cadence_ms': pairs, 'rollover': True},
               'scroll': {'gesture_samples': gestures}}
    if bouts:
        profile["mouse"] = {"speed": round(max(.35, min(3., statistics.median(bouts))), 3)}
    return summary, profile


def save_profile(profile, destination=None):
    path = Path(destination) if destination else state_dir() / 'motor-profile.json'
    private_dir(path.parent)
    # Atomic replacement also keeps a running client from seeing a partial JSON file.
    fd, name = tempfile.mkstemp(prefix='.motor-', suffix='.json', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(profile, stream, ensure_ascii=False, allow_nan=False)
            stream.write('\n')
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return path


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recording', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    summary, profile = analyze(json.loads(args.recording.read_text())['recording'])
    args.output.write_text(json.dumps(profile, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
