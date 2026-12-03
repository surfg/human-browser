"""Install only this checkout's environment, choosing native Python on macOS."""
from pathlib import Path
import argparse
import platform
import shutil
import subprocess
import sys


def python_request():
    if sys.platform == 'darwin':
        result = subprocess.run(['/usr/sbin/sysctl', '-n', 'hw.optional.arm64'],
                                capture_output=True, text=True, check=False)
        arm = result.stdout.strip() == '1' or platform.machine() == 'arm64'
        return 'cpython-3.12-macos-aarch64-none' if arm else '3.12'
    return '3.12'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dev', action='store_true', help='Include development tools')
    parser.add_argument('--print-command', action='store_true', help='Preview without installing')
    args = parser.parse_args()
    uv = shutil.which('uv')
    if not uv:
        parser.exit(1, 'Install uv first: https://docs.astral.sh/uv/\n')
    command = [uv, 'sync', '--locked', '--python', python_request()]
    if args.dev:
        command += ['--extra', 'dev']
    if args.print_command:
        print(command)
        return
    subprocess.run(command, cwd=Path(__file__).resolve().parents[1], check=True)
    print('Installed. Next: uv run --locked human-browser doctor')


if __name__ == '__main__':
    main()
