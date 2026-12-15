"""Prepare a local Python environment and launch the existing desktop app."""

import argparse
from pathlib import Path
import subprocess
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 11)


def venv_python(directory, platform):
    return directory / ('Scripts/python.exe' if platform == 'win32' else 'bin/python')


def check_python(interpreter, root):
    try:
        subprocess.run(
            [str(interpreter), '-c',
             'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'],
            cwd=root, check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError('Python 3.11 or newer is required. Check the interpreter and .venv.') from exc
    try:
        subprocess.run([str(interpreter), '-c', 'import tkinter'], cwd=root, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(
            'Tk support is missing. On Homebrew install python-tk for this Python version; '
            'on Windows use Python with Tcl/Tk. See README.md.'
        ) from exc


def prepare_environment(root, interpreter, platform):
    directory = root / '.venv'
    python = venv_python(directory, platform)
    if directory.exists() or directory.is_symlink():
        if not python.is_file():
            raise RuntimeError('Existing .venv is incomplete. Rename it before retrying; it was not modified.')
    else:
        check_python(interpreter, root)
        print('Creating local Python environment (.venv)...', flush=True)
        subprocess.run([str(interpreter), '-m', 'venv', str(directory)], cwd=root, check=True)
    check_python(python, root)
    return python


def offer_windows_multiplayer(root, python):
    """Ask once per launch if optional multiplayer packages are missing."""
    result = subprocess.run(
        [str(python), '-c',
         'import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(p) is not None '
         'for p in ("keyring", "certifi")) else 1)'],
        cwd=root,
    )
    if result.returncode == 0 or not sys.stdin.isatty():
        return
    try:
        answer = input('Install optional multiplayer support (keyring and certifi)? [y/N]: ')
    except EOFError:
        return
    if answer.strip().lower() not in ('y', 'yes', 's', 'si', 'sí'):
        return
    try:
        subprocess.run([str(python), '-m', 'pip', 'install', 'keyring', 'certifi'], cwd=root, check=True)
    except (OSError, subprocess.CalledProcessError):
        print('Multiplayer setup failed. Local play is still available. See README.md.', flush=True)


def run(root, interpreter, platform, *, check_only=False, install_keyring=False):
    if install_keyring and platform not in ('darwin', 'win32'):
        raise RuntimeError('Native credential storage is only supported on macOS and Windows.')
    python = prepare_environment(root, interpreter, platform)
    if install_keyring:
        packages = ['keyring', 'certifi'] if platform == 'win32' else ['keyring']
        subprocess.run([str(python), '-m', 'pip', 'install', *packages], cwd=root, check=True)
    elif platform == 'win32' and not check_only:
        offer_windows_multiplayer(root, python)
    if check_only:
        print(f'Python and Tk ready: {python}', flush=True)
        return 0
    return subprocess.run([str(python), '-m', 'apps.tracker.launcher'], cwd=root).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Prepare/check the environment without opening a window')
    parser.add_argument('--install-keyring', action='store_true', help='Install native credential support (and public HTTPS roots on Windows) in .venv')
    args = parser.parse_args()
    if sys.version_info < MIN_PYTHON:
        parser.exit(1, 'Python 3.11 or newer is required.\n')
    try:
        return run(PROJECT_ROOT, sys.executable, sys.platform,
                   check_only=args.check, install_keyring=args.install_keyring)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Setup failed: {exc}\nSee README.md. Existing game saves and databases were not changed.\n')


if __name__ == '__main__':
    sys.exit(main())
