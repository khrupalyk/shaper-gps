"""Install or verify the pinned local Qwen and DreamShaper CPU runtimes."""
import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile

from download_models import ROOT, LOCK, download, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    release = json.loads((ROOT/'runtime.lock.json').read_text())
    key = platform.system()+'-'+platform.machine()
    spec = release['assets'].get(key)
    if not spec:
        parser.error('No pinned Qwen binary for '+key+'. Use the Docker build.')
    destination = ROOT/'.runtime'/release['version']
    archive = destination/spec['filename']
    if not args.verify_only:
        download(f"https://github.com/ggml-org/llama.cpp/releases/download/{release['version']}/{spec['filename']}",archive,spec['sha256'])
        with tarfile.open(archive) as source:
            source.extractall(destination, filter='data')
    if not archive.is_file() or sha256(archive) != spec['sha256']:
        parser.error('Pinned Qwen runtime archive is missing or altered.')
    with tarfile.open(archive) as source:
        for member in source.getmembers():
            if member.isfile() and (member.name.endswith('llama-server') or '.dylib' in member.name or '.so' in member.name):
                import hashlib
                with source.extractfile(member) as stream:
                    expected = hashlib.file_digest(stream,'sha256').hexdigest()
                installed = destination/member.name
                if not installed.is_file() or sha256(installed) != expected:
                    parser.error('Qwen runtime file is missing or altered: '+member.name)
    runtime_lock = ROOT/'.runtime/sd-runtime.lock.json'
    if runtime_lock.is_file():
        runtime = json.loads(runtime_lock.read_text())
        if runtime['revision'] != LOCK['sd_cpp_revision']:
            parser.error('Native image runtime revision mismatch.')
        for row in runtime['files']:
            if not (ROOT/row['path']).is_file() or sha256(ROOT/row['path']) != row['sha256']:
                parser.error('Native image runtime file is missing or altered.')
    elif args.verify_only:
        parser.error('Native image runtime missing. Run this script without --verify-only.')
    else:
        destination = ROOT/'.runtime/sd-build/bin/sd-server'
        destination.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='shaper-native-') as temporary:
            source = Path(temporary)/'source'
            subprocess.run(['git','init',str(source)],check=True)
            subprocess.run(['git','-C',str(source),'fetch','--depth','1','https://github.com/leejet/stable-diffusion.cpp.git',LOCK['sd_cpp_revision']],check=True)
            subprocess.run(['git','-C',str(source),'checkout','--detach','FETCH_HEAD'],check=True)
            subprocess.run(['git','-C',str(source),'submodule','update','--init','--depth','1','ggml'],check=True)
            build = Path(temporary)/'build'
            subprocess.run(['cmake','-S',str(source),'-B',str(build),'-DCMAKE_BUILD_TYPE=Release',
                '-DSD_BUILD_EXAMPLES=ON','-DSD_SERVER_BUILD_FRONTEND=OFF','-DSD_WEBP=OFF','-DSD_WEBM=OFF',
                '-DGGML_NATIVE=OFF','-DGGML_METAL=OFF','-DGGML_CUDA=OFF'],check=True)
            subprocess.run(['cmake','--build',str(build),'--target','sd-server','-j4'],check=True)
            shutil.copyfile(build/'bin/sd-server',destination)
            destination.chmod(0o755)
            runtime_lock.write_text(json.dumps({'revision':LOCK['sd_cpp_revision'],'files':[
                {'path':str(destination.relative_to(ROOT)),'size':destination.stat().st_size,'sha256':sha256(destination)}]},indent=2)+'\n')
    print('Both pinned CPU runtimes verified.')


if __name__ == '__main__':
    main()
