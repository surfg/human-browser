"""Build a source archive from an explicit list, never from local user data."""
from pathlib import Path
import hashlib
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def source_files():
    names = ['README.md', 'GITHUB_DESCRIPTION.md', 'SECURITY.md', 'LICENSE', 'pyproject.toml', 'uv.lock', 'requirements.lock',
             'config.example.yaml', '.gitignore', '.gitattributes', 'MANIFEST.in',
             'Start-Mac.command', 'Start-Windows.bat', '.github/workflows/checks.yml',
             'tools/package_source.py', 'tools/setup.py', 'tools/bootstrap.sh',
             'tools/bootstrap.ps1', 'tools/uv-checksums.txt',
             'tools/build_macos.py', 'tools/package_macos.py', 'tools/desktop_worker.py',
             'desktop/macos/HumanBrowser.swift', 'desktop/macos/MakeIcon.swift',
             'design/shinobi-final.mockup.html', 'brand/shinobi.svg', 'brand/shinobi-1024.png',
             'brand/shinobi.icns', 'brand/shinobi.ico']
    for name in names:
        path = ROOT / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f'Missing or unsafe release file: {name}')
        yield path
    for folder, patterns in [('human_browser', ['*.py']),
                             ('human_browser/assets', ['*.html', '*.css', '*.js', '*.svg']),
                             ('tests', ['*.py', '*.html'])]:
        for pattern in patterns:
            for path in sorted((ROOT / folder).glob(pattern)):
                if path.is_symlink():
                    raise ValueError('Symlinks are not accepted in the source archive')
                yield path


def package_source(output=None):
    target = output or ROOT / 'dist' / 'human-browser-community-source.zip'
    files = list(source_files())
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, 'human-browser-community/' + path.relative_to(ROOT).as_posix())
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix('.zip.sha256').write_text(f'{digest}  {target.name}\n', encoding='ascii')
    return target


if __name__ == '__main__':
    print(package_source())
