"""Serve a pinned four-step image experiment on loopback using the shared contour pipeline."""
import argparse
import base64
import errno
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request

import cv2
from PIL import Image
from tokenizers import Tokenizer
import uvicorn

from .native import NativeWorker, checked_file, digest
from .config import ROOT, SERVICE_LOCK, IMAGE_PROFILE
from .api import managed_app
from .image import ImageShapeModel
from .common import BackendUnavailable, GenerationError

from . import foreground

RULE = r'.*(attn[12]|self_attn|mlp|ff)\..*\.weight$=q4_0'


class StudioRenderer(NativeWorker):
    """Reuse the bounded native HTTP transport and owned-process shutdown."""
    def __init__(self, profile, port, cache_dir):
        self.profile = profile
        self.process = self.log = None
        self.closed = False
        model = checked_file(ROOT/profile.path, profile.sha256)
        lock = json.loads((ROOT/'.runtime/sd-runtime.lock.json').read_text())
        server_row = next(r for r in lock['files'] if r['path'].endswith('/sd-server'))
        server = checked_file(ROOT/server_row['path'], server_row['sha256'])
        token_path = checked_file(ROOT/'models/sd-turbo-native-tokenizer/tokenizer.json',
                                  '7f689a892b63601b1162a235c5c002202783c997af79d9580345f15c4d581aaa')
        decoder = checked_file(ROOT/profile.decoder, profile.decoder_sha256)
        self.tokenizer = Tokenizer.from_file(str(token_path))
        self.model_key = profile.name
        package_bytes = model.stat().st_size + token_path.stat().st_size + decoder.stat().st_size
        self.foreground = None
        segmenter_sha = '309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8'
        if profile.segment_foreground:
            path = checked_file(ROOT/'models/foreground/u2netp.onnx', segmenter_sha)
            package_bytes += path.stat().st_size
            self.foreground = foreground.ForegroundMask(path)
        interpreter = SERVICE_LOCK['interpreter']
        if package_bytes + interpreter['size'] > 3_000_000_000:
            raise BackendUnavailable('Image package and pinned interpreter exceed the model budget')
        self.identity = {'profile': vars(profile), 'renderer_sha256': digest(__file__),
                         'runtime_sha256': server_row['sha256'], 'steps': 4, 'cpu_threads': 4, 'weight_rules': RULE}
        self.provenance = {'model': profile.name, 'model_sha256': profile.sha256, 'base_repository': profile.repository,
                           'base_revision': profile.revision, 'runtime_revision': lock['revision'],
                           'cpu_threads': 4, 'gpu': False, 'total_package_bytes': package_bytes}
        if self.foreground is not None:
            self.identity.update(segmenter_sha256=segmenter_sha, mask_code_sha256=digest(foreground.__file__),
                                 opencv_version=cv2.__version__)
            self.provenance.update(segmenter='U2NETP', segmenter_sha256=segmenter_sha)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.base_url = f'http://127.0.0.1:{port}'
        self.port = port
        self.command = [
            str(server), '-m', str(model), '--taesd', str(decoder), '--backend', 'cpu',
            '--params-backend', 'disk', '--threads', '4', '--flash-attn', 'on', '--rng', 'cpu',
            '--type', 'f16', '--tensor-type-rules', RULE, '--prediction', 'eps',
            '--sampling-method', profile.sampler.lower(), '--scheduler', profile.scheduler,
            '--steps', '4', '--cfg-scale', str(profile.cfg), '--listen-ip', '127.0.0.1',
            '--listen-port', str(port),
        ]
        if profile.sampler == 'LCM':
            self.command.extend(['--clip-skip', '1', '--batched-cfg', 'off'])
        cache_dir.mkdir(parents=True, exist_ok=True)
        self.log = tempfile.NamedTemporaryFile(mode='w', prefix=profile.name+'-', suffix='.log', dir=cache_dir, delete=False)
        try:
            self._start_worker()
            if profile.segment_foreground:
                self._stop_worker()
        except BaseException:
            self.close()
            raise

    def _start_worker(self):
        # Check for a listener without binding over the last worker's closing connections.
        with socket.socket() as probe:
            probe.settimeout(1)
            try:
                probe.connect(('127.0.0.1', self.port))
            except ConnectionRefusedError:
                pass
            else:
                raise OSError(errno.EADDRINUSE, f'Native image worker port {self.port} is already in use')
        try:
            self.process = subprocess.Popen(self.command, stdout=self.log, stderr=subprocess.STDOUT,
                env={**os.environ, 'VECLIB_MAXIMUM_THREADS': '4', 'OMP_NUM_THREADS': '4'})
            deadline = time.monotonic() + 60
            while self.process.poll() is None and time.monotonic() < deadline:
                try:
                    super().check_ready()
                    break
                except BackendUnavailable:
                    time.sleep(.15)
            else:
                raise BackendUnavailable(f'Image model startup failed. See {self.log.name}')
        except BaseException:
            self._stop_worker()
            raise

    def _stop_worker(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None

    def check_ready(self):
        if self.profile.segment_foreground and self.process is None and not self.closed:
            # Startup has already verified the model. The dormant worker is intentional.
            return
        super().check_ready()

    def render(self, text, seed):
        profile = self.profile
        prompt = profile.prompt.format(text=text.rstrip(' .'))
        if len(self.tokenizer.encode(prompt).ids) > 77:
            raise ValueError('Description exceeds the image model token limit.')
        self.check_ready()
        if self.process is None:
            self._start_worker()
        try:
            data = self._request('/sdapi/v1/txt2img', {
                'prompt': prompt, 'width': profile.size, 'height': profile.size,
                'negative_prompt': profile.negative, 'steps': 4, 'cfg_scale': profile.cfg,
                'seed': seed, 'sampler_name': profile.sampler, 'scheduler': profile.scheduler,
                'batch_size': 1}, timeout=100)
        finally:
            if profile.segment_foreground:
                # Free the diffusion scratch space before masking or waking the text model.
                self._stop_worker()
        if not isinstance(data, dict) or not isinstance(data.get('images'), list) or len(data['images']) != 1:
            raise GenerationError('Expected one generated image')
        try:
            with Image.open(io.BytesIO(base64.b64decode(data['images'][0], validate=True))) as image:
                if image.size != (profile.size, profile.size):
                    raise GenerationError('Unexpected generated image dimensions')
                rgb = image.convert('RGB')
                return self.foreground(rgb) if self.foreground is not None else rgb
        except (OSError, ValueError, TypeError) as exc:
            raise GenerationError('Malformed image model response') from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8009)
    parser.add_argument('--native-port', type=int, default=18089)
    parser.add_argument('--cache-dir', type=Path, default=ROOT/'.cache/image-candidates')
    args = parser.parse_args()
    cv2.setNumThreads(1)
    renderer = StudioRenderer(IMAGE_PROFILE, args.native_port, args.cache_dir)
    try:
        model = ImageShapeModel(renderer, args.cache_dir/'contours')
        uvicorn.run(managed_app(model, renderer.close), host='127.0.0.1', port=args.port, log_level='warning')
    finally:
        renderer.close()


if __name__ == '__main__':
    main()
