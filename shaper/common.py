"""Errors and input validation shared by the figure services."""

class GenerationError(RuntimeError):
    """A model response could not be converted to a valid outline."""


class BackendUnavailable(GenerationError):
    pass


class BackendTimeout(GenerationError):
    pass


def canonical_text(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        raise ValueError("Description must contain 1 to 500 characters.")
    return " ".join(text.split())

