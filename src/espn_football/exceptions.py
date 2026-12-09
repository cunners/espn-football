"""What can go wrong talking to ESPN. Every error is an `ESPNFootballError`."""

from typing import Any


class ESPNFootballError(Exception):
    """Base class for every error this package raises."""


class ESPNFootballConnectionError(ESPNFootballError):
    """ESPN couldn't be reached, or answered with an error.

    ``response`` carries the HTTP response when there was one, so callers can inspect it.
    """

    def __init__(self, message: str, response: Any = None) -> None:
        super().__init__(message)
        self.response = response


class ESPNFootballNotFoundError(ESPNFootballConnectionError):
    """ESPN has no such match, team or league (HTTP 404)."""


class ESPNFootballTooManyRequestsError(ESPNFootballConnectionError):
    """ESPN is limiting requests (HTTP 429): wait and try again later."""


class ESPNFootballParseError(ESPNFootballError):
    """ESPN's data isn't shaped as expected: ESPN has probably changed it, and this package
    needs an update. The message names what was missing."""
