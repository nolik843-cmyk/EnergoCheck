from __future__ import annotations

from django.conf import settings

from .base import MeterReadingRecognizer
from .easyocr_adapter import EasyOCRMeterReadingRecognizer
from .fake import FakeMeterReadingRecognizer


def get_meter_reading_recognizer() -> MeterReadingRecognizer:
    backend = getattr(settings, "METER_OCR_BACKEND", "easyocr").lower()
    if backend == "fake":
        return FakeMeterReadingRecognizer(None)
    if backend == "easyocr":
        return EasyOCRMeterReadingRecognizer()
    raise ValueError(f"Неизвестный OCR backend: {backend}")
