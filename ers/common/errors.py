"""Suite-wide exceptions."""


class ERSError(Exception):
    """Base class for suite errors."""


class TruthAccessError(ERSError):
    """Raised when non-eval code tries to read hidden ground truth (golden rule 7)."""


class SpecError(ERSError):
    """Input violates the shared schema or a specialist precondition."""


class ExtractionFailed(ERSError):
    """The LLM extraction for a document failed after retries."""
