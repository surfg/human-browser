"""Pure input-planning functions for mouse paths, typing and scrolling.

They return timed sequences without depending on a browser, making them easy
to test and tune.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .keyboard import neighbors


def _u(rng: random.Random, pair) -> float:
    return rng.uniform(float(pair[0]), float(pair[1]))


# ---------------------------------------------------------------- mouse

@dataclass
class MovePoint:
    x: float
    y: float
    delay_ms: float  # pause BEFORE this event


def _min_jerk(t: float) -> float:
    """Minimum-jerk profile with smooth acceleration and deceleration."""
    return 10 * t**3 - 15 * t**4 + 6 * t**5


def _bezier(p0, p1, p2, p3, t):
    mt = 1 - t
    x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
    y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
    return x, y


def fitts_ms(dist: float, width: float, cfg: dict) -> float:
    width = max(width, 4.0)
    mt = cfg["fitts_a_ms"] + cfg["fitts_b_ms"] * math.log2(dist / width + 1)
    return max(60.0, min(mt / max(cfg["speed"], 0.05), 2500.0))


def _segment(start, end, width, cfg, rng) -> list[MovePoint]:
    dx, dy = end[0] - start[0], end[1] - start[1]
    dist = math.hypot(dx, dy)
    if dist < 1:
        return []
    duration = fitts_ms(dist, width, cfg) * rng.uniform(0.85, 1.2)
    # Control points follow the line with a perpendicular curve to one side.
    nx, ny = -dy / dist, dx / dist
    bend = rng.gauss(0, cfg["curvature"]) * dist
    c1 = (start[0] + dx * rng.uniform(0.2, 0.4) + nx * bend * rng.uniform(0.6, 1.2),
          start[1] + dy * rng.uniform(0.2, 0.4) + ny * bend * rng.uniform(0.6, 1.2))
    c2 = (start[0] + dx * rng.uniform(0.6, 0.8) + nx * bend * rng.uniform(0.3, 0.9),
          start[1] + dy * rng.uniform(0.6, 0.8) + ny * bend * rng.uniform(0.3, 0.9))
    pts: list[MovePoint] = []
    elapsed = 0.0
    last = None
    while elapsed < duration:
        step = _u(rng, cfg["sample_ms"])
        elapsed = min(elapsed + step, duration)
        t = _min_jerk(elapsed / duration)
        x, y = _bezier(start, c1, c2, end, t)
        # Add more jitter at speed and very little near the target.
        shake = cfg["jitter_px"] * (1 - t) ** 0.5
        x += rng.gauss(0, shake)
        y += rng.gauss(0, shake)
        xi, yi = round(x), round(y)
        if last == (xi, yi):
            if pts:
                pts[-1].delay_ms += step
            continue
        pts.append(MovePoint(xi, yi, step))
        last = (xi, yi)
    if pts:
        pts[-1].x, pts[-1].y = round(end[0]), round(end[1])
    return pts


def mouse_path(start, end, width: float, cfg: dict, rng: random.Random) -> list[MovePoint]:
    """Cursor path from start to end for a target width in pixels, with optional overshoot and correction."""
    dist = math.hypot(end[0] - start[0], end[1] - start[1])
    if dist >= cfg["overshoot_min_distance"] and rng.random() < cfg["overshoot_rate"]:
        ux, uy = (end[0] - start[0]) / dist, (end[1] - start[1]) / dist
        over = min(dist * rng.uniform(0.03, 0.08), 40)
        side = rng.gauss(0, over * 0.4)
        miss = (end[0] + ux * over - uy * side, end[1] + uy * over + ux * side)
        first = _segment(start, miss, width, cfg, rng)
        fix = _segment(miss, end, width, cfg, rng)
        if fix:
            fix[0].delay_ms += rng.uniform(40, 140)  # Pause to notice the overshoot.
        return first + fix
    return _segment(start, end, width, cfg, rng)


def point_in_box(box: dict, rng: random.Random) -> tuple[float, float]:
    """Click near the center using a Gaussian distribution clipped to the bounds."""
    w, h = box["width"], box["height"]
    cx, cy = box["x"] + w / 2, box["y"] + h / 2
    x = cx + max(-0.4, min(0.4, rng.gauss(0, 0.17))) * w
    y = cy + max(-0.35, min(0.35, rng.gauss(0, 0.15))) * h
    return x, y


# ---------------------------------------------------------------- keyboard

@dataclass
class KeyStep:
    key: str          # character or "Backspace"
    delay_ms: float   # pause BEFORE keydown
    hold_ms: float    # key hold duration


def _char_delay(ch: str, prev: str | None, cfg: dict, rng: random.Random) -> float:
    base = 60000.0 / cfg["cpm"]
    d = base * math.exp(rng.gauss(0, cfg["jitter"]) - cfg["jitter"] ** 2 / 2)
    if prev == " ":
        d += _u(rng, cfg["space_extra_ms"])
    if ch.isupper() or not ch.isalnum():
        d *= 1.3
    if rng.random() < cfg["think_rate"]:
        d += _u(rng, cfg["think_pause_ms"])
    return max(25.0, d)


def typing_plan(text: str, cfg: dict, rng: random.Random) -> list[KeyStep]:
    """A sequence of key presses with typos and corrections.

    Invariant: applying the plan to an empty field produces exactly text.
    """
    steps: list[KeyStep] = []
    hold = lambda: _u(rng, cfg["key_hold_ms"])  # noqa: E731
    def character_step(ch, prev):
        samples = cfg.get("cadence_ms")
        if samples:
            delay, duration = rng.choice(samples)
            return KeyStep(ch, float(delay), float(duration))
        return KeyStep(ch, _char_delay(ch, prev, cfg, rng), hold())
    prev = None
    i = 0
    while i < len(text):
        ch = text[i]
        near = neighbors(ch)
        if near and rng.random() < cfg["typo_rate"]:
            wrong = rng.choice(near)
            steps.append(character_step(wrong, prev))
            run_on = rng.randint(int(cfg["typo_run_on"][0]), int(cfg["typo_run_on"][1]))
            extra = text[i + 1:i + 1 + run_on]
            for e in extra:
                steps.append(character_step(e, None))
            first = True
            for _ in range(1 + len(extra)):
                d = _u(rng, cfg["notice_pause_ms"]) if first else rng.uniform(70, 150)
                steps.append(KeyStep("Backspace", d, hold()))
                first = False
        steps.append(character_step(ch, prev))
        prev = ch
        i += 1
    return steps


def apply_plan(steps: list[KeyStep]) -> str:
    """Return the field contents after applying a plan, for tests."""
    buf: list[str] = []
    for s in steps:
        if s.key == "Backspace":
            if buf:
                buf.pop()
        else:
            buf.append(s.key)
    return "".join(buf)


# ---------------------------------------------------------------- scrolling

def scroll_plan(total_dy: float, cfg: dict, rng: random.Random) -> list[tuple[float, float]]:
    """Return (deltaY, pause_ms before each tick) in wheel bursts with breaks."""
    sign = 1 if total_dy >= 0 else -1
    left = abs(total_dy)
    out: list[tuple[float, float]] = []
    samples = cfg.get("gesture_samples")
    if samples:
        totals = [(gesture, sum(delta for delta, _ in gesture)) for gesture in samples]
        if any(total <= 0 for _, total in totals):
            raise ValueError("scroll gesture must have positive distance")
        while left > 1e-8:
            # Match the requested distance before scaling, avoiding a long gesture
            # compressed into hundreds of tiny events for a short scroll.
            candidates = [(g, total) for g, total in totals if left / 2 <= total <= left * 2]
            gesture, total = rng.choice(candidates) if candidates else min(
                totals, key=lambda item: abs(math.log(item[1] / left)))
            scale = min(1.0, left / total)
            for i, (delta, gap) in enumerate(gesture):
                if i == 0 and out:
                    gap += _u(rng, cfg["burst_pause_ms"])
                out.append((sign * delta * scale, gap))
            left = max(0, left - total * scale)
        return out
    first_burst = True
    while left > 0:
        n = rng.randint(int(cfg["burst_ticks"][0]), int(cfg["burst_ticks"][1]))
        for k in range(n):
            if left <= 0:
                break
            tick = min(left, round(_u(rng, cfg["tick_px"])))
            gap = _u(rng, cfg["tick_gap_ms"])
            if k == 0 and not first_burst:
                gap = _u(rng, cfg["burst_pause_ms"])
            out.append((sign * tick, gap))
            left -= tick
        first_burst = False
    return out
