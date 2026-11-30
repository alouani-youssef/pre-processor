class PreProcessorError(Exception):
    """Base class for all errors raised by the engine."""


class ConfigurationError(PreProcessorError):
    """Invalid or missing runtime configuration."""


class UseCaseValidationError(PreProcessorError):
    """A use-case definition could not be loaded or failed validation."""


class ExternalServiceError(PreProcessorError):
    """An external dependency (e.g. Duckling) failed or timed out."""
