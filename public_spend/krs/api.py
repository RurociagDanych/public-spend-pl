"""Requests to the open KRS API, register of entrepreneurs only.

``OdpisAktualny`` answers 200 with an extract, 204 with nothing and 404 for a number that the
register does not hold. The bulletin of a day lists the changed numbers, without leading zeros.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import date

from public_spend.fetch import Client, FetchError, Response, SourceStopped, Transport
from public_spend.fetch import urllib_transport as _urllib_transport
from public_spend.privacy import Source

BASE_URL = "https://api-krs.ms.gov.pl/api"
EARLIEST_BULLETIN = date(2021, 12, 9)
_ATTEMPTS = 2
_REFUSALS = (403, 429)


class Throttled(Exception):
    """The service throttled or blocked a request. The run ends at once."""

    def __init__(self, status: int):
        super().__init__(f"krs: stopped, the service throttled or blocked (HTTP {status})")


class Register:
    """The KRS API behind the paced client. ``requests`` counts every attempt."""

    def __init__(
        self,
        *,
        transport: Transport = _urllib_transport,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.requests = 0
        self.clock = clock
        self._transport = transport
        self._client = Client(Source.KRS, transport=self._send, clock=clock, sleep=sleep)

    def _send(self, url: str, headers: Mapping[str, str], timeout: float) -> Response:
        self.requests += 1
        response = self._transport(url, headers, timeout)
        if response.status in _REFUSALS:
            raise Throttled(response.status)
        return response

    def extract(self, krs: str) -> tuple[str, bytes]:
        """Return how the request ended (found, empty, not_found, error) and the extract.

        Raises ``Throttled`` or ``SourceStopped`` when the run must not go on.
        """
        url = f"{BASE_URL}/krs/OdpisAktualny/{krs}"
        try:
            answer = self._client.fetch(url, {"rejestr": "P", "format": "json"}, attempts=_ATTEMPTS)
        except SourceStopped:
            raise
        except FetchError as error:
            return ("not_found" if error.status == 404 else "error"), b""
        return ("empty", b"") if answer.status == 204 else ("found", answer.body)

    def bulletin(self, day: date) -> bytes | None:
        """Return the bulletin of ``day``, or None when the service has none for it.

        A day that fails does not count towards stopping the client; 403 and 429 still stop.
        """
        try:
            url = f"{BASE_URL}/Krs/Biuletyn/{day.isoformat()}"
            return self._client.fetch(url, attempts=_ATTEMPTS, isolated=True).body
        except FetchError as error:
            if error.status == 404 and not isinstance(error, SourceStopped):
                return None
            raise
