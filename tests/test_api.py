"""Regression coverage for the retained internal generation API."""
import threading
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

from shaper.api import create_app
from shaper.common import BackendTimeout, BackendUnavailable, GenerationError


class Model:
    backend = 'hybrid'
    model_key = 'test-hybrid'
    last_run = {'provenance':{'method':'test'}}

    def check_ready(self):
        pass

    def generate(self, text, points):
        return [[-1, -1], [1, -1], [0, 1]]


def test_internal_api_has_no_old_ui_or_environment_selected_backend(monkeypatch):
    monkeypatch.setenv('SHAPER_BACKEND', 'local')
    with TestClient(create_app(Model())) as client:
        assert client.get('/').status_code == 404
        assert client.get('/ui/index.html').status_code == 404
        assert client.get('/config').json()['backend'] == 'hybrid'
        assert client.get('/ready').status_code == 200
        response = client.post('/generate', json={'text':'triangle','points':3})
        assert response.status_code == 200
        assert response.json()['provenance'] == {'method':'test'}


@pytest.mark.parametrize('error,status', [
    (ValueError('input'),422), (BackendTimeout('timeout'),504),
    (BackendUnavailable('unavailable'),503), (GenerationError('invalid'),502),
])
def test_generation_errors_release_capacity(error, status):
    model = Model()
    def fail(*args):
        raise error
    model.generate = fail
    with TestClient(create_app(model)) as client:
        for _ in range(2):
            assert client.post('/generate',json={'text':'shape','points':3}).status_code == status


def test_concurrent_generation_rejects_busy_request():
    model = Model()
    entered, release = threading.Event(), threading.Event()
    def generate(*args):
        entered.set()
        assert release.wait(5)
        return [[-1,-1],[1,-1],[0,1]]
    model.generate = generate
    with TestClient(create_app(model)) as client, ThreadPoolExecutor() as executor:
        future = executor.submit(client.post,'/generate',json={'text':'shape','points':3})
        try:
            assert entered.wait(5)
            response = client.post('/generate',json={'text':'shape','points':3})
            assert response.status_code == 429 and response.headers['retry-after'] == '1'
        finally:
            release.set()
        assert future.result().status_code == 200
