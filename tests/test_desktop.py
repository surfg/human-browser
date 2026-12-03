import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from human_browser.desktop import mcp_config, set_chrome, status
from human_browser.paths import state_dir


def test_frozen_worker_configuration_uses_executable_directly():
    with patch('human_browser.desktop.sys.frozen', True, create=True), patch('human_browser.desktop.sys.executable', '/Applications/Human Browser.app/Contents/Resources/worker/HumanBrowserMCP'):
        entry = mcp_config()['mcpServers']['human-browser-community']
    assert entry['args'] == ['serve']
    assert entry['command'].endswith('/HumanBrowserMCP')


def test_status_does_not_create_user_data():
    with patch('human_browser.desktop.chrome_binary', side_effect=RuntimeError('Chrome missing')):
        result = status()
    assert result['chrome'] is None and result['calibrated'] is False
    assert not state_dir().exists()


def test_select_chrome_preserves_security_and_other_settings(tmp_path):
    root = state_dir()
    root.mkdir(parents=True)
    config = root / 'config.yaml'
    config.write_text('security:\n  allow_javascript: false\ntyping:\n  cpm: 300\n')
    app = tmp_path / 'Google Chrome.app/Contents/MacOS/Google Chrome'
    app.parent.mkdir(parents=True)
    app.write_text('#!/bin/sh\n')
    app.chmod(0o700)
    set_chrome(str(tmp_path / 'Google Chrome.app'))
    data = yaml.safe_load(config.read_text())
    assert data['chrome']['binary'] == str(app)
    assert data['security']['allow_javascript'] is False
    assert data['typing']['cpm'] == 300
    if os.name != 'nt':
        assert config.stat().st_mode & 0o777 == 0o600


def test_non_executable_selection_does_not_change_configuration(tmp_path):
    fixture = tmp_path / 'not-chrome'
    fixture.touch()
    with patch('human_browser.desktop.os.access', return_value=False):
        with pytest.raises(ValueError):
            set_chrome(str(fixture))
    assert not state_dir().exists()
