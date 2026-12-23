"""Paced HTTP requests to one source. Response bodies stay in memory."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from types import MappingProxyType

from public_spend.privacy import Source

try:
    _VERSION = version("public-spend-pl")
except PackageNotFoundError:
    _VERSION = "0"
USER_AGENT = f"public-spend-pl/{_VERSION}"
# Bodies are held in memory. The largest expected one, an EU Funds list, is about 60 MB.
MAX_BODY_BYTES = 200_000_000


@dataclass(frozen=True)
class Policy:
    """How politely to call one source; all durations are seconds."""

    interval: float
    timeout: float = 60.0
    backoff: float = 5.0
    backoff_cap: float = 300.0
    max_failures: int = 5


POLICIES: Mapping[Source, Policy] = MappingProxyType(
    {
        Source.KRS: Policy(interval=1.0),
        Source.EU_FUNDS: Policy(interval=1.0, timeout=300.0),
        # The publisher guarantees 30 requests a minute; this stays at 24.
        Source.BZP: Policy(interval=2.5, timeout=120.0),
        # Far inside the fair usage policy of 600 downloads in 6 minutes.
        Source.TED: Policy(interval=1.0, timeout=300.0),
    }
)


@dataclass(frozen=True)
class Response:
    """What a transport returns. The body is left out of ``repr``."""

    status: int
    body: bytes = field(default=b"", repr=False)
    retry_after: str | None = None


Transport = Callable[..., Response]
"""Called as ``(url, headers, timeout)``, with the request bytes of a POST as a fourth argument."""


class FetchError(Exception):
    """A request failed. Carries the source and status only, never a URL or a body."""

    def __init__(self, source: Source, status: int | None, problem: str = "request failed"):
        super().__init__(f"{source}: {problem} ({f'HTTP {status}' if status else 'no response'})")
        self.status = status


class SourceStopped(FetchError):
    """The source failed too often; this client sends no further requests."""


class _BodyTooLarge(Exception):
    """A body over ``MAX_BODY_BYTES``; a retry would download it again."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: a followed one is an unpaced request, possibly to another host."""

    def redirect_request(self, *args: object) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirects)


def urllib_transport(
    url: str, headers: Mapping[str, str], timeout: float, data: bytes | None = None
) -> Response:
    """Send one request with the standard library, which keeps no cache and writes no files."""
    sent = dict(headers) | ({"Content-Type": "application/json"} if data is not None else {})
    request = urllib.request.Request(url, data=data, headers=sent)
    try:
        with _OPENER.open(request, timeout=timeout) as answer:
            body = answer.read(MAX_BODY_BYTES + 1)
            if len(body) > MAX_BODY_BYTES:
                raise _BodyTooLarge
            # A read with a size returns a cut off body without raising.
            if answer.length:
                raise http.client.IncompleteRead(b"", answer.length)
            return Response(answer.status, body)
    except urllib.error.HTTPError as error:
        with error:
            return Response(error.code, retry_after=error.headers.get("Retry-After"))


class Client:
    """Requests to one source: paced, retried on 429, 5xx and network errors."""

    def __init__(
        self,
        source: Source,
        *,
        transport: Transport = urllib_transport,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.source = source
        self._policy = POLICIES[source]
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._next_start = clock()
        self._failures = 0
        self._stopped: SourceStopped | None = None

    def get(
        self, url: str, params: Mapping[str, object] | None = None, *, isolated: bool = False
    ) -> bytes:
        """Return the body of a successful GET; raises as ``fetch`` does."""
        attempts = self._policy.max_failures - 1 if isolated else None
        return self.fetch(url, params, attempts=attempts, isolated=isolated).body

    def post(self, url: str, document: object, *, isolated: bool = False) -> bytes:
        """``get`` for a JSON POST that only reads, so that a retry is safe."""
        attempts = self._policy.max_failures - 1 if isolated else None
        data = json.dumps(document).encode()
        return self.fetch(url, data=data, attempts=attempts, isolated=isolated).body

    def fetch(
        self,
        url: str,
        params: Mapping[str, object] | None = None,
        *,
        attempts: int | None = None,
        data: bytes | None = None,
        isolated: bool = False,
    ) -> Response:
        """Return the answer of a successful GET.

        Raises ``FetchError`` for a status that a retry cannot fix, or after ``attempts`` failed
        attempts of this request, and ``SourceStopped`` after ``max_failures`` failed attempts in
        a row, on a 403, or when the source asks for a longer pause than ``backoff_cap`` or names
        it in a form other than seconds. A 404 is an
        answer of a working source, so it ends such a row like a success does.

        The failures of an ``isolated`` request, one broken resource, do not add to that row.
        Give it ``attempts`` below ``max_failures``.
        """
        before = self._failures
        if isolated:
            self._failures = 0
        try:
            return self._fetch(url, params, attempts, data)
        except FetchError:
            if isolated:
                self._failures = before
            raise

    def _fetch(
        self,
        url: str,
        params: Mapping[str, object] | None,
        attempts: int | None,
        data: bytes | None,
    ) -> Response:
        failed = 0
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        while True:
            if self._stopped:
                raise self._stopped
            response = self._send(url, data)
            status = response.status if response else None
            if response and 200 <= response.status < 300:
                self._failures = 0
                return response
            if status == 403:
                # The way a source says it has blocked this client.
                self._stopped = SourceStopped(self.source, status, "refused")
                raise self._stopped
            if status is not None and status != 429 and status < 500:
                if status == 404:
                    self._failures = 0
                raise FetchError(self.source, status)
            self._back_off(status, response.retry_after if response else None)
            failed += 1
            if failed == attempts and not self._stopped:
                if status == 429:
                    # A throttle concerns the source, never one resource.
                    self._stopped = SourceStopped(self.source, status, "throttled")
                    raise self._stopped
                raise FetchError(self.source, status)

    def _send(self, url: str, data: bytes | None) -> Response | None:
        wait = self._next_start - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._next_start = self._clock() + self._policy.interval
        try:
            headers = {"User-Agent": USER_AGENT}
            body = () if data is None else (data,)
            return self._transport(url, headers, self._policy.timeout, *body)
        except _BodyTooLarge:
            raise FetchError(self.source, 200, "body too large") from None
        except (OSError, http.client.HTTPException):
            # The exception is discarded: an incomplete read holds part of the body.
            return None

    def _back_off(self, status: int | None, retry_after: str | None) -> None:
        self._failures += 1
        text = (retry_after or "").strip()
        # A date or anything else unreadable counts as a pause too long to sit out.
        asked = float(text) if text.isdecimal() else float("inf") if text else 0.0
        if self._failures >= self._policy.max_failures or asked > self._policy.backoff_cap:
            self._stopped = SourceStopped(self.source, status, "stopped after repeated failures")
            return
        delay = min(self._policy.backoff * 2 ** (self._failures - 1), self._policy.backoff_cap)
        self._next_start = max(self._next_start, self._clock() + max(delay, asked))
