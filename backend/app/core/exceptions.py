"""Exception hierarchy for the 30% milestone."""


class AppError(Exception):
    status_code: int = 500
    error_code: str = "internal_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(AppError):
    status_code = 422
    error_code = "validation_error"


class UnsupportedFileTypeError(ValidationError):
    error_code = "unsupported_file_type"


class FileTooLargeError(ValidationError):
    error_code = "file_too_large"


class ImageQualityError(ValidationError):
    error_code = "image_quality_rejected"


class InvalidRoomDimensionsError(ValidationError):
    error_code = "invalid_room_dimensions"


class InvalidCornersError(ValidationError):
    error_code = "invalid_corners"


class NotFoundError(AppError):
    status_code = 404
    error_code = "not_found"


class UploadNotFoundError(NotFoundError):
    error_code = "upload_not_found"


class StorageError(AppError):
    status_code = 503
    error_code = "storage_error"


class ImageProcessingError(AppError):
    status_code = 502
    error_code = "image_processing_failed"
