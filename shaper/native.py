"""Verified native files and bounded HTTP transport for DreamShaper."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import urllib.error
import urllib.request
from .common import BackendTimeout, BackendUnavailable, GenerationError

def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def checked_file(path, expected, size=None):
    path = Path(path)
    if (size is not None and path.stat().st_size != size) or digest(path) != expected:
        raise BackendUnavailable('Checksum mismatch: '+str(path))
    return path



class NativeWorker:

    def _request(self, route, payload=None, *, timeout):
        request = urllib.request.Request(self.base_url+route,
            data=None if payload is None else json.dumps(payload).encode(), headers={'Content-Type': 'application/json'})
        try:
            with self.opener.open(request, timeout=timeout) as response:
                raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise GenerationError('Native response is too large')
            return json.loads(raw)
        except (TimeoutError, socket.timeout) as exc:
            raise BackendTimeout('Native generation timed out') from exc
        except urllib.error.HTTPError as exc:
            raise GenerationError('Native worker returned HTTP '+str(exc.code)) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise BackendTimeout('Native generation timed out') from exc
            raise BackendUnavailable('Native worker is unavailable') from exc
        except (ValueError, UnicodeError) as exc:
            raise GenerationError('Native worker returned malformed JSON') from exc

    def check_ready(self):
        if self.closed or self.process is None or self.process.poll() is not None:
            raise BackendUnavailable('Native image worker is not running; restart the service')
        status = self._request('/sdcpp/v1/models/status', timeout=2)
        if not isinstance(status, dict) or status.get('state') != 'ready':
            raise BackendUnavailable('Native image model is not ready')

    def close(self):
        self.closed = True
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        if self.log is not None:
            self.log.close()
