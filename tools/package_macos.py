"""Package a built macOS app as a ZIP for GitHub Releases."""
from pathlib import Path
import argparse
import hashlib
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def package_app(app: Path, output_dir: Path) -> Path:
    app = app.resolve()
    with (app / 'Contents/Info.plist').open('rb') as stream:
        info = plistlib.load(stream)
    executable = app / 'Contents/MacOS' / info['CFBundleExecutable']
    architectures = subprocess.check_output(['lipo', '-archs', str(executable)], text=True).strip().split()
    architecture = 'universal' if len(architectures) > 1 else architectures[0]
    if architecture not in ('arm64', 'x86_64', 'universal'):
        raise ValueError('Unsupported macOS app architecture')
    subprocess.run(['codesign', '--verify', '--deep', '--strict', str(app)], check=True)
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f'Human-Browser-macOS-{architecture}.zip'
    with tempfile.TemporaryDirectory(prefix='hb-release-') as temporary:
        staging = Path(temporary)
        shutil.copytree(app, staging / app.name, symlinks=True, copy_function=shutil.copy)
        (staging / 'START_HERE.txt').write_text(
            'Human Browser\n\n'
            '1. Extract the whole archive.\n'
            '2. Open Human Browser.app. Put it in a permanent location, preferably Applications, '
            'before connecting your AI app.\n'
            '3. Follow setup in your browser: run checks, set your pace and sign in to sites.\n'
            '4. Click Copy settings and add the connection to your AI app.\n\n'
            'Python and uv are bundled. No terminal setup is needed.\n'
            'You need Google Chrome and an AI app with local MCP support over stdio.\n'
            'If you move the app, copy fresh connection settings.\n'
            'If macOS opens the app from a temporary protected location, move it to Applications '
            'and launch it from there before connecting your AI app.\n\n'
            'This local build is not notarized. A public binary release without Gatekeeper warnings '
            'requires Developer ID signing and Apple notarization. Keep OS protections enabled.\n', encoding='utf-8')
        # ditto retains executable permissions and framework symlinks. Extended
        # attributes/resource forks are not part of this app's signed contents.
        subprocess.run(['ditto', '-c', '-k', '--norsrc', '--noextattr', str(staging), str(target)], check=True)
    digest = hashlib.sha256()
    with target.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    target.with_suffix('.zip.sha256').write_text(f'{digest.hexdigest()}  {target.name}\n', encoding='ascii')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=ROOT / 'dist/Human Browser.app')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('Package the macOS app on macOS.')
    print(package_app(args.app, args.output_dir))


if __name__ == '__main__':
    main()
