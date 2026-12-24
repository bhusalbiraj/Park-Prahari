"""Tests for English, Nepali (Devanagari), mixed, and OCR-noisy number plates,
fuzzy DB matching, multi-frame voting, preprocessing variants, and contour localisation.

Run with either:
    python3 -m unittest tests/test_plates.py -v
    pytest tests/test_plates.py -v
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

from unittest.mock import patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.services.nepal import normalise_plate, normalize_nepali_plate
from backend.services.plate_match import match_plate_against_records
from detection.plate_locator import (
    locate_plate_locked,
    locate_plate_with_contours,
    relative_box_from_vehicle,
)
from detection.plate_ocr import _score_candidate
from detection.plate_ocr_engine import OCRCandidate
from detection.plate_preprocess import (
    estimate_skew_angle,
    is_two_line_crop,
    preprocess_plate_variants,
    split_two_line_plate,
)
from detection.plate_voter import PlateVoter

SAMPLE_DB = [
    {"id": 1, "plate": "Ba 1 Pa 2345", "plate_key": "BA1PA2345", "plate_ne": "बा १ प २३४५", "full_name": "Aarav (Demo)", "vehicle_type": "bike"},
    {"id": 2, "plate": "Ba 2 Pa 4480", "plate_key": "BA2PA4480", "plate_ne": "बा २ प ४४८०", "full_name": "Sita (Demo)", "vehicle_type": "scooter"},
    {"id": 3, "plate": "Ba 92 Pa 6712", "plate_key": "BA92PA6712", "plate_ne": "बा ९२ प ६७१२", "full_name": "Bikash (Demo)", "vehicle_type": "bike"},
    {"id": 4, "plate": "Ba 1 Cha 5521", "plate_key": "BA1CHA5521", "plate_ne": "बा १ च ५५२१", "full_name": "Nisha (Demo)", "vehicle_type": "car"},
    {"id": 5, "plate": "Bagmati 02-018 Pa 3341", "plate_key": "BAGMATI218PA3341", "plate_ne": "बागमती ०२-०१८ प ३३४१", "full_name": "Rohan (Demo)", "vehicle_type": "scooter"},
    {"id": 6, "plate": "Ba 15 Cha 7790", "plate_key": "BA15CHA7790", "plate_ne": "बा १५ च ७७९०", "full_name": "Anjali (Demo)", "vehicle_type": "car"},
    {"id": 7, "plate": "Ba 88 Pa 9044", "plate_key": "BA88PA9044", "plate_ne": "बा ८८ प ९०४४", "full_name": "Priya (Demo)", "vehicle_type": "scooter"},
]


class TestNormalisePlate(unittest.TestCase):
    """35+ English, Nepali, mixed, and OCR-noisy plate cases."""

    def test_latin_and_nepali_variants(self):
        cases = [
            # Standard Latin forms
            ("Ba 1 Pa 1234", "BA1PA1234"),
            ("BA 1 PA 1234", "BA1PA1234"),
            ("Ba-1-Pa-1234", "BA1PA1234"),
            ("BA-01-PA-1234", "BA1PA1234"),
            ("ba 01 pa 1234", "BA1PA1234"),
            ("BA1PA1234", "BA1PA1234"),
            ("BA.02.CHA.2045", "BA2CHA2045"),
            ("LU-03-KHA-0891", "LU3KHA891"),
            # Devanagari forms
            ("बा १ प १२३४", "BA1PA1234"),
            ("बा ०१ प १२३४", "BA1PA1234"),
            ("बा-९२-प-६७१२", "BA92PA6712"),
            ("बा १ च ५५२१", "BA1CHA5521"),
            ("ना २ ख ३४५६", "NA2KHA3456"),
            ("ज ३ प ७८९०", "JA3PA7890"),
            ("को १२ प ४५६७", "KO12PA4567"),
            ("लु ०३ ख ०८९१", "LU3KHA891"),
            # Province plate in Nepali & English
            ("बागमती ०२-०१८ प ३३४१", "BAGMATI218PA3341"),
            ("Bagmati 02-018 Pa 3341", "BAGMATI218PA3341"),
            # Mixed Devanagari + Latin
            ("बा 1 प 2345", "BA1PA2345"),
            ("Ba १ Pa २३४५", "BA1PA2345"),
            ("BA 15 च 7790", "BA15CHA7790"),
            ("बा 02 CHA २०४५", "BA2CHA2045"),
            ("BAGMATI ०२-०१८ PA 3341", "BAGMATI218PA3341"),
            # OCR mistakes in digit & letter positions
            ("Ba 1 Pa I2O4", "BA1PA1204"),
            ("BA OI PA S52I", "BA1PA5521"),
            ("BA 15 CHA B814", "BA15CHA8814"),
            ("BA1PAI234", "BA1PA1234"),
            ("BA 1 PA 12O4", "BA1PA1204"),
            ("Ba 88 Pa 9O44", "BA88PA9044"),
            ("8A I P4 123O", "BA1PA1230"),
            ("BA 01 P4 12O4", "BA1PA1204"),
            ("BA 1 PA Z34S", "BA1PA2345"),
            ("BA 1 PA 671Z", "BA1PA6712"),
            ("8A 92 PA 67I2", "BA92PA6712"),
            # Empty / whitespace edge cases
            ("", ""),
            ("   ", ""),
        ]
        self.assertGreaterEqual(len(cases), 25)
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalise_plate(raw), expected)
                self.assertEqual(normalize_nepali_plate(raw), expected)

    def test_letter_positions_not_corrupted_by_ocr_digit_fixes(self):
        self.assertEqual(normalise_plate("BA 2 PA 4480"), "BA2PA4480")
        self.assertEqual(normalise_plate("KO 1 PA 2040"), "KO1PA2040")
        self.assertEqual(normalise_plate("को १ प २०४०"), "KO1PA2040")
        self.assertEqual(normalise_plate("SA 1 CHA 505"), "SA1CHA505")


class TestFuzzyPlateMatch(unittest.TestCase):
    def test_exact_and_script_equiv_auto_match(self):
        for query in ["BA 1 PA 2345", "बा १ प २३४५", "BA-01-PA-2345", "BA 1 PA Z34S"]:
            res = match_plate_against_records(query, SAMPLE_DB)
            self.assertEqual(res["status"], "auto_match", msg=f"query={query} res={res}")
            self.assertGreater(res["score"], 90.0)
            self.assertTrue(res["auto_matched"])
            self.assertEqual(res["suggested_plate"], "Ba 1 Pa 2345")

    def test_bad_ocr_rescued_into_confirm_band(self):
        bad_outputs = [
            ("BA 1 PA 2348", "Ba 1 Pa 2345"),
            ("BA 1 PA 2399", "Ba 1 Pa 2345"),
            ("BA 2 PA 4488", "Ba 2 Pa 4480"),
            ("BA 92 PA 6792", "Ba 92 Pa 6712"),
            ("BA 1 CHA 5527", "Ba 1 Cha 5521"),
            ("BAGMATI 02 018 PA 3349", "Bagmati 02-018 Pa 3341"),
        ]
        for raw, expected_plate in bad_outputs:
            with self.subTest(raw=raw):
                res = match_plate_against_records(raw, SAMPLE_DB)
                self.assertIn(res["status"], ("confirm", "auto_match"))
                self.assertGreaterEqual(res["score"], 70.0)
                self.assertEqual(res["suggested_plate"], expected_plate)
                if res["score"] <= 90.0:
                    self.assertEqual(res["status"], "confirm")
                    self.assertTrue(res["requires_confirmation"])
                    self.assertIn("Did you mean", res["message_en"])

    def test_unknown_plate_not_found_bilingual(self):
        res = match_plate_against_records("XX 99 ZZ 0000", SAMPLE_DB)
        self.assertEqual(res["status"], "not_found")
        self.assertLess(res["score"], 70.0)
        self.assertIsNone(res["matched_owner"])
        self.assertIn("No vehicle found in the database for this number plate", res["message_en"])
        self.assertIn("यो नम्बर प्लेट डाटाबेसमा फेला परेन", res["message_ne"])


class TestPlateVoter(unittest.TestCase):
    def test_confidence_weighted_voting_beats_blurry_frame(self):
        voter = PlateVoter()
        voter.add_reading("veh-1", "BA 1 PA 2848", 0.35, method="contour")
        voter.add_reading("veh-1", "BA 1 PA 2345", 0.82, method="contour")
        voter.add_reading("veh-1", "बा १ प २३४५", 0.78, method="contour")
        voter.add_reading("veh-1", "BA-01-PA-2345", 0.70, method="contour")

        voted = voter.best_plate("veh-1")
        self.assertIsNotNone(voted)
        self.assertEqual(voted.normalized, "BA1PA2345")
        self.assertEqual(voted.vote_count, 3)
        self.assertEqual(voted.total_observations, 4)
        self.assertGreater(voted.confidence, 0.75)


class TestPreprocessAndContourLocator(unittest.TestCase):
    def test_preprocess_produces_variants_upscaled_400px(self):
        tiny = np.full((32, 96, 3), 230, dtype=np.uint8)
        cv2.putText(tiny, "BA 1 PA", (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2)
        variants, angle = preprocess_plate_variants(tiny, min_width=400)
        self.assertEqual(
            set(variants.keys()),
            {"clahe_gray", "denoised_sharp", "adaptive_thresh", "inverted_clahe"},
        )
        for name, img in variants.items():
            self.assertGreaterEqual(img.shape[1], 400, msg=f"{name} width < 400")
            self.assertEqual(img.ndim, 2)
        self.assertIsInstance(angle, float)

    def test_contour_locator_finds_plate_rectangle(self):
        frame = np.full((360, 480, 3), (60, 65, 72), dtype=np.uint8)
        cv2.rectangle(frame, (100, 70), (380, 310), (130, 140, 150), -1)
        cv2.rectangle(frame, (170, 235), (310, 278), (245, 245, 245), -1)
        cv2.rectangle(frame, (170, 235), (310, 278), (15, 15, 15), 2)
        cv2.putText(frame, "BA 1 PA 2345", (176, 263), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (10, 10, 10), 2)

        loc = locate_plate_with_contours(frame, (100, 70, 380, 310))
        self.assertIsNotNone(loc)
        self.assertEqual(loc.method, "contour")
        self.assertGreater(loc.crop.size, 0)
        self.assertGreater(loc.confidence, 0.1)

    def test_estimate_skew_angle_handles_all_hough_shapes(self):
        gray = np.full((60, 220), 220, dtype=np.uint8)
        shapes = [
            None,
            np.empty((0, 1, 4), dtype=np.int32),
            np.array([[[10, 10, 110, 20]]], dtype=np.int32),   # (1, 1, 4)
            np.array([[10, 10, 110, 20]], dtype=np.int32),     # (1, 4) -> used to crash with int32 unpack!
            np.array([10, 10, 110, 20], dtype=np.int32),       # (4,)
            np.array([[10, 10, 110, 20], [15, 25, 115, 35]], dtype=np.int32),  # (2, 4)
            np.array([10, 20, 30], dtype=np.int32),            # malformed (not divisible by 4)
        ]
        for ret in shapes:
            with self.subTest(shape=None if ret is None else ret.shape):
                with patch("detection.plate_preprocess.cv2.HoughLinesP", return_value=ret):
                    angle = estimate_skew_angle(gray)
                    self.assertIsInstance(angle, float)

    def test_preprocess_survives_deskew_and_variant_failures(self):
        tiny = np.full((32, 96, 3), 230, dtype=np.uint8)
        with patch("detection.plate_preprocess.deskew_plate", side_effect=RuntimeError("boom")):
            with patch("detection.plate_preprocess.cv2.fastNlMeansDenoising", side_effect=RuntimeError("denoise boom")):
                variants, angle = preprocess_plate_variants(tiny, min_width=300)
        self.assertEqual(angle, 0.0)
        self.assertIn("clahe_gray", variants)
        self.assertNotIn("denoised_sharp", variants)
        self.assertIn("adaptive_thresh", variants)

    def test_two_line_split_and_fragment_penalty(self):
        squarish = np.full((120, 200), 220, dtype=np.uint8)
        wide = np.full((80, 320), 220, dtype=np.uint8)
        self.assertTrue(is_two_line_crop(squarish))
        self.assertFalse(is_two_line_crop(wide))
        top, bottom = split_two_line_plate(squarish)
        self.assertGreater(top.shape[0], 60)
        self.assertGreater(bottom.shape[0], 60)

        frag = OCRCandidate(raw_text="२३४५", confidence=1.0, variant="clahe_gray", lang_pass="en+ne")
        full = OCRCandidate(raw_text="बा १ प २३४५", confidence=0.78, variant="denoised_sharp", lang_pass="en+ne_2line")
        self.assertGreater(_score_candidate(full, "BA1PA2345"), _score_candidate(frag, "2345"))

    def test_lock_plate_relative_box_reuse(self):
        frame = np.full((400, 600, 3), 80, dtype=np.uint8)
        rel = relative_box_from_vehicle((0.35, 0.65, 0.55, 0.75), (150, 100, 450, 350), 600, 400)
        locked = locate_plate_locked(frame, (170, 110, 470, 360), rel)
        self.assertIsNotNone(locked)
        self.assertEqual(locked.method, "manual")
        self.assertGreater(locked.crop.size, 0)


if __name__ == "__main__":
    unittest.main()
