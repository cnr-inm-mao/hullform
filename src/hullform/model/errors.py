"""Domain-specific exceptions."""


class HullFormError(ValueError):
    """Base exception for invalid HullForm model data."""


class SchemaValidationError(HullFormError):
    """Raised when input does not satisfy the packaged JSON Schema."""


class RelationResolutionError(HullFormError):
    """Raised when hull relations cannot be resolved safely."""


class UnsupportedFeatureError(HullFormError):
    """Raised when a valid model requests an unavailable backend capability."""


class BuildError(HullFormError):
    """Raised when an end-to-end build cannot complete."""
