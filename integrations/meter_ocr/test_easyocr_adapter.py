from decimal import Decimal
from pathlib import Path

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
