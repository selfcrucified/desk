import os
import sys
import unittest
from unittest.mock import patch, MagicMock

from deskapp.runtime import external_process_environment
from deskapp.core import dispatch, Item


class RuntimeTests(unittest.TestCase):
    def test_source_environment_is_unchanged(self):
        with patch.object(sys, "frozen", False, create=True):
            with external_process_environment():
                pass

    @unittest.skipUnless(os.name == "nt", "Win32 DLL directory")
    def test_frozen_restores_directory_after_failure(self):
        api = MagicMock(return_value=1)
        dll = MagicMock(SetDllDirectoryW=api)
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", r"C:\fixture", create=True), patch("deskapp.runtime.ctypes.WinDLL", return_value=dll):
            with self.assertRaisesRegex(ValueError, "test failure"):
                with external_process_environment():
                    raise ValueError("test failure")
        self.assertEqual([x.args for x in api.call_args_list], [(None,), (r"C:\fixture",)])

    def test_dispatch_wraps_external_launch(self):
        with patch("deskapp.core.external_process_environment") as environment, patch("deskapp.core._dispatch") as launch:
            item = Item("test", "Fixture", "command", "example.exe")
            dispatch(item)
            environment.return_value.__enter__.assert_called_once()
            launch.assert_called_once_with(item)
            environment.return_value.__exit__.assert_called_once()
