from decimal import Decimal

import cv2
import numpy as np

from integrations.meter_ocr.easyocr_adapter import (
    EasyOCRMeterReadingRecognizer,
    _collect_candidates,
)
from integrations.meter_ocr.factory import get_meter_reading_recognizer


class StubReader:
    def __init__(self, results):
        self.results = results

    def readtext(self, *_args, **_kwargs):
        return self.results


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def test_ocr_prefers_display_value_over_serial_digits(tmp_path):
    image = tmp_path / "meter.jpg"
    image.write_bytes(b"test")

    recognizer = EasyOCRMeterReadingRecognizer()
    recognizer._reader = StubReader([
        (box(0, 0, 60, 20), "0001", 0.99),
        (box(0, 30, 240, 100), "01390", 0.86),
    ])

    result = recognizer.recognize(image, previous_value=Decimal("1126"))

    assert result.value == Decimal("1390")
    assert result.raw_text == "01390"
    assert result.confidence == Decimal("0.8600")


def test_ocr_rejects_candidate_below_previous_reading(tmp_path):
    image = tmp_path / "meter.jpg"
    image.write_bytes(b"test")

    recognizer = EasyOCRMeterReadingRecognizer()
    recognizer._reader = StubReader([
        (box(0, 0, 100, 30), "0.0001", 0.98),
        (box(0, 40, 80, 60), "0001", 0.99),
    ])

    result = recognizer.recognize(image, previous_value=Decimal("1126"))

    assert result.value is None
    assert result.confidence == Decimal("0")
    assert "меньше предыдущего" in result.diagnostic


def test_ocr_allows_large_jump_for_anomaly_detection(tmp_path):
    image = tmp_path / "meter.jpg"
    image.write_bytes(b"test")

    recognizer = EasyOCRMeterReadingRecognizer()
    recognizer._reader = StubReader([
        (box(0, 0, 240, 100), "01990", 0.90),
    ])

    result = recognizer.recognize(image, previous_value=Decimal("1126"))

    assert result.value == Decimal("1990")


def test_ocr_reader_is_reused_between_requests(settings):
    settings.METER_OCR_BACKEND = "easyocr"

    first = get_meter_reading_recognizer()
    second = get_meter_reading_recognizer()

    assert first is second


def test_serial_ocr_recognizes_short_hyphenated_numbers(tmp_path):
    recognizer = EasyOCRMeterReadingRecognizer()
    recognizer._reader = StubReader([
        (box(0, 0, 30, 10), "M-90", 0.9),
        (box(0, 20, 60, 30), "01516", 0.95),
    ])
    assert recognizer.read_serial_numbers(tmp_path / "photo.jpg") == {"M90"}



def test_fragmented_display_digits_can_be_reassembled():
    results = [
        (box(0, 0, 50, 30), "01", 0.88),
        (box(55, 0, 140, 30), "390", 0.91),
    ]

    candidates = _collect_candidates(
        results,
        previous_value=Decimal("1126"),
        source_bonus=0.15,
        combine_fragments=True,
    )

    values = {candidate["value"] for candidate in candidates}
    assert Decimal("1390") in values


def test_large_metadata_number_does_not_block_display_fallback(tmp_path, monkeypatch):
    image = tmp_path / "meter.jpg"
    image.write_bytes(b"test")

    recognizer = EasyOCRMeterReadingRecognizer()
    recognizer._reader = StubReader([
        (box(0, 0, 120, 30), "2026", 0.99),
    ])

    monkeypatch.setattr(
        recognizer,
        "_read_display_region",
        lambda _path: [[(box(0, 0, 240, 100), "01390", 0.90)]],
    )

    result = recognizer.recognize(image, previous_value=Decimal("1126"))

    assert result.value == Decimal("1390")


def test_ocr_does_not_join_numbers_across_rows_or_wide_gaps():
    for next_box in (box(55, 55, 140, 85), box(125, 0, 210, 30)):
        candidates = _collect_candidates(
            [(box(0, 0, 50, 30), "01", 0.88), (next_box, "432", 0.91)],
            previous_value=Decimal(1390), combine_fragments=True,
        )
        assert candidates == []


def test_green_lcd_segments_recover_reading_from_wrong_easyocr_guess(tmp_path):
    photo = np.full((420, 760, 3), 195, dtype=np.uint8)
    cv2.rectangle(photo, (80, 135), (680, 315), (120, 173, 120), -1)
    segments = [
        ((10, 4), (52, 4)), ((4, 12), (4, 57)), ((58, 12), (58, 57)),
        ((10, 65), (52, 65)), ((4, 73), (4, 117)), ((58, 73), (58, 117)),
        ((10, 125), (52, 125)),
    ]
    for index, pattern in enumerate(("1110111", "0010010", "0111010", "1011011", "1011101")):
        x, y = 116 + 100 * index, 158
        for enabled, ((x1, y1), (x2, y2)) in zip(pattern, segments, strict=True):
            if enabled == "1":
                cv2.line(photo, (x + x1, y + y1), (x + x2, y + y2), (25, 30, 25), 9)
    rotated = cv2.getRotationMatrix2D((380, 210), 8, 1)
    photo = cv2.warpAffine(photo, rotated, (760, 420), borderValue=(195, 195, 195))
    path = tmp_path / "lcd.png"
    assert cv2.imwrite(str(path), photo)

    recognizer = EasyOCRMeterReadingRecognizer()
    recognizer._reader = StubReader([(box(0, 0, 140, 35), "6611", 0.3963)])
    result = recognizer.recognize(path, previous_value=Decimal(1390))
    assert result.value == Decimal(1432)
    assert result.raw_text == "01432"
    assert result.confidence is None
    assert Decimal(0) < result.segment_quality < Decimal(1)
    assert result.requires_review

    recognizer._reader = StubReader([(box(0, 0, 140, 35), "01432", 0.88)])
    result = recognizer.recognize(path, previous_value=Decimal(1390))
    assert result.value == Decimal(1432)
    assert result.confidence == Decimal("0.8800")
    assert not result.requires_review
