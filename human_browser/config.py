"""Load config.yaml with defaults."""
from __future__ import annotations

import copy
import json
import os
import warnings
from pathlib import Path

from .paths import state_dir

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PATH = state_dir() / "config.yaml"

DEFAULTS: dict = {
    "chrome": {
        "binary": None,
        "port": 0,
        "profile_dir": None,
        "window_size": [1440, 900],
        "start_url": "about:blank",
        "headless": False,
        "background": True,
    },
    "security": {"allow_javascript": False, "allow_file_urls": False},
    "typing": {
        "cpm": 260, "jitter": 0.35, "typo_rate": 0.03, "typo_run_on": [0, 2],
        "notice_pause_ms": [250, 700], "space_extra_ms": [30, 180],
        "think_rate": 0.02, "think_pause_ms": [400, 1400], "key_hold_ms": [35, 95],
    },
    "mouse": {
        "speed": 1.0, "fitts_a_ms": 90, "fitts_b_ms": 120, "curvature": 0.18,
        "jitter_px": 0.9, "overshoot_rate": 0.25, "overshoot_min_distance": 250,
        "sample_ms": [7, 12], "hover_before_click_ms": [70, 260], "click_hold_ms": [55, 125],
    },
    "scroll": {
        "tick_px": [60, 130], "tick_gap_ms": [14, 45], "burst_ticks": [3, 8],
        "burst_pause_ms": [140, 520],
    },
    "reading": {"pause_s": [1.2, 3.5], "drift_rate": 0.5},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | os.PathLike | None = None, overrides: dict | None = None) -> dict:
    path = Path(path or os.environ.get("HUMAN_BROWSER_CONFIG") or state_dir() / "config.yaml")
    data = {}
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError("Config must be a YAML mapping")
    cfg = _merge(DEFAULTS, data)
    if not cfg.get("motor_profile") and (state_dir() / "motor-profile.json").exists():
        cfg["motor_profile"] = str(state_dir() / "motor-profile.json")
    if cfg.get("motor_profile"):
        profile_path = Path(cfg["motor_profile"]).expanduser()
        if not profile_path.is_absolute():
            profile_path = path.resolve().parent / profile_path
        if profile_path.exists():
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            cfg = _merge(cfg, {k: profile[k] for k in ("typing", "scroll", "mouse") if k in profile})
        else:
            warnings.warn(f"Motor profile not found: {profile_path}; using base settings", stacklevel=2)
    if overrides:
        cfg = _merge(cfg, overrides)
    cfg["chrome"]["profile_dir"] = str(Path(cfg["chrome"].get("profile_dir") or state_dir() / "chrome").expanduser().resolve())
    for key in ("allow_javascript", "allow_file_urls"):
        if not isinstance(cfg["security"].get(key), bool):
            raise ValueError(f"security.{key} must be true or false")
    if not isinstance(cfg["chrome"]["port"], int) or cfg["chrome"]["port"] != 0:
        raise ValueError("chrome.port must be 0 (automatic profile-specific port)")
    return cfg
