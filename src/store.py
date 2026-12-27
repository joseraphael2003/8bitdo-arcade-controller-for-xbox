"""Backups and saved profiles, as raw 128-byte records."""
import os
import re
import tempfile
import time
import unicodedata
from pathlib import Path

from assets import data_dir
from record import SIZE, decode

BACKUPS = data_dir() / 'backups'
_EMPTY_PROFILE = 'This profile is empty. Use Factory Setting to clear the controller.'
_BACKUP_NAME = re.compile(r'record-(\d+)\.bin')


def backup(data):
    """Store exactly `data` as a new backup in `BACKUPS` and return its path; prints nothing."""
    BACKUPS.mkdir(parents=True, exist_ok=True)
    path = BACKUPS / f'record-{time.time_ns()}.bin'
    with path.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return path


def backups():
    """Return `[(path, data), ...]` for configured backups, newest first.

    Identical records (ignoring the checksum and on/off byte) are kept once, newest.
    The backup time in nanoseconds is in the file name `record-<ns>.bin`.
    """
    try:
        paths = list(BACKUPS.iterdir())
    except OSError:
        return []
    found = []
    for path in paths:
        match = _BACKUP_NAME.fullmatch(path.name)
        if not match or not path.is_file():
            continue
        try:
            data = path.read_bytes()
            record = decode(data)
        except (OSError, ValueError):
            continue
        if record is None:
            continue
        found.append((int(match.group(1)), path, data))
    found.sort(key=lambda item: item[0], reverse=True)
    seen, result = set(), []
    for _, path, data in found:
        key = data[3:]
        if key in seen:
            continue
        seen.add(key)
        result.append((path, data))
    return result


def _profile_path(name):
    name = name.strip()
    if not 1 <= len(name) <= 80:
        raise ValueError('profile name must be 1 to 80 characters')
    if name.startswith('.') or '/' in name or any(unicodedata.category(c) == 'Cc' for c in name):
        raise ValueError('profile name cannot start with a dot, contain / or control characters')
    return name, data_dir() / 'profiles' / f'{name}.bin'


def profiles():
    """Return `[(name, path, data), ...]` for saved profiles, sorted by name.

    Files that are unreadable, empty or not recognised are skipped.
    """
    try:
        paths = list((data_dir() / 'profiles').glob('*.bin'))
    except OSError:
        return []
    found = []
    for path in paths:
        try:
            name, _ = _profile_path(path.stem)
        except ValueError:
            continue
        if name != path.stem:
            continue
        try:
            data = read_profile(path)
        except (OSError, ValueError):
            continue
        found.append((name, path, data))
    found.sort(key=lambda item: (item[0].casefold(), item[0]))
    return found


def save_profile(name, record, replace=False):
    """Save 128-byte `record` as `NAME.bin` with on/off byte 0; return its path.

    `name` is trimmed and must be 1-80 characters, without `/`, control characters
    or a leading dot. Raises FileExistsError if the name exists and `replace` is false.
    """
    name, path = _profile_path(name)
    if path.exists() and not replace:
        raise FileExistsError(f'profile {name!r} already exists')
    if len(record) != SIZE:
        raise ValueError(f'expected {SIZE} bytes, got {len(record)}')
    if decode(record) is None:
        raise ValueError(_EMPTY_PROFILE)
    record = record[:2] + b'\0' + record[3:]
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.tmp-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(record)
            f.flush()
            os.fsync(f.fileno())
        if replace:
            os.replace(temp, path)
        else:
            os.link(temp, path)  # fails if another program has just saved this name
    finally:
        Path(temp).unlink(missing_ok=True)
    return path


def delete_profile(name):
    """Delete the saved profile called `name`."""
    _, path = _profile_path(name)
    path.unlink()


def read_profile(path):
    """Read and validate a profile file, returning its 128 bytes.

    An empty record raises ValueError with a sentence for the user; an unrecognised
    record raises Unrecognised.
    """
    data = Path(path).read_bytes()
    if decode(data) is None:
        raise ValueError(_EMPTY_PROFILE)
    return data
