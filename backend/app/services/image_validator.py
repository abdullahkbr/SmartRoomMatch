"""Image validation — format, size, and integrity checks."""

import io
import logging

from PIL import Image, UnidentifiedImageError

from app.config import Settings
from app.core.exceptions import FileTooLargeError, ImageQualityError, UnsupportedFileTypeError

logger = logging.getLogger(__name__)


class ImageValidator:
    """Single responsibility: decide pass/fail for an uploaded image."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def validate(self, *, filename: str, content_type: str, raw_bytes: bytes) -> None:
        self._check_content_type(content_type)
        self._check_extension(filename)
        self._check_size(raw_bytes)
        self._check_integrity(raw_bytes)

    def _check_content_type(self, content_type: str) -> None:
        if content_type not in self._settings.ALLOWED_IMAGE_TYPES:
            raise UnsupportedFileTypeError(
                f"'{content_type}' is not supported.",
                details={"allowed": self._settings.ALLOWED_IMAGE_TYPES},
            )

    def _check_extension(self, filename: str) -> None:
        ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
        if ext not in self._settings.ALLOWED_EXTENSIONS:
            raise UnsupportedFileTypeError(
                f"Extension '{ext}' is not supported.",
                details={"allowed": self._settings.ALLOWED_EXTENSIONS},
            )

    def _check_size(self, raw_bytes: bytes) -> None:
        if len(raw_bytes) == 0:
            raise FileTooLargeError("Uploaded file is empty.")
        max_bytes = self._settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if len(raw_bytes) > max_bytes:
            raise FileTooLargeError(
                f"File exceeds the {self._settings.MAX_UPLOAD_SIZE_MB} MB limit.",
                details={"size_bytes": len(raw_bytes), "max_bytes": max_bytes},
            )

    def _check_integrity(self, raw_bytes: bytes) -> None:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.verify()
            with Image.open(io.BytesIO(raw_bytes)) as img:
                w, h = img.size
                if w < 1 or h < 1:
                    raise ImageQualityError(
                        "Could not read this image. Please try another photo.",
                        details={"width": w, "height": h},
                    )
                logger.info("Upload image OK — %sx%s (%d bytes)", w, h, len(raw_bytes))
        except ImageQualityError:
            raise
        except UnidentifiedImageError as exc:
            raise ImageQualityError("File is not a valid image.", details={"reason": str(exc)})
        except Exception as exc:
            raise ImageQualityError("Could not read this image.", details={"reason": str(exc)})
