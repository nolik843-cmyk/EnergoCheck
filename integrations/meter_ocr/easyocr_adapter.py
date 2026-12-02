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


def _box_left(box) -> float:
    try:
        return min(float(point[0]) for point in box)
    except (TypeError, ValueError, IndexError):
        return 0.0


def _normalize_numeric_text(text: str) -> tuple[str, Decimal] | None:
    normalized = re.sub(r"[^0-9.,]", "", text).replace(",", ".")
    if not normalized:
        return None

    compact_digits = re.sub(r"[^0-9]", "", normalized)

    # На бытовом счётчике основное показание обычно отображается 4–8 цифрами.
    # Разделители, ошибочно увиденные внутри такого набора, игнорируем.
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


def _collect_candidates(
    results,
    *,
    previous_value: Decimal | None,
    source_bonus: float = 0.0,
    combine_fragments: bool = False,
) -> list[dict[str, object]]:
    candidates: list[dict[str, object]] = []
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

        # Предыдущее значение используется только как фильтр явно ошибочного OCR.
        # Большие положительные скачки разрешены — их дальше анализирует ML.
        if previous_value is not None and value < previous_value:
            continue

        digit_count = len(re.sub(r"[^0-9]", "", normalized_text))
        size_score = (_box_area(box) / max_area) if max_area > 0 else 0.0
        digit_score = min(digit_count / 6.0, 1.0)
        combined_score = (
            confidence_value * 0.55
            + size_score * 0.25
            + digit_score * 0.15
            + source_bonus
        )
        candidates.append(
            {
                "score": combined_score,
                "confidence": Decimal(str(confidence_value)),
                "value": value,
                "raw_text": text,
            }
        )

    if combine_fragments and len(results) >= 2:
        ordered = sorted(results, key=lambda item: _box_left(item[0]))
        fragments: list[str] = []
        confidences: list[float] = []
        for _box, text, confidence in ordered:
            digits = re.sub(r"[^0-9]", "", text)
            if not digits:
                continue
            fragments.append(digits)
            try:
                confidences.append(max(0.0, min(1.0, float(confidence))))
            except (TypeError, ValueError):
                confidences.append(0.0)

        combined_text = "".join(fragments)
        if 4 <= len(combined_text) <= 8:
            value = Decimal(int(combined_text))
            if previous_value is None or value >= previous_value:
                confidence_value = sum(confidences) / len(confidences) if confidences else 0.0
                candidates.append(
                    {
                        "score": confidence_value * 0.55 + 0.25 + 0.15 + source_bonus,
                        "confidence": Decimal(str(confidence_value)),
                        "value": value,
                        "raw_text": combined_text,
                    }
                )

    return candidates


class EasyOCRMeterReadingRecognizer:
    def __init__(self, languages: list[str] | None = None) -> None:
        self.languages = languages or ["en"]
        self._reader = None

    def _get_reader(self):
        if self._reader is None:
            import easyocr

            self._reader = easyocr.Reader(self.languages, gpu=False, verbose=False)
        return self._reader

    def _read_display_region(self, image_path: Path):
        """Дополнительный OCR-проход по зоне дисплея с усилением контраста."""
        import cv2

        image = cv2.imread(str(image_path))
        if image is None:
            return []

        height, width = image.shape[:2]
        x1, x2 = int(width * 0.12), int(width * 0.88)
        y1, y2 = int(height * 0.12), int(height * 0.46)
        crop = image[y1:y2, x1:x2]
        if crop.size == 0:
            return []

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
        gray = cv2.equalizeHist(gray)

        thresholded = cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31,
            8,
        )

        reader = self._get_reader()
        common = {
            "allowlist": "0123456789.,",
            "detail": 1,
            "paragraph": False,
            "text_threshold": 0.45,
            "low_text": 0.25,
        }
        return [
            reader.readtext(gray, **common),
            reader.readtext(thresholded, **common),
        ]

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
            full_results = self._get_reader().readtext(
                str(image_path),
                allowlist="0123456789.,",
                detail=1,
                paragraph=False,
            )
        except Exception as exc:
            return RecognitionResult(
                value=None,
                confidence=Decimal("0"),
                raw_text="",
                backend="easyocr",
                diagnostic=f"Ошибка OCR: {exc.__class__.__name__}",
            )

        candidates = _collect_candidates(
            full_results,
            previous_value=previous_value,
        )

        # Если общий снимок уже дал уверенное правдоподобное значение,
        # дополнительная обработка не нужна.
        if candidates:
            first_best = max(candidates, key=lambda item: float(item["score"]))
            value_is_close_enough_for_fast_path = (
                previous_value is None
                or first_best["value"] <= previous_value * Decimal("1.50")
            )
            if (
                first_best["confidence"] >= Decimal("0.85")
                and value_is_close_enough_for_fast_path
            ):
                return RecognitionResult(
                    value=first_best["value"],
                    confidence=first_best["confidence"].quantize(Decimal("0.0001")),
                    raw_text=str(first_best["raw_text"]),
                    backend="easyocr",
                    diagnostic="Показание распознано на полном изображении.",
                )

        try:
            display_results = self._read_display_region(image_path)
        except Exception:
            display_results = []

        for result_batch in display_results:
            candidates.extend(
                _collect_candidates(
                    result_batch,
                    previous_value=previous_value,
                    source_bonus=0.15,
                    combine_fragments=True,
                )
            )

        if not candidates:
            diagnostic = (
                "Подходящее показание не найдено. OCR-кандидаты отсутствуют "
                "или меньше предыдущего подтверждённого показания."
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

        best = max(candidates, key=lambda item: float(item["score"]))
        return RecognitionResult(
            value=best["value"],
            confidence=best["confidence"].quantize(Decimal("0.0001")),
            raw_text=str(best["raw_text"]),
            backend="easyocr",
            diagnostic=(
                "Показание выбрано по дисплею с учётом предыдущего подтверждённого значения."
                if previous_value is not None
                else "Показание выбрано по области дисплея."
            ),
        )
