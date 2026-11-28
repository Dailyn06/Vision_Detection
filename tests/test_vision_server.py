import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, MagicMock
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

import cv2
import numpy as np
import main
from vision_server import InspectionService, VisionHTTPServer, evidence_path, make_handler


def arguments():
    return SimpleNamespace(plc_config=None, confirm_frames=3, camera_index=0,
                           sdk_dir=None, exposure_us=10000, flip_vertical=False,
                           frame_rate=10, light_frequency=50, show=False)


class VisionBridgeTests(unittest.TestCase):
    def test_reference_setup_saves_raw_frame_without_inspection_or_plc(self):
        args = arguments()
        args.plc_config = 'unused.json'
        args.flip_vertical = True
        service = InspectionService(args)
        image = np.random.default_rng(8).integers(0, 256, (96, 1400, 3), dtype=np.uint8)
        camera = MagicMock()
        camera.__enter__.return_value = camera

        def read():
            service.stop_event.wait(0.02)
            return image

        camera.read.side_effect = read
        server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(service))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'

        def post(path):
            request = Request(base + path, data=b'', headers={'X-Vision-Control': '1'})
            with urlopen(request, timeout=5) as response:
                return json.load(response)

        def expect_error(path, status):
            with self.assertRaises(HTTPError) as error:
                post(path)
            with error.exception as response:
                self.assertEqual(response.code, status)

        try:
            with TemporaryDirectory() as directory:
                reference = Path(directory) / 'RefPic' / 'Ref1.png'
                with patch.object(main, 'REFERENCE_IMAGE', reference), \
                     patch('vision.camera.controller.MindVisionCamera', return_value=camera) as open_camera, \
                     patch.object(main, 'run_camera') as inspect_camera:
                    self.assertFalse(service.status()['reference_available'])
                    expect_error('/api/start', 409)
                    expect_error('/api/reference/save', 409)
                    post('/api/reference/preview')
                    deadline = time.monotonic() + 3
                    while service.status()['state'] != 'reference-preview' and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertEqual(service.status()['state'], 'reference-preview')
                    expect_error('/api/start', 409)
                    expect_error('/api/reference/preview', 409)
                    with urlopen(base + '/api/preview?kind=raw', timeout=5) as response:
                        preview = cv2.imdecode(np.frombuffer(response.read(), np.uint8), cv2.IMREAD_COLOR)
                    self.assertEqual(preview.shape[1], 1280)
                    self.assertFalse(reference.exists())

                    with patch.object(Path, 'replace', side_effect=OSError('File locked')):
                        expect_error('/api/reference/save', 500)
                    self.assertEqual(list(reference.parent.iterdir()), [])
                    reference.parent.rmdir()
                    self.assertEqual(service.status()['state'], 'reference-preview')

                    self.assertTrue(post('/api/reference/save')['status']['reference_available'])
                    service.thread.join(2)
                    self.assertFalse(service.thread.is_alive())
                    self.assertEqual(service.status()['state'], 'stopped')
                    self.assertEqual(service.status()['frames'], 0)
                    self.assertFalse(service.status()['reset_eligible'])
                    np.testing.assert_array_equal(cv2.imread(str(reference)), image)
                    open_camera.assert_called_once_with(0, None, 10000, True, frame_rate=10, light_frequency=50)
                    camera.__exit__.assert_called_once()
                    inspect_camera.assert_not_called()
                    post('/api/start')
                    service.thread.join(2)
                    inspect_camera.assert_called_once_with(args, service)
        finally:
            service.stop()
            if service.thread:
                service.thread.join(2)
            server.shutdown()
            server.server_close()
            thread.join(2)

    def test_reference_replacement_preserves_existing_image_if_save_fails(self):
        service = InspectionService(arguments())
        service.state = 'reference-preview'
        service.last_tick = time.monotonic()
        service.reference_frame = np.full((64, 64, 3), 100, dtype=np.uint8)
        original = np.zeros_like(service.reference_frame)
        with TemporaryDirectory() as directory:
            reference = Path(directory) / 'Ref1.png'
            self.assertTrue(cv2.imwrite(str(reference), original))
            with patch.object(main, 'REFERENCE_IMAGE', reference), \
                 patch.object(Path, 'replace', side_effect=OSError('File locked')):
                with self.assertRaisesRegex(OSError, 'File locked'):
                    service.save_reference()
            np.testing.assert_array_equal(cv2.imread(str(reference)), original)

    def test_duplicate_server_cannot_share_port(self):
        service = InspectionService(arguments())
        server = VisionHTTPServer(('127.0.0.1', 0), make_handler(service))
        try:
            with self.assertRaises(OSError):
                duplicate = VisionHTTPServer(server.server_address, make_handler(service))
                duplicate.server_close()
        finally:
            server.server_close()

    def test_stale_preview_and_reset_are_refused(self):
        service = InspectionService(arguments())
        image = np.zeros((100, 100, 3), np.uint8)
        service.publish(image, image, 0, True, 3, None)
        self.assertTrue(service.status()['reset_eligible'])
        self.assertTrue(service.image('raw').startswith(b'\xff\xd8'))
        service.last_tick = time.monotonic() - 6
        self.assertTrue(service.status()['stale'])
        with self.assertRaises(RuntimeError):
            service.image('raw')
        with self.assertRaises(RuntimeError):
            service.reset()

    def test_single_worker_and_fault_status(self):
        service = InspectionService(arguments())
        entered = threading.Event()
        release = threading.Event()

        def loop(*_):
            entered.set()
            release.wait(2)
            raise OSError('Camera unavailable')

        with TemporaryDirectory() as directory, \
             patch.object(main, 'REFERENCE_IMAGE', Path(directory) / 'Ref1.png') as reference, \
             patch('vision_server.detector.run_camera', side_effect=loop):
            reference.touch()
            service.start()
            self.assertTrue(entered.wait(1))
            with self.assertRaises(RuntimeError):
                service.start()
            release.set()
            service.thread.join(2)
        self.assertEqual(service.status()['state'], 'fault')
        self.assertEqual(service.status()['error'], 'Camera unavailable')
        self.assertFalse(service.status()['reset_eligible'])

    def test_loop_reset_and_latch_survive_stop(self):
        service = InspectionService(arguments())
        image = np.zeros((100, 100, 3), np.uint8)
        camera = MagicMock()
        camera.__enter__.return_value = camera
        camera.read.return_value = image
        # First three frames confirm; the next three permit a reset.
        counts = iter([1, 1, 1, 0, 0, 0, 0, 1, 1, 1])
        original_publish = service.publish
        request = {'done': threading.Event(), 'error': None}

        def publish(*args):
            result = original_publish(*args)
            if service.frames == 3:
                self.assertTrue(service.alarm_latched)
                # Queue a reset; next frame is not sufficiently clear and must refuse it.
                service.resets.put(request)
            if service.frames == 4:
                self.assertIs(result, request)
            if service.frames == 6:
                self.assertTrue(request['done'].is_set())
                self.assertIsNotNone(request['error'])
                service.resets.put({'done': threading.Event(), 'error': None})
            if service.frames == 8:
                self.assertFalse(service.alarm_latched)
            if service.frames == 10:
                service.stop_event.set()
            return result

        with TemporaryDirectory() as directory, \
             patch('vision.camera.controller.MindVisionCamera', return_value=camera), \
             patch.object(main, 'TEST_DIR', Path(directory) / 'raw'), \
             patch.object(main, 'RESULT_DIR', Path(directory) / 'results'), \
             patch.object(main.cv2, 'imread', return_value=image), \
             patch.object(main.cv2, 'imwrite', return_value=True), \
             patch.object(main.detection, 'detection', side_effect=lambda *_: (image, image[:, :, 0], next(counts))), \
             patch.object(service, 'publish', side_effect=publish), patch('builtins.print'):
            main.run_camera(service.args, service)
        # Reset on frame 7 clears the latch; three later object frames latch a second alarm.
        self.assertTrue(service.alarm_latched)

    def test_reset_success_and_plc_refusal(self):
        service = InspectionService(arguments())
        image = np.zeros((100, 100, 3), np.uint8)
        service.publish(image, image, 0, True, 3, None)
        results = []
        thread = threading.Thread(target=lambda: results.append(service.reset()))
        thread.start()
        request = service.resets.get(timeout=1)
        service.complete_reset(request, None)
        thread.join(1)
        self.assertFalse(service.alarm_latched)
        self.assertEqual(results, ['Software alarm reset'])
        service.args.plc_config = 'configured.json'
        self.assertFalse(service.status()['reset_eligible'])

    def test_http_commands_require_header_and_local_origin(self):
        service = InspectionService(arguments())
        server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(service))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with urlopen(base + '/api/status') as response:
                self.assertEqual(json.load(response)['state'], 'stopped')
            for headers in ({}, {'X-Vision-Control': '1', 'Origin': 'https://example.org'}):
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(base + '/api/start', data=b'', headers=headers))
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
            with urlopen(Request(base + '/api/stop', data=b'', headers={'X-Vision-Control': '1'})) as response:
                self.assertEqual(response.status, 200)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)

    def test_evidence_rejects_traversal(self):
        for event, kind in (('../plc_config', 'raw'), ('alarm_20260101_010101_000000', '../raw')):
            with self.assertRaises(ValueError):
                evidence_path(event, kind)


if __name__ == '__main__':
    unittest.main()
