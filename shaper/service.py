"""Run the local prompt interpreter, image worker and map in one memory-limited container."""
import json
import argparse
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from .config import ROOT


def main(argv=None):
    started = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--existing-map', action='store_true', help='Use the map already listening on port 8002.')
    parser.add_argument('--cache-dir', type=Path, default=ROOT/'.cache')
    parser.add_argument('--startup-report', type=Path, help='Save local time to readiness.')
    args = parser.parse_args(argv)
    cache = args.cache_dir.resolve()
    children = []
    for port in [18109, 18089, 8009, 8000] + ([] if args.existing_map else [8002]):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(('127.0.0.1', port))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def terminate(signum, frame):
        raise SystemExit(128 + signum)
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, terminate)
    def launch(*args):
        children.append(subprocess.Popen([sys.executable, *args], cwd=ROOT, start_new_session=True))
    def wait_for(url, field, value):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            check_children()
            try:
                with opener.open(url, timeout=3) as response:
                    if json.load(response).get(field) == value:
                        return
            except (OSError, urllib.error.URLError):
                pass
            time.sleep(.25)
        raise RuntimeError(f'Timed out waiting for {url}')
    def check_children():
        for p in children:
            if p.poll() is not None:
                raise RuntimeError(f'{p.args} exited with {p.returncode}')

    try:
        launch('-m', 'shaper.interpreter_server')
        wait_for('http://127.0.0.1:18109/health', 'status', 'ok')
        launch('-m', 'shaper.image_server', '--cache-dir', str(cache/'image-candidates'))
        wait_for('http://127.0.0.1:8009/ready', 'status', 'ready')
        launch('-m', 'shaper.hybrid_server',
               '--image-url', 'http://127.0.0.1:8009', '--cache-dir', str(cache/'hybrid'))
        wait_for('http://127.0.0.1:8000/ready', 'status', 'ready')
        if not args.existing_map:
            launch('-m', 'uvicorn', 'route_planner.api:app', '--host', os.getenv('SHAPER_MAP_HOST', '127.0.0.1'),
                   '--port', '8002', '--workers', '1')
        wait_for('http://127.0.0.1:8002/health', 'status', 'ok')
        if args.startup_report:
            args.startup_report.write_text(json.dumps({'seconds_to_ready':time.monotonic()-started,
                'existing_map':args.existing_map, 'child_pids':[p.pid for p in children]}, indent=2)+'\n')
        while True:
            check_children()
            time.sleep(.5)
    finally:
        for p in reversed(children):
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for p in reversed(children):
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()


if __name__ == '__main__':
    main()
