"""Machine-readable operations used by the native onboarding application."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

import yaml

from .config import load_config
from .paths import chrome_binary, private_dir, state_dir


def runtime_command(*args: str) -> list[str]:
    if getattr(sys, 'frozen', False):
        return [sys.executable, *args]
    executable = Path(sys.executable)
    if executable.name.lower() == 'pythonw.exe' and executable.with_name('python.exe').is_file():
        executable = executable.with_name('python.exe')
    return [str(executable), '-m', 'human_browser', *args]


def mcp_config() -> dict:
    command, *args = runtime_command('serve')
    return {'mcpServers': {'human-browser-community': {'command': command, 'args': args}}}


def status() -> dict:
    cfg = load_config()
    try:
        binary, error = chrome_binary(cfg['chrome'].get('binary')), None
    except (ValueError, RuntimeError) as exc:
        binary, error = None, str(exc)
    profile = cfg.get('motor_profile')
    return {'chrome': binary, 'chrome_error': error,
            'calibrated': bool(profile and Path(profile).expanduser().is_file()),
            'data_dir': str(state_dir()), 'mcp_config': mcp_config()}


def set_chrome(selected: str) -> None:
    candidate = Path(selected).expanduser()
    if candidate.suffix.lower() == '.app':
        candidate = candidate / 'Contents' / 'MacOS' / 'Google Chrome'
    binary = chrome_binary(str(candidate))
    # Discovery override must be a runnable local executable, never a URL.
    if not os.access(binary, os.X_OK):
        raise ValueError('The selected file is not an executable Chrome binary.')
    path = Path(os.environ.get('HUMAN_BROWSER_CONFIG') or state_dir() / 'config.yaml')
    data = yaml.safe_load(path.read_text(encoding='utf-8')) if path.exists() else {}
    data = data or {}
    if not isinstance(data, dict) or not isinstance(data.get('chrome', {}), dict):
        raise ValueError('Settings must be a YAML object with a chrome section.')
    data.setdefault('chrome', {})['binary'] = binary
    private_dir(path.parent)
    fd, temporary = tempfile.mkstemp(prefix='.config-', suffix='.yaml', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            yaml.safe_dump(data, stream, allow_unicode=True)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
