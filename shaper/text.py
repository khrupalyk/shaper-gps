"""Bounded loopback HTTP client for the Qwen interpreter."""
import json
import socket
import urllib.error
import urllib.request
from .common import BackendTimeout, BackendUnavailable, GenerationError

class LlamaClient:
    def __init__(self, base_url, timeout):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # Local inference must not be routed through environment HTTP proxies.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, route, body=None, *, timeout=None):
        request = urllib.request.Request(
            self.base_url + route,
            data=None if body is None else json.dumps(body, allow_nan=False).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.opener.open(request, timeout=self.timeout if timeout is None else timeout) as response:
                raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise GenerationError("Local model response exceeded 1 MB.")
            return json.loads(raw)
        except (socket.timeout, TimeoutError) as exc:
            raise BackendTimeout("Local model request timed out.") from exc
        except urllib.error.HTTPError as exc:
            raise BackendUnavailable("Local model returned HTTP {}. Check the runtime log.".format(exc.code)) from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise BackendTimeout("Local model request timed out.") from exc
            raise BackendUnavailable("Cannot reach the Qwen interpreter at {}. Start the application with python -m shaper."
                                     .format(self.base_url)) from exc
        except (ValueError, UnicodeError) as exc:
            raise GenerationError("Local model returned an invalid response envelope.") from exc

