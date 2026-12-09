"""HTTP to ESPN: one GET with retries, and ESPN's answers turned into this package's errors.

The client builds the URLs; this module only knows how to ask for one."""

import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from espn_football.exceptions import (
    ESPNFootballConnectionError,
    ESPNFootballNotFoundError,
    ESPNFootballParseError,
    ESPNFootballTooManyRequestsError,
)

log = logging.getLogger(__name__)

MAX_RETRY_WAIT = 60.0
"""The longest wait between tries, in seconds: waits double from 1 s up to this, then stay at it."""


class Transport:
    """GETs JSON objects from ESPN. Network errors, rate limits (429) and server errors (5xx) are
    tried again `retries` times, waiting 1 s, then 2 s, 4 s… up to `MAX_RETRY_WAIT` (60 s)."""

    def __init__(
        self,
        http: httpx.Client,
        retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http
        self._retries = retries
        self._sleep = sleep

    def get(self, url: str, params: Mapping[str, str] | None = None) -> dict[str, Any]:
        """ESPN's JSON object at `url` (absolute, or relative to the client's base URL)."""
        for attempt in range(self._retries + 1):
            last = attempt == self._retries
            try:
                response = self._http.get(url, params=params)
            except httpx.HTTPError as error:
                if last:
                    raise ESPNFootballConnectionError(f"ESPN unreachable: {error}") from error
                self._wait(attempt, f"{url}: {error}")
                continue
            if _retryable(response) and not _not_found(response) and not last:
                self._wait(attempt, f"{url}: HTTP {response.status_code}")
                continue
            return _json(response, url, params)
        raise AssertionError("unreachable")  # pragma: no cover

    def _wait(self, attempt: int, why: str) -> None:
        # Doubling stops at the cap before it's computed: 2.0 ** 1025 overflows a float.
        delay = MAX_RETRY_WAIT if attempt >= 6 else min(2.0**attempt, MAX_RETRY_WAIT)
        log.debug("Retrying in %.0f s after %s", delay, why)
        self._sleep(delay)


def _retryable(response: httpx.Response) -> bool:
    return response.status_code == 429 or response.status_code >= 500


ESPN_NOT_FOUND = 2404
"""The code ESPN puts in a 500's body when what was asked for doesn't exist (an unknown club's
schedule): `{"code": 2404, "detail": "http error: not found"}`."""


def _not_found(response: httpx.Response) -> bool:
    """A 404, or a server error whose body says not found."""
    if response.status_code == 404:
        return True
    if response.status_code < 500:
        return False
    try:
        body = response.json()
    except (ValueError, RecursionError):
        return False
    return isinstance(body, dict) and body.get("code") == ESPN_NOT_FOUND


def _json(response: httpx.Response, url: str, params: Mapping[str, str] | None) -> dict[str, Any]:
    """The response's JSON object, or the error it stands for."""
    status = response.status_code
    if _not_found(response):
        raise ESPNFootballNotFoundError(f"ESPN has no {url} {dict(params or {})}", response)
    if status == 429:
        raise ESPNFootballTooManyRequestsError(f"ESPN answered 429 for {url}", response)
    if status >= 400:
        raise ESPNFootballConnectionError(f"ESPN answered {status} for {url}", response)
    try:
        payload = response.json()
    except (ValueError, RecursionError) as error:  # RecursionError: nested too deep to decode
        raise ESPNFootballParseError(f"{url}: not JSON") from error
    if not isinstance(payload, dict):
        raise ESPNFootballParseError(f"{url}: not a JSON object")
    return payload
