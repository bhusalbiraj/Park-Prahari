"""Tests for English, Nepali (Devanagari), mixed, and OCR-noisy number plates.

Run with:
    python -m unittest tests/test_plates.py -v
"""

from __future__ import annotations

import unittest

from backend.services.nepal import normalise_plate


class TestNormalisePlate(unittest.TestCase):
    def test_latin_and_nepali_variants(self):
        cases = [
            # Standard Latin forms
            ("Ba 1 Pa 1234", "BA1PA1234"),
            ("BA 1 PA 1234", "BA1PA1234"),
            ("Ba-1-Pa-1234", "BA1PA1234"),
            ("BA-01-PA-1234", "BA1PA1234"),
            ("ba 01 pa 1234", "BA1PA1234"),
            ("BA1PA1234", "BA1PA1234"),
            # Devanagari forms
            ("बा १ प १२३४", "BA1PA1234"),
            ("बा ०१ प १२३४", "BA1PA1234"),
            ("बा-९२-प-६७१२", "BA92PA6712"),
            ("बा १ च ५५२१", "BA1CHA5521"),
            ("ना २ ख ३४५६", "NA2KHA3456"),
            ("ज ३ प ७८९०", "JA3PA7890"),
            # Province plate in Nepali & English
            ("बागमती ०२-०१८ प ३३४१", "BAGMATI218PA3341"),
            ("Bagmati 02-018 Pa 3341", "BAGMATI218PA3341"),
            # Mixed Devanagari + Latin
            ("बा 1 प 2345", "BA1PA2345"),
            ("Ba १ Pa २३४५", "BA1PA2345"),
            ("BA 15 च 7790", "BA15CHA7790"),
            # OCR mistakes in digit positions ONLY (O->0, I->1, S->5, B->8)
            ("Ba 1 Pa I2O4", "BA1PA1204"),
            ("BA OI PA S52I", "BA1PA5521"),
            ("BA 15 CHA B814", "BA15CHA8814"),
            ("BA1PAI234", "BA1PA1234"),
            ("BA 1 PA 12O4", "BA1PA1204"),
            ("Ba 88 Pa 9O44", "BA88PA9044"),
            # Empty / whitespace edge cases
            ("", ""),
            ("   ", ""),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalise_plate(raw), expected)

    def test_letter_positions_not_corrupted_by_ocr_digit_fixes(self):
        # Letters like B in BA, S in SA, O in KO must remain letters
        self.assertEqual(normalise_plate("BA 2 PA 4480"), "BA2PA4480")
        self.assertEqual(normalise_plate("KO 1 PA 2040"), "KO1PA2040")
        self.assertEqual(normalise_plate("को १ प २०४०"), "KO1PA2040")
        self.assertEqual(normalise_plate("SA 1 CHA 505"), "SA1CHA505")


if __name__ == "__main__":
    unittest.main()
