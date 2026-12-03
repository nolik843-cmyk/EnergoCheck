import re
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

from .base import MeterReadingRecognizer, RecognitionResult


def recognize_upload(
    photo, *, recognizer: MeterReadingRecognizer, previous_value: Decimal | None = None,
    expected_serial: str | None = None, registered_serials: tuple[str, ...] = (),
    require_serial_match: bool = False,
) -> RecognitionResult:
    try:
        photo.seek(0)
        with Image.open(photo) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("Файл не является корректным изображением.") from exc

    photo.seek(0)
    suffix = Path(getattr(photo, "name", "")).suffix or ".jpg"
    try:
        with TemporaryDirectory() as directory:
            path = Path(directory) / f"reading{suffix}"
            with path.open("wb") as target:
                for chunk in photo.chunks():
                    target.write(chunk)
            result = recognizer.recognize(path, previous_value=previous_value)
            read_serials = getattr(recognizer, "read_serial_numbers", None)
            if expected_serial is None or read_serials is None:
                return result
            serials = read_serials(path)
            expected = re.sub(r"[^A-Z0-9]", "", expected_serial.upper())
            known = {re.sub(r"[^A-Z0-9]", "", serial.upper()) for serial in registered_serials}
            prefix = re.match(r"[A-Z]+", expected)
            detected = {
                serial for serial in serials
                if serial in known or (prefix and re.fullmatch(prefix.group() + r"\d+", serial))
            }
            if detected - {expected}:
                raise ValidationError(
                    "На фотографии номер другого или неизвестного прибора. "
                    "Выберите свой прибор и загрузите фото с его номером."
                )
            if detected != {expected}:
                if require_serial_match:
                    raise ValidationError(
                        "Не удалось сверить номер прибора. Загрузите фото, на котором полностью видны дисплей и серийный номер выбранного счётчика."
                    )
                return replace(
                    result,
                    requires_review=True,
                    diagnostic=f"{result.diagnostic} Номер прибора требует проверки сотрудником.".strip(),
                )
            return result
    finally:
        photo.seek(0)
