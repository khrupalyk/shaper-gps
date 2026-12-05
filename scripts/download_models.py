"""Explicit, checksum-verified preparation of the five serving assets."""
import argparse
import hashlib
from http.client import IncompleteRead
import json
from pathlib import Path
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT/'shaper/data/service.lock.json').read_text())


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def download(url, destination, checksum, size=None):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and sha256(destination) == checksum:
        print('Verified', destination, flush=True)
        return
    temporary = destination.with_suffix(destination.suffix+'.part')
    try:
        temporary.unlink(missing_ok=True)
        offset = 0
        for attempt in range(4):
            headers = {'User-Agent': 'shaper/0.2'}
            if offset:
                headers['Range'] = f'bytes={offset}-'
            request = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=120) as source:
                    partial = source.status == 206
                    if partial and not source.headers.get('Content-Range', '').startswith(f'bytes {offset}-'):
                        raise ValueError('Unexpected download range for '+destination.name)
                    with temporary.open('ab' if offset and partial else 'wb') as output:
                        while chunk := source.read(4*1024*1024):
                            output.write(chunk)
            except (ConnectionError, TimeoutError, IncompleteRead, urllib.error.URLError) as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code < 500 and exc.code not in (408, 429):
                    raise
                if attempt == 3:
                    raise ValueError(f'Download failed for {destination.name}: {exc}') from exc
            else:
                received = temporary.stat().st_size
                if size is None or received == size:
                    break
                if received > size or attempt == 3:
                    raise ValueError(f'Unexpected size for {destination.name}: got {received}, expected {size}')
            if size is not None and temporary.is_file():
                offset = temporary.stat().st_size
            print(f'Retrying {destination.name} at byte {offset}', flush=True)
        if sha256(temporary) != checksum:
            raise ValueError('SHA-256 mismatch for '+destination.name)
        temporary.replace(destination)
        print('Downloaded and verified', destination, flush=True)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_decoder(destination):
    import torch
    from safetensors.torch import load_file, save_file
    url = 'https://huggingface.co/IDKiro/sdxs-512-dreamshaper/resolve/76f720262bb051da75666b22c902a78c8e16c763/vae/diffusion_pytorch_model.safetensors'
    with tempfile.TemporaryDirectory(prefix='shaper-decoder-') as temporary:
        source = Path(temporary)/'source.safetensors'
        download(url, source, 'd7956d561b1efbd861ad9b03fd8f01510f9e87eddc07bdfd20837009433f6ee5', 9793292)
        tensors = load_file(str(source), device='cpu')
        tensors = {k:v.to(torch.float16) if v.is_floating_point() else v for k,v in tensors.items()}
        destination.parent.mkdir(parents=True, exist_ok=True)
        part = destination.with_suffix('.part')
        try:
            save_file(tensors, str(part))
            if sha256(part) != LOCK['image_profile']['decoder_sha256']:
                raise ValueError('Prepared decoder checksum mismatch')
            part.replace(destination)
        finally:
            part.unlink(missing_ok=True)


def prepare_tokenizer(destination):
    from transformers import CLIPTokenizer
    lock = json.loads((ROOT/'assets/sources/clip-tokenizer.lock.json').read_text())
    for row in lock['sources']:
        if sha256(ROOT/row['path']) != row['sha256']:
            raise ValueError('Tokenizer source checksum mismatch: '+row['path'])
    tokenizer = CLIPTokenizer.from_pretrained(str(ROOT/'assets/sources/clip-tokenizer'), local_files_only=True)
    backend = tokenizer.backend_tokenizer
    backend.no_truncation()
    backend.no_padding()
    encoded = backend.to_str()+'\n'
    expected = next(row['sha256'] for row in LOCK['model_files'] if row['role']=='CLIP token counter')
    if hashlib.sha256(encoded.encode()).hexdigest() != expected:
        raise ValueError('Prepared tokenizer checksum mismatch; use the pinned preparation dependencies')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true', help='Check all files without downloads or conversion.')
    args = parser.parse_args()
    qwen = LOCK['interpreter']
    profile = LOCK['image_profile']
    urls = {
        'Qwen interpreter':f"https://huggingface.co/{qwen['repo']}/resolve/{qwen['revision']}/{qwen['filename']}",
        'image generator':f"https://huggingface.co/{profile['repository']}/resolve/{profile['revision']}/DreamShaper8_LCM.safetensors",
        'foreground model':LOCK['foreground_release'],
    }
    for row in LOCK['model_files']:
        path = ROOT/row['path']
        if path.is_file() and path.stat().st_size == row['bytes'] and sha256(path) == row['sha256']:
            print('Verified', row['path'], flush=True)
            continue
        if args.verify_only:
            raise ValueError('Missing or altered serving asset: '+row['path'])
        if row['role'] == 'image decoder':
            prepare_decoder(path)
        elif row['role'] == 'CLIP token counter':
            prepare_tokenizer(path)
        else:
            download(urls[row['role']], path, row['sha256'], row['bytes'])
        if path.stat().st_size != row['bytes'] or sha256(path) != row['sha256']:
            raise ValueError('Prepared asset checksum mismatch: '+row['path'])
    print('Five serving assets verified:', LOCK['total_bytes'], 'bytes')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, ImportError) as exc:
        sys.exit(str(exc))
