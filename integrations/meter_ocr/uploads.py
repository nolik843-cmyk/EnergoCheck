from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

from .base import MeterReadingRecognizer, RecognitionResult


def recognize_upload(
    photo, *, recognizer: MeterReadingRecognizer, previous_value: Decimal | None = None,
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
            return recognizer.recognize(path, previous_value=previous_value)
    finally:
        photo.seek(0)
