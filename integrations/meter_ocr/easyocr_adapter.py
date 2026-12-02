from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .base import RecognitionResult


def _box_area(box) -> float:
    try:
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        return max(max(xs) - min(xs), 0.0) * max(max(ys) - min(ys), 0.0)
    except (TypeError, ValueError, IndexError):
        return 0.0


def _normalize_numeric_text(text: str) -> tuple[str, Decimal] | None:
    normalized = re.sub(r"[^0-9.,]", "", text).replace(",", ".")
    if not normalized:
        return None

    # EasyOCR иногда воспринимает разделители/надписи корпуса как часть числа.
    # Для показаний счётчика предпочитаем целые 4–8-значные значения.
    compact_digits = re.sub(r"[^0-9]", "", normalized)
    if 4 <= len(compact_digits) <= 8:
        try:
            return compact_digits, Decimal(int(compact_digits))
        except (InvalidOperation, ValueError):
            return None

    try:
        value = Decimal(normalized)
    except InvalidOperation:
        return None
    return normalized, value


class EasyOCRMeterReadingRecognizer:
    def __init__(self, languages: list[str] | None = None) -> None:
        self.languages = languages or ["en"]
        self._reader = None

    def _get_reader(self):
        if self._reader is None:
            import easyocr

            self._reader = easyocr.Reader(self.languages, gpu=False, verbose=False)
        return self._reader

    def recognize(
        self,
        image_path: Path,
        previous_value: Decimal | None = None,
    ) -> RecognitionResult:
        if not image_path.is_file():
            return RecognitionResult(
                value=None,
                confidence=Decimal("0"),
                raw_text="",
                backend="easyocr",
                diagnostic="Файл изображения не найден.",
            )

        try:
            results = self._get_reader().readtext(
                str(image_path),
                allowlist="0123456789.,",
                detail=1,
            )
        except Exception as exc:
            return RecognitionResult(
                value=None,
                confidence=Decimal("0"),
                raw_text="",
                backend="easyocr",
                diagnostic=f"Ошибка OCR: {exc.__class__.__name__}",
            )

        parsed: list[dict[str, object]] = []
        max_area = max((_box_area(box) for box, _text, _conf in results), default=0.0)

        for box, text, confidence in results:
            numeric = _normalize_numeric_text(text)
            if numeric is None:
                continue
            normalized_text, value = numeric

            try:
                confidence_value = max(0.0, min(1.0, float(confidence)))
            except (TypeError, ValueError):
                confidence_value = 0.0

            # Показание накопительного счётчика в обычной ситуации не уменьшается.
            # Это фильтр кандидатов OCR, а не фильтр аномалий: большие скачки разрешены.
            if previous_value is not None and value < previous_value:
                continue

            digit_count = len(re.sub(r"[^0-9]", "", normalized_text))
            size_score = (_box_area(box) / max_area) if max_area > 0 else 0.0
            digit_score = min(digit_count / 6.0, 1.0)
            combined_score = (
                confidence_value * 0.55
                + size_score * 0.30
                + digit_score * 0.15
            )
            parsed.append(
                {
                    "score": combined_score,
                    "confidence": Decimal(str(confidence_value)),
                    "value": value,
                    "raw_text": text,
                }
            )

        if not parsed:
            diagnostic = (
                "Подходящее показание не найдено. Кандидаты OCR либо отсутствуют, "
                "либо меньше предыдущего подтверждённого показания."
                if previous_value is not None
                else "Цифровое показание не найдено."
            )
            return RecognitionResult(
                value=None,
                confidence=Decimal("0"),
                raw_text="",
                backend="easyocr",
                diagnostic=diagnostic,
            )

        best = max(parsed, key=lambda item: float(item["score"]))
        return RecognitionResult(
            value=best["value"],
            confidence=best["confidence"].quantize(Decimal("0.0001")),
            raw_text=str(best["raw_text"]),
            backend="easyocr",
            diagnostic=(
                f"Выбрано показание не ниже предыдущего значения {previous_value}."
                if previous_value is not None
                else ""
            ),
        )
