"""Project-scoped SDK. Pass connection settings through the launcher environment."""

from .client import SlideClient, SlideError

__all__ = ["SlideClient", "SlideError"]
