"""Launch the pinned Qwen interpreter with bounded CPU memory use."""
import argparse
import os
from pathlib import Path

from .config import ROOT, QWEN
from .native import checked_file


def server_command(binary=None):
    model = checked_file(ROOT/'models'/QWEN['filename'], QWEN['sha256'], QWEN['size'])
    configured = binary or os.environ.get('LLAMA_SERVER')
    if configured:
        executable = Path(configured).expanduser().resolve()
    elif Path('/opt/llama/llama-server').is_file():
        executable = Path('/opt/llama/llama-server')
    else:
        candidates = sorted((ROOT/'.runtime/b12144').rglob('llama-server'))
        if not candidates:
            raise ValueError('Qwen runtime missing. Run scripts/install_runtime.py or set LLAMA_SERVER.')
        executable = candidates[0]
    if not executable.is_file():
        raise ValueError('Qwen runtime missing: ' + str(executable))
    return [str(executable), '--model', str(model), '--alias', QWEN['alias'],
            '--host', '127.0.0.1', '--port', '18109', '--ctx-size', '1024',
            '--threads', '4', '--threads-batch', '4', '--n-gpu-layers', '0',
            '--parallel', '1', '--jinja', '--reasoning', 'off',
            '--chat-template-kwargs', '{"enable_thinking":false}',
            '--batch-size', '128', '--ubatch-size', '64', '--cache-ram', '0',
            '--device', 'none', '--no-repack', '--no-warmup', '--sleep-idle-seconds', '1']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', help='Override LLAMA_SERVER and automatic runtime discovery.')
    args = parser.parse_args()
    try:
        command = server_command(args.binary)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    os.execv(command[0], command)


if __name__ == '__main__':
    main()
