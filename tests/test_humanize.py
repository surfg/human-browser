import math
import random

from human_browser.config import DEFAULTS
from human_browser.humanize import apply_plan, mouse_path, point_in_box, scroll_plan, typing_plan
from human_browser.keyboard import KEYMAP, neighbors

M, T, S = DEFAULTS["mouse"], DEFAULTS["typing"], DEFAULTS["scroll"]


def test_keymap_codes():
    assert KEYMAP["м"][:3] == ("KeyV", 86, False)
    assert KEYMAP["Q"][:3] == ("KeyQ", 81, True)
    assert KEYMAP["Ж"][:3] == ("Semicolon", 186, True)
    assert KEYMAP[","][:3] == ("Comma", 188, False)  # латинская запятая приоритетнее


def test_neighbors_are_adjacent_same_layout():
    assert set(neighbors("о")) >= {"р", "л"}
    assert "a" not in neighbors("о")
    assert all(n.isupper() for n in neighbors("Д"))
    assert neighbors("1") == []


def test_typing_plan_always_produces_text():
    cfg = dict(T, typo_rate=0.3)
    for seed in range(200):
        text = "Молоко 3,2% Простоквашино Hello World"
        assert apply_plan(typing_plan(text, cfg, random.Random(seed))) == text


def test_typing_has_typos_and_human_speed():
    cfg = dict(T, typo_rate=0.2, think_rate=0)
    plan = typing_plan("молоко простоквашино", cfg, random.Random(1))
    assert any(s.key == "Backspace" for s in plan)
    plan = typing_plan("а" * 400, dict(T, typo_rate=0, think_rate=0), random.Random(2))
    cpm = 400 / (sum(s.delay_ms for s in plan) / 60000)
    assert 180 < cpm < 360


def test_mouse_path_ends_at_target_and_curves():
    rng = random.Random(3)
    path = mouse_path((100, 100), (900, 500), 40, dict(M, overshoot_rate=0), rng)
    assert (path[-1].x, path[-1].y) == (900, 500)
    assert len(path) > 20
    total = sum(p.delay_ms for p in path)
    assert 150 < total < 1500
    # не прямая: максимальное отклонение от отрезка заметно у большинства путей
    devs = []
    for seed in range(50):
        pts = mouse_path((0, 0), (800, 0), 40, dict(M, overshoot_rate=0), random.Random(seed))
        devs.append(max(abs(p.y) for p in pts))
    assert sorted(devs)[25] > 5


def test_mouse_speed_profile_slow_at_ends():
    pts = mouse_path((0, 0), (1000, 0), 30, dict(M, overshoot_rate=0, jitter_px=0, curvature=0), random.Random(4))
    speeds = [math.hypot(b.x - a.x, b.y - a.y) / b.delay_ms for a, b in zip(pts, pts[1:])]
    n = len(speeds)
    mid = max(speeds[n // 3: 2 * n // 3])
    assert speeds[0] < mid / 2 and speeds[-1] < mid / 2


def test_overshoot_passes_target():
    pts = mouse_path((0, 300), (800, 300), 30, dict(M, overshoot_rate=1.0, jitter_px=0), random.Random(5))
    assert max(p.x for p in pts) > 805
    assert (pts[-1].x, pts[-1].y) == (800, 300)


def test_point_in_box_inside():
    rng = random.Random(6)
    box = {"x": 10, "y": 20, "width": 100, "height": 30}
    for _ in range(500):
        x, y = point_in_box(box, rng)
        assert 10 < x < 110 and 20 < y < 50


def test_scroll_plan_sums_up():
    plan = scroll_plan(1234, S, random.Random(7))
    assert sum(d for d, _ in plan) == 1234
    assert len(plan) > 5
    assert sum(d for d, _ in scroll_plan(-500, S, random.Random(8))) == -500
