"""Boundaries for the local onboarding server and numerical calibration."""
import http.client
import json
import os
import threading

import pytest

from human_browser.gui import LocalServer, MAX_BODY, motor_profile
from human_browser.paths import state_dir


def profile():
    return {'typing': {'cadence_ms': [[140, 70]] * 25, 'rollover': True},
            'scroll': {'gesture_samples': [[[12, 8], [11, 9]]]}, 'mouse': {'speed': 1.1}}


@pytest.fixture
def gui():
    server = LocalServer()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def request(server, path='/api/status', method='GET', data=None, **headers):
    connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
    if data is not None:
        data = json.dumps(data)
    try:
        connection.request(method, path, data, headers=headers)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def auth(server):
    return {'X-Human-Browser-Token': server.controller.token, 'Origin': server.origin,
            'Content-Type': 'application/json'}


def test_public_assets_contain_no_capability_and_cannot_read_files(gui):
    code, headers, body = request(gui, '/')
    assert code == 200 and b'Shinobi' in body
    assert gui.controller.token.encode() not in body
    assert "frame-ancestors 'none'" in headers['Content-Security-Policy']
    assert headers['Cache-Control'] == 'no-store'
    assert request(gui, '/../../config.yaml')[0] == 404
    assert request(gui, '/api/config')[0] == 403


def test_api_rejects_missing_wrong_and_non_ascii_token(gui):
    for token in ('', 'wrong', '\xe9'):
        assert request(gui, **{'X-Human-Browser-Token': token})[0] == 403
    assert request(gui, **auth(gui))[0] == 200


def test_rebinding_and_cross_origin_requests_are_rejected(gui):
    assert request(gui, Host='untrusted.example')[0] == 421
    headers = auth(gui)
    headers['Origin'] = 'https://untrusted.example'
    assert request(gui, **headers)[0] == 403
    assert request(gui, '/api/calibration', 'POST', profile(), **headers)[0] == 403
    headers.pop('Origin')
    assert request(gui, '/api/calibration', 'POST', profile(), **headers)[0] == 403
    assert not state_dir().exists()


def test_calibration_persists_only_bounded_numbers(gui):
    code, _, body = request(gui, '/api/calibration', 'POST', profile(), **auth(gui))
    assert code == 200 and json.loads(body)['samples'] == 25
    stored = json.loads((state_dir() / 'motor-profile.json').read_text())
    assert stored == profile()
    malicious = profile() | {'text': 'PRIVATE_FIXTURE', 'path': '/unrelated'}
    assert request(gui, '/api/calibration', 'POST', malicious, **auth(gui))[0] == 400
    assert json.loads((state_dir() / 'motor-profile.json').read_text()) == stored


def test_request_size_and_format_are_limited(gui):
    headers = auth(gui)
    headers['Content-Type'] = 'text/plain'
    assert request(gui, '/api/calibration', 'POST', profile(), **headers)[0] == 415
    headers['Content-Type'] = 'application/json'
    headers['Content-Length'] = str(MAX_BODY + 1)
    assert request(gui, '/api/calibration', 'POST', profile(), **headers)[0] == 413


@pytest.mark.parametrize('field,value', [('typing', {'cadence_ms': [[float('nan'), 50]] * 20, 'rollover': True}),
                                       ('mouse', {'speed': True}), ('mouse', {'speed': 4}),
                                       ('scroll', {'gesture_samples': [[[-1, 10]]]}),
                                       ('typing', {'cadence_ms': [[100, 50]], 'rollover': True})])
def test_invalid_numerical_profiles_are_rejected(field, value):
    data = profile()
    data[field] = value
    with pytest.raises(ValueError):
        motor_profile(data)


def test_capability_file_is_private_without_changing_parent_permissions(tmp_path):
    from human_browser.gui import _ready_file
    tmp_path.chmod(0o755)
    path = tmp_path / 'ready.json'
    _ready_file(path, {'token': 'test-capability'})
    assert json.loads(path.read_text()) == {'token': 'test-capability'}
    if os.name != 'nt':
        assert tmp_path.stat().st_mode & 0o777 == 0o755
        assert path.stat().st_mode & 0o777 == 0o600
