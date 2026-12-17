from __future__ import annotations

from functools import lru_cache

from django.conf import settings

from .base import MeterReadingRecognizer
from .easyocr_adapter import EasyOCRMeterReadingRecognizer
from .fake import FakeMeterReadingRecognizer


@lru_cache(maxsize=4)
def _build_recognizer(backend: str) -> MeterReadingRecognizer:
    if backend == "fake":
        return FakeMeterReadingRecognizer(None)
    if backend == "easyocr":
        return EasyOCRMeterReadingRecognizer()
    raise ValueError(f"Неизвестный OCR backend: {backend}")


def get_meter_reading_recognizer() -> MeterReadingRecognizer:
    backend = getattr(settings, "METER_OCR_BACKEND", "easyocr").lower()
    return _build_recognizer(backend)
