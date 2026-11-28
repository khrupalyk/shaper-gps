"""Explicit checksum-verified downloads for reproducible catalogue compilation."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser();p.add_argument('--verify-only',action='store_true');args=p.parse_args()
    for item in json.loads((ROOT/'assets/sources.lock.json').read_text())['sources']:
        path=ROOT/item['path']
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()==item['sha256']:
            print('Verified',item['path']);continue
        if args.verify_only:raise SystemExit('Missing or altered source: '+item['path'])
        path.parent.mkdir(parents=True,exist_ok=True)
        part=path.with_suffix(path.suffix+'.part')
        try:
            with urllib.request.urlopen(item['url'],timeout=120) as response,part.open('wb') as output:
                while chunk:=response.read(1024*1024):output.write(chunk)
            if part.stat().st_size!=item['bytes'] or hashlib.sha256(part.read_bytes()).hexdigest()!=item['sha256']:
                raise ValueError('Source checksum mismatch: '+item['path'])
            part.replace(path)
        finally:part.unlink(missing_ok=True)
        print('Downloaded',item['path'])


if __name__=='__main__':main()
