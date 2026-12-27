"""Artwork and font imported from the user's Ultimate Software X package.

Reads only the files listed in _PATTERNS and stores
them under ${XDG_DATA_HOME:-~/.local/share}/arcadectl/assets/. Must not import Qt.
"""
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import shutil
import tempfile
import zipfile
import zlib

_PREFIX = 'Assets/'
_TAB_NAMES = ('mapping', 'light', 'Socd', 'platform')
_SOCD_FILES = (
    'Up_Down.png', 'Left_Right.png',
    'Null_Normal.png', 'Null_Selection.png',
    'Up_Normal.png', 'Up_Selection.png',
    'Down_Normal.png', 'Down_Selection.png',
    'Left_Normal.png', 'Left_Selection.png',
    'Right_Normal.png', 'Right_Selection.png',
)
_CORE_TARGETS = (
    'A', 'B', 'X', 'Y', 'LB', 'LT', 'LSB', 'RB', 'RT', 'RSB',
    'Up', 'Down', 'Left', 'Right', 'View', 'Menu', 'Null',
)

# Relative paths under Assets/ that must exist in a valid package.
REQUIRED = (
    'GT.ttf',
    'Home/Home_USB.png',
    'XboxWired/mapping/Mapping_bg_81jb.png',
    'XboxWired/statusBar/Hitbox_Tisp.png',
    *(f'XboxWired/tabBar/{tab}_{state}.png'
      for tab in _TAB_NAMES for state in ('Normal', 'Selection')),
    *(f'XboxWired/socd/{name}' for name in _SOCD_FILES),
    *(f'XboxWired/mapping/mapping_{name}.png' for name in _CORE_TARGETS),
    *(f'XboxWired/mapping/settingMapping/settingMapping_{name}.png'
      for name in _CORE_TARGETS),
)

# (directory under Assets/, single-level filename glob)
_PATTERNS = (
    ('', 'GT.ttf'),
    ('Home', 'Home_USB*.png'),
    ('XboxWired/mapping', 'Mapping_bg_81jb.png'),
    ('XboxWired/mapping', 'mapping_*.png'),
    ('XboxWired/mapping/settingMapping', 'settingMapping_*.png'),
    ('XboxWired/tabBar', '*_Normal.png'),
    ('XboxWired/tabBar', '*_Selection.png'),
    ('XboxWired/socd', '*.png'),
    ('XboxWired/statusBar', 'Hitbox_Tisp.png'),
)

_ALLOWED_TAB_FILES = frozenset(
    f'{tab}_{state}.png' for tab in _TAB_NAMES for state in ('Normal', 'Selection')
)


def data_dir():
    base = os.environ.get('XDG_DATA_HOME')
    root = Path(base) if base else Path.home() / '.local' / 'share'
    return root / 'arcadectl'


def assets_dir():
    return data_dir() / 'assets'


def path(name):
    return assets_dir() / name


def ready():
    root = assets_dir()
    return all((root / rel).is_file() for rel in REQUIRED)


def _wanted(zip_name):
    if not zip_name.startswith(_PREFIX) or '\\' in zip_name:
        return None
    rel = zip_name[len(_PREFIX):]
    if not rel or rel.endswith('/'):
        return None
    parts = rel.split('/')
    if any(part in ('', '.', '..') for part in parts):
        return None
    parent = '/'.join(parts[:-1])
    filename = parts[-1]
    if parent == 'XboxWired/tabBar':
        return rel if filename in _ALLOWED_TAB_FILES else None
    for pat_dir, pat_glob in _PATTERNS:
        if parent == pat_dir and fnmatchcase(filename, pat_glob):
            return rel
    return None


def _read_entries(archive):
    selected = {}
    for info in archive.infolist():
        rel = _wanted(info.filename)
        if rel is not None:
            selected[rel] = info
    missing = [rel for rel in REQUIRED if rel not in selected]
    if missing:
        sample = ', '.join(missing[:3])
        more = f' (and {len(missing) - 3} more)' if len(missing) > 3 else ''
        raise ValueError(f'Package is missing required artwork: {sample}{more}')
    return selected


def _open_appx(pkg_path):
    try:
        outer = zipfile.ZipFile(pkg_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError(f'Could not open package {pkg_path}: {exc}') from exc
    with outer:
        x64 = [n for n in outer.namelist() if n.lower().endswith('_x64.appx')]
        if x64:
            if len(x64) != 1:
                raise ValueError(f'Expected one x64 appx inside {pkg_path}, found {len(x64)}')
            try:
                inner_bytes = outer.read(x64[0])
                inner = zipfile.ZipFile(io.BytesIO(inner_bytes))
            except (OSError, KeyError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError) as exc:
                raise ValueError(f'Could not read inner appx {x64[0]}: {exc}') from exc
            with inner:
                return _extract_from(inner)
        return _extract_from(outer)


def _extract_from(archive):
    try:
        selected = _read_entries(archive)
        payloads = {rel: archive.read(info) for rel, info in selected.items()}
    except (OSError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError) as exc:
        raise ValueError(f'Package archive is damaged: {exc}') from exc
    return payloads


def import_package(pkg_path):
    """Import required artwork and font from an .appxbundle or .appx atomically."""
    pkg = Path(pkg_path)
    if not pkg.is_file():
        raise ValueError(f'Package file not found: {pkg}')
    payloads = _open_appx(pkg)

    root = data_dir()
    dest = root / 'assets'
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.assets-new-', dir=root))
    backup = None
    try:
        for rel, data in payloads.items():
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        if dest.exists():
            backup = root / f'.assets-old-{os.getpid()}-{id(staging)}'
            while backup.exists():
                backup = root / f'{backup.name}-x'
            os.rename(dest, backup)
        try:
            os.rename(staging, dest)
        except OSError:
            if backup is not None and backup.exists():
                os.rename(backup, dest)
            raise
    except OSError as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError(f'Could not install artwork: {exc}') from exc

    if backup is not None and backup.exists():
        shutil.rmtree(backup, ignore_errors=True)
    return dest
