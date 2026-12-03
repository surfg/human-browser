"""Build a self-contained macOS app and release ZIP, with an optional DMG."""
from pathlib import Path
import argparse
import plistlib
import shutil
import subprocess
import sys
import platform
import json
import re
from package_macos import package_app

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([str(a) for a in args], cwd=ROOT, check=True)


def swift_flags(work):
    compiler = Path(subprocess.check_output(['xcrun', '--find', 'swiftc'], text=True).strip())
    includes = compiler.parent.parent / 'include' / 'swift'
    old, new = includes / 'module.modulemap', includes / 'bridging.modulemap'
    if not (old.exists() and new.exists() and all('module SwiftBridging' in p.read_text() for p in (old, new))):
        return []
    # Some CLT upgrades leave two declarations of the same SDK module.
    # Hide the duplicate only for this compiler invocation; never change the SDK.
    empty = work / 'empty.modulemap'
    empty.write_text('')
    overlay = work / 'swift-overlay.json'
    overlay.write_text(json.dumps({'version': 0, 'roots': [
        {'type': 'file', 'name': str(new), 'external-contents': str(empty)}]}))
    return ['-vfsoverlay', overlay, '-Xcc', '-ivfsoverlay', '-Xcc', overlay]


def check_runtime(folder, minimum):
    required = (0,)
    for path in folder.rglob('*'):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open('rb') as stream:
            magic = stream.read(4)
        if magic not in (b'\xcf\xfa\xed\xfe', b'\xfe\xed\xfa\xcf', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca'):
            continue
        load_commands = subprocess.check_output(['otool', '-l', str(path)], text=True)
        for value in re.findall(r'\bminos\s+([0-9.]+)', load_commands):
            required = max(required, tuple(map(int, value.split('.'))))
        links = subprocess.check_output(['otool', '-L', str(path)], text=True)
        for line in links.splitlines()[1:]:
            dependency = line.strip().split(' (', 1)[0]
            if dependency.startswith('/') and not dependency.startswith(('/System/Library/', '/usr/lib/')):
                raise SystemExit(f'Runtime contains an external dependency: {path.name}: {dependency}')
    if required > tuple(map(int, minimum.split('.'))):
        actual = '.'.join(map(str, required))
        raise SystemExit(f'Python runtime requires macOS {actual}, above the requested {minimum}. '
                         'Build with a portable uv-managed Python, or explicitly raise --minimum-macos.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sign-identity', default='-', help='Developer ID identity; default is local ad-hoc signing')
    parser.add_argument('--minimum-macos', default='13.0', help='Minimum supported macOS; runtime compatibility is checked')
    parser.add_argument('--dmg', action='store_true', help='Also create an optional DMG installer')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('The macOS application must be built on macOS.')
    architecture = platform.machine()
    if architecture not in ('arm64', 'x86_64'):
        parser.error('Use a native arm64 or x86_64 Python.')
    work = ROOT / 'build' / 'desktop'
    work.mkdir(parents=True, exist_ok=True)
    run(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
        '--name', 'HumanBrowserMCP', '--distpath', work / 'worker-dist',
        '--workpath', work / 'pyinstaller', '--specpath', work,
        '--paths', ROOT, '--collect-data', 'human_browser', '--collect-data', 'mcp_types',
        '--collect-submodules', 'mcp.server', '--collect-submodules', 'mcp.client', '--collect-submodules', 'mcp_types', '--copy-metadata', 'mcp', '--copy-metadata', 'mcp-types',
        ROOT / 'tools' / 'desktop_worker.py')
    check_runtime(work / 'worker-dist' / 'HumanBrowserMCP', args.minimum_macos)
    app = ROOT / 'dist' / 'Human Browser.app'
    if app.exists():
        shutil.rmtree(app)
    contents = app / 'Contents'
    (contents / 'MacOS').mkdir(parents=True)
    resources = contents / 'Resources'
    resources.mkdir()
    shutil.copytree(work / 'worker-dist' / 'HumanBrowserMCP', resources / 'worker',
                    symlinks=True, copy_function=shutil.copy)
    run('xcrun', 'swiftc', '-parse-as-library', '-O',
        '-target', f'{architecture}-apple-macosx{args.minimum_macos}',
        '-module-cache-path', work / 'swift-cache', *swift_flags(work), ROOT / 'desktop/macos/HumanBrowser.swift',
        '-o', contents / 'MacOS' / 'HumanBrowser')
    with (contents / 'Info.plist').open('wb') as stream:
        plistlib.dump({'CFBundleName': 'Human Browser', 'CFBundleDisplayName': 'Human Browser',
                       'CFBundleIdentifier': 'local.humanbrowser.community', 'CFBundleVersion': '1',
                       'CFBundleShortVersionString': '0.1.0', 'CFBundlePackageType': 'APPL',
                       'CFBundleExecutable': 'HumanBrowser', 'CFBundleIconFile': 'HumanBrowser',
                       'LSMinimumSystemVersion': args.minimum_macos, 'NSHighResolutionCapable': True,
                       'NSPrincipalClass': 'NSApplication'}, stream)
    run('xcrun', 'swiftc', ROOT / 'desktop/macos/MakeIcon.swift', '-o', work / 'make-icon',
        '-module-cache-path', work / 'swift-cache', *swift_flags(work))
    iconset = work / 'HumanBrowser.iconset'
    iconset.mkdir(exist_ok=True)
    run(work / 'make-icon', work / 'icon.png')
    for points in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixels = points * scale
            name = f'icon_{points}x{points}' + ('@2x' if scale == 2 else '') + '.png'
            run('sips', '-z', pixels, pixels, work / 'icon.png', '--out', iconset / name)
    run('iconutil', '-c', 'icns', iconset, '-o', resources / 'HumanBrowser.icns')
    signing = ['codesign', '--force', '--deep', '--sign', args.sign_identity]
    if args.sign_identity != '-':
        signing += ['--options', 'runtime', '--timestamp']
    run(*signing, app)
    run('codesign', '--verify', '--deep', '--strict', app)
    print(package_app(app, ROOT / 'dist'))
    if not args.dmg:
        return
    staging = work / 'dmg'
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir()
    shutil.copytree(app, staging / app.name, symlinks=True, copy_function=shutil.copy)
    (staging / 'Applications').symlink_to('/Applications')
    (staging / 'START_HERE.txt').write_text(
        'Move Human Browser to Applications, then open it from there.\n'
        'Python and uv are bundled; no terminal setup is needed.\n'
        'Google Chrome must be installed.\n', encoding='utf-8')
    target = ROOT / 'dist' / f'Human-Browser-macOS-{architecture}.dmg'
    run('hdiutil', 'create', '-volname', 'Human Browser', '-srcfolder', staging,
        '-ov', '-format', 'UDZO', target)
    print(target)


if __name__ == '__main__':
    main()
