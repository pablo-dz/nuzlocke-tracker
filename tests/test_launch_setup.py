import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import launch_tracker as setup


class LaunchSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='nuzlocke setup ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.python = setup.venv_python(self.root / '.venv', 'darwin')

    def existing_environment(self):
        self.python.parent.mkdir(parents=True)
        self.python.touch()

    def test_platform_paths(self):
        directory = self.root / '.venv'
        self.assertEqual(setup.venv_python(directory, 'win32'), directory / 'Scripts/python.exe')
        self.assertEqual(setup.venv_python(directory, 'darwin'), directory / 'bin/python')

    @patch.object(setup.subprocess, 'run')
    def test_first_run_creates_environment_and_launches(self, command):
        command.return_value.returncode = 0
        self.assertEqual(setup.run(self.root, '/base/python', 'darwin'), 0)
        args = [call.args[0] for call in command.call_args_list]
        self.assertEqual(args[2], ['/base/python', '-m', 'venv', str(self.root / '.venv')])
        self.assertEqual(args[-1], [str(self.python), '-m', 'apps.tracker.launcher'])
        self.assertTrue(all(call.kwargs['cwd'] == self.root for call in command.call_args_list))
        self.assertFalse(any('pip' in arg for arg in args))

    @patch.object(setup.subprocess, 'run')
    def test_existing_environment_reused(self, command):
        self.existing_environment()
        command.return_value.returncode = 7
        self.assertEqual(setup.run(self.root, '/base/python', 'darwin'), 7)
        self.assertEqual(len(command.call_args_list), 3)
        self.assertTrue(all(call.args[0][0] == str(self.python) for call in command.call_args_list))

    @patch.object(setup.subprocess, 'run')
    def test_incomplete_environment_preserved(self, command):
        directory = self.root / '.venv'
        directory.mkdir()
        marker = directory / 'keep'
        marker.write_text('preserve')
        with self.assertRaisesRegex(RuntimeError, 'incomplete'):
            setup.run(self.root, '/base/python', 'darwin')
        command.assert_not_called()
        self.assertEqual(marker.read_text(), 'preserve')

    @patch.object(setup.subprocess, 'run')
    def test_missing_tk_prevents_setup(self, command):
        command.side_effect = [None, subprocess.CalledProcessError(1, 'python')]
        with self.assertRaisesRegex(RuntimeError, 'Tk support'):
            setup.run(self.root, '/base/python', 'darwin')
        self.assertEqual(command.call_count, 2)
        self.assertFalse((self.root / '.venv').exists())

    @patch.object(setup.subprocess, 'run')
    def test_optional_install_and_check_only(self, command):
        self.existing_environment()
        self.assertEqual(setup.run(self.root, '/base/python', 'darwin', check_only=True, install_keyring=True), 0)
        self.assertEqual(command.call_args_list[-1].args[0], [str(self.python), '-m', 'pip', 'install', 'keyring'])
        self.assertEqual(command.call_count, 3)

    @patch.object(setup.subprocess, 'run')
    def test_unsupported_native_store_does_not_install(self, command):
        with self.assertRaisesRegex(RuntimeError, 'only supported'):
            setup.run(self.root, '/base/python', 'linux', install_keyring=True)
        command.assert_not_called()

    @patch.object(setup.subprocess, 'run')
    def test_windows_explicit_install_includes_public_ca_bundle(self, command):
        python = setup.venv_python(self.root / '.venv', 'win32')
        python.parent.mkdir(parents=True)
        python.touch()
        self.assertEqual(setup.run(self.root, '/base/python', 'win32', check_only=True, install_keyring=True), 0)
        self.assertEqual(command.call_args_list[-1].args[0], [str(python), '-m', 'pip', 'install', 'keyring', 'certifi'])

    @patch.object(setup.subprocess, 'run')
    @patch('sys.stdin.isatty', return_value=True)
    @patch('builtins.input', return_value='s')
    def test_windows_missing_packages_offer_installation(self, prompt, tty, command):
        command.return_value.returncode = 1
        setup.offer_windows_multiplayer(self.root, self.python)
        prompt.assert_called_once()
        self.assertEqual(command.call_args_list[-1].args[0], [str(self.python), '-m', 'pip', 'install', 'keyring', 'certifi'])

    @patch.object(setup.subprocess, 'run')
    @patch('sys.stdin.isatty', return_value=True)
    @patch('builtins.input', return_value='n')
    def test_windows_declines_or_already_has_packages(self, prompt, tty, command):
        command.return_value.returncode = 1
        setup.offer_windows_multiplayer(self.root, self.python)
        self.assertEqual(command.call_count, 1)
        prompt.reset_mock()
        command.return_value.returncode = 0
        setup.offer_windows_multiplayer(self.root, self.python)
        self.assertEqual(command.call_count, 2)
        prompt.assert_not_called()
