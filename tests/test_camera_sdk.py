import ctypes
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from setup import prepare_camera
from vision.camera.controller import find_sdk_directory, MindVisionCamera


class SDKDiscoveryTests(unittest.TestCase):
    def test_project_sdk_takes_priority_over_vendor_installation(self):
        with TemporaryDirectory() as directory:
            project = Path(directory) / 'project'
            controller = project / 'vision' / 'camera' / 'controller.py'
            program_files = Path(directory) / 'Program Files'
            is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
            local_sdk = project / 'SDK'
            installed_sdk = program_files / 'MindVision' / 'SDK'
            if is_64bit:
                local_sdk /= 'X64'
                installed_sdk /= 'X64'
            dll_name = 'MVCAMSDK_X64.dll' if is_64bit else 'MVCAMSDK.dll'
            for sdk in (local_sdk, installed_sdk):
                sdk.mkdir(parents=True)
                (sdk / dll_name).touch()
            with patch('vision.camera.controller.__file__', str(controller)), \
                 patch.dict(os.environ, {'ProgramFiles(x86)': str(program_files), 'ProgramFiles': str(program_files)}):
                self.assertEqual(find_sdk_directory(), local_sdk)
                self.assertEqual(find_sdk_directory(installed_sdk), installed_sdk)

    def test_vendor_installation_matches_python_architecture(self):
        with TemporaryDirectory() as directory:
            sdk = Path(directory) / 'MindVision' / 'SDK'
            is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
            if is_64bit:
                sdk /= 'X64'
            sdk.mkdir(parents=True)
            (sdk / ('MVCAMSDK_X64.dll' if is_64bit else 'MVCAMSDK.dll')).touch()
            controller = Path(directory) / 'project' / 'vision' / 'camera' / 'controller.py'
            with patch('vision.camera.controller.__file__', str(controller)), \
                 patch.dict(os.environ, {'ProgramFiles(x86)': directory, 'ProgramFiles': directory}):
                self.assertEqual(find_sdk_directory(), sdk)
                self.assertEqual(find_sdk_directory(directory), Path(directory).resolve())

    def test_ctypes_missing_dll_error_has_actionable_message(self):
        with patch('vision.camera.controller.platform.system', return_value='Windows'), \
             patch('vision.camera.controller.find_sdk_directory', return_value=None), \
             patch('vision.camera.controller.importlib.import_module', side_effect=AttributeError('MVCAMSDK_X64')):
            with self.assertRaisesRegex(RuntimeError, 'specify --sdk-dir'):
                MindVisionCamera().__enter__()


class CameraSetupTests(unittest.TestCase):
    def test_explicit_installer_runs_when_sdk_is_available(self):
        installer = Path('MindVision Setup.exe').resolve()
        sdk = Path('SDK').resolve()
        with patch('setup.sys.platform', 'win32'), \
             patch('setup.subprocess.run') as run_installer, \
             patch('setup.os.add_dll_directory', create=True), \
             patch('vision.camera.controller.find_sdk_directory', return_value=sdk), \
             patch('vision.camera.mvsdk', create=True):
            prepare_camera(installer)

        run_installer.assert_called_once_with([str(installer)], cwd=installer.parent, check=True)


if __name__ == '__main__':
    unittest.main()
