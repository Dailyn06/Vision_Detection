import unittest

import cv2
import numpy as np

from vision.detection import detection, disk_mask


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.reference = np.full((768, 768, 3), 110, dtype=np.uint8)
        cv2.circle(self.reference, (384, 384), 265, (145, 145, 145), 25)
        self.mask, _ = disk_mask(self.reference)

    def test_low_contrast_rim_is_detected_under_exposure_change(self):
        frame = cv2.add(self.reference, (12, 12, 12, 0))
        cv2.ellipse(frame, (448, 385), (34, 29), 0, 0, 360, (105, 105, 105), 5)
        cv2.ellipse(frame, (448, 385), (27, 22), 0, 30, 190, (136, 136, 136), 4)

        _, detected, count = detection(frame, self.reference, self.mask)

        self.assertEqual(count, 1)
        self.assertEqual(detected[385, 448], 255)

    def test_reference_edges_and_smooth_lighting_change_stay_clear(self):
        shift = np.float32([[1, 0, 4], [0, 1, -3]])
        frame = cv2.warpAffine(self.reference, shift, (768, 768),
                               borderMode=cv2.BORDER_REPLICATE)
        lighting = np.linspace(-8, 12, frame.shape[1], dtype=np.int16)[None, :, None]
        frame = (frame.astype(np.int16) + lighting).astype(np.uint8)

        _, detected, count = detection(frame, self.reference, self.mask)

        self.assertEqual(count, 0)
        self.assertFalse(detected.any())

    def test_opaque_object_is_counted_once(self):
        frame = self.reference.copy()
        cv2.circle(frame, (448, 385), 33, (210, 210, 210), -1)

        _, detected, count = detection(frame, self.reference, self.mask)

        self.assertEqual(count, 1)
        self.assertEqual(detected[385, 448], 255)

    def test_rim_outside_inspection_mask_stays_clear(self):
        frame = self.reference.copy()
        cv2.circle(frame, (55, 55), 32, (90, 90, 90), 5)

        _, detected, count = detection(frame, self.reference, self.mask)

        self.assertEqual(count, 0)
        self.assertFalse(detected.any())
