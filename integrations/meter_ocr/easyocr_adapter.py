from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from pathlib import Path

from .base import RecognitionResult
from .lcd import find_lcd, read_segments_scored


def _box_area(box) -> float:
    try:
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        return max(max(xs) - min(xs), 0.0) * max(max(ys) - min(ys), 0.0)
    except (TypeError, ValueError, IndexError):
        return 0.0


def _are_adjacent_fragments(first, second) -> bool:
    left, top, right, bottom = first
    next_left, next_top, _, next_bottom = second
    height = max(bottom - top, next_bottom - next_top)
    overlap = min(bottom, next_bottom) - max(top, next_top)
    return overlap >= height * 0.6 and -height * 0.15 <= next_left - right <= height * 0.6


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
        fragments = []
        for box, text, confidence in results:
            if not text.strip().isascii() or not text.strip().isdigit():
                continue
            try:
                xs, ys = zip(*box, strict=True)
                bounds = float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))
                fragments.append((bounds, text.strip(), max(0.0, min(1.0, float(confidence)))))
            except (TypeError, ValueError, IndexError):
                continue
        fragments.sort(key=lambda fragment: fragment[0][0])
        if len(fragments) < 2 or not all(
            _are_adjacent_fragments(left[0], right[0]) for left, right in pairwise(fragments)
        ):
            return candidates

        combined_text = "".join(text for _, text, _ in fragments)
        if 4 <= len(combined_text) <= 8:
            value = Decimal(int(combined_text))
            if previous_value is None or value >= previous_value:
                confidence_value = sum(confidence for _, _, confidence in fragments) / len(fragments)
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

    def read_serial_numbers(self, image_path: Path) -> set[str]:
        try:
            results = self._get_reader().readtext(
                str(image_path), allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789- ",
                detail=1, paragraph=False,
            )
        except Exception:
            return set()
        return {
            re.sub(r"[^A-Z0-9]", "", match.group())
            for _, text, confidence in results if confidence >= 0.65
            for match in re.finditer(r"\b[A-Z]{1,6}(?:\s*-\s*\d+|\s*\d{3,})\b", text.upper())
        }

    def _read_display_region(self, image_path: Path):
        """Дополнительный OCR-проход по зоне дисплея с усилением контраста."""
        import cv2

        image = cv2.imread(str(image_path))
        if image is None:
            return []

        height, width = image.shape[:2]
        x1, x2 = int(width * 0.12), int(width * 0.88)
        y1, y2 = int(height * 0.12), int(height * 0.70)
        crop = image[y1:y2, x1:x2]
        if crop.size == 0:
            return []

        return self._read_crop(crop)

    def _read_crop(self, crop):
        import cv2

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

    def _recognize_lcd(self, image_path: Path, previous_value: Decimal | None) -> RecognitionResult | None:
        import cv2

        image = cv2.imread(str(image_path))
        if image is None:
            return None
        display = find_lcd(image)
        if display is None:
            return None

        segment_result = read_segments_scored(display)
        try:
            batches = self._read_crop(display)
        except Exception:
            batches = []
        batch_winners = []
        for batch in batches:
            candidates = _collect_candidates(batch, previous_value=previous_value, combine_fragments=True)
            if candidates:
                batch_winners.append(max(candidates, key=lambda candidate: candidate["score"]))
        best = max(batch_winners, key=lambda candidate: candidate["score"], default=None)
        strong_values = {
            entry["value"] for entry in batch_winners if entry["confidence"] >= Decimal("0.70")
        }

        if segment_result is not None:
            segments, quality = segment_result
            segment_quality = Decimal(str(quality)).quantize(Decimal("0.0001"))
            value = Decimal(segments)
            if previous_value is not None and value < previous_value:
                return RecognitionResult(
                    None, Decimal(0), segments, "easyocr",
                    "Число на дисплее меньше предыдущего показания. Нужна проверка.", True,
                )
            matching_confidences = [
                entry["confidence"] for entry in batch_winners
                if entry["value"] == value and entry["raw_text"].strip().isascii()
                and entry["raw_text"].strip().isdigit()
            ]
            agrees = bool(matching_confidences) and strong_values <= {value}
            confidence = max(matching_confidences, default=None)
            return RecognitionResult(
                value, confidence.quantize(Decimal("0.0001")) if confidence is not None else None,
                segments, "easyocr",
                "EasyOCR и проверка сегментов дали одинаковое показание." if agrees else
                "Показание предложено по сегментам дисплея. EasyOCR его не подтвердил.",
                not agrees,
                segment_quality=segment_quality,
            )
        if best is not None:
            conflict = len(strong_values) > 1
            return RecognitionResult(
                best["value"], best["confidence"].quantize(Decimal("0.0001")), best["raw_text"], "easyocr",
                "Варианты обработки дисплея дали разные результаты." if conflict else
                "Показание распознано на найденном дисплее.",
                conflict,
            )
        return RecognitionResult(
            None, Decimal(0), "", "easyocr", "Дисплей найден, но прочитать цифры не удалось.", True,
        )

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

        lcd_result = self._recognize_lcd(image_path, previous_value)
        if lcd_result is not None:
            return lcd_result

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

        display_candidates = []
        display_winners = []
        for result_batch in display_results:
            batch = _collect_candidates(
                result_batch,
                previous_value=previous_value,
                source_bonus=0.15,
                combine_fragments=True,
            )
            if batch:
                display_candidates.extend(batch)
                display_winners.append(max(batch, key=lambda item: item["score"]))
        candidates.extend(display_candidates)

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
        conflict = any(
            candidate["confidence"] >= Decimal("0.70") and candidate["value"] != best["value"]
            for candidate in display_winners
        )
        source = "по области дисплея" if best in display_candidates else "по полному изображению"
        return RecognitionResult(
            value=best["value"],
            confidence=best["confidence"].quantize(Decimal("0.0001")),
            raw_text=str(best["raw_text"]),
            backend="easyocr",
            diagnostic="Варианты обработки дали разные результаты." if conflict else f"Показание выбрано {source}.",
            requires_review=conflict,
        )
