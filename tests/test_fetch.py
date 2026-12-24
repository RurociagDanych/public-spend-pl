import http.client
import io
import urllib.error
import urllib.request
from itertools import pairwise

import pytest

from public_spend import fetch
from public_spend.fetch import (
    POLICIES,
    USER_AGENT,
    Client,
    FetchError,
    Response,
    SourceStopped,
    urllib_transport,
)
from public_spend.privacy import Source

URL = "https://example.test/notice"


class Fake:
    """A clock and a transport that answers from a list and notes when each request began."""

    def __init__(self, *answers):
        self.now = 100.0
        self.answers = list(answers)
        self.starts = []
        self.requests = []

    def sleep(self, seconds):
        self.now += seconds

    def send(self, url, headers, timeout):
        self.starts.append(self.now)
        self.requests.append((url, headers, timeout))
        answer = self.answers.pop(0) if self.answers else Response(200, b"ok")
        if isinstance(answer, Exception):
            raise answer
        return answer

    def client(self, source=Source.BZP):
        return Client(source, transport=self.send, clock=lambda: self.now, sleep=self.sleep)

    def gaps(self):
        return [later - earlier for earlier, later in pairwise(self.starts)]


@pytest.mark.parametrize("source", list(Source))
def test_pace_holds(source):
    fake = Fake()
    client = fake.client(source)
    for _ in range(4):
        client.get(URL)
    assert fake.gaps() == [POLICIES[source].interval] * 3


def test_time_spent_elsewhere_counts_towards_the_pace():
    fake = Fake()
    client = fake.client()
    client.get(URL)
    fake.sleep(10)
    client.get(URL)
    assert fake.gaps() == [10]


def test_request_has_project_agent_timeout_and_params():
    fake = Fake()
    assert fake.client().get(URL, {"a": "1 2"}) == b"ok"
    url, headers, timeout = fake.requests[0]
    assert url == URL + "?a=1+2"
    assert headers == {"User-Agent": USER_AGENT}
    assert USER_AGENT.startswith("public-spend-pl/")
    assert timeout == POLICIES[Source.BZP].timeout


def test_post_sends_json_and_is_retried():
    sent = []

    def send(url, headers, timeout, data=None):
        sent.append(data)
        return Response(500) if len(sent) == 1 else Response(200, b"found")

    client = Client(Source.TED, transport=send, sleep=lambda seconds: None)
    assert client.post(URL, {"page": 1}) == b"found"
    assert sent == [b'{"page": 1}'] * 2


def test_retries_with_growing_backoff():
    fake = Fake(Response(429), Response(503), TimeoutError(), Response(200, b"done"))
    assert fake.client().get(URL) == b"done"
    assert fake.gaps() == [5, 10, 20]


def test_retry_after_is_honoured():
    fake = Fake(Response(429, retry_after="90"))
    fake.client().get(URL)
    assert fake.gaps() == [90]


@pytest.mark.parametrize(
    "answers",
    [
        [Response(500)] * 5,
        [Response(429, retry_after="86400")],
        [Response(429, retry_after="Wed, 23 Dec 2026 12:00:00 GMT")],
        [Response(403)],
    ],
)
def test_stops_and_sends_nothing_more(answers):
    fake = Fake(*answers)
    client = fake.client()
    for _ in range(2):
        with pytest.raises(SourceStopped):
            client.get(URL)
    assert len(fake.requests) == len(answers)


def test_an_isolated_request_that_fails_leaves_the_client_working():
    fake = Fake(*[Response(500)] * 4, Response(200), *[Response(429)] * 4)
    client = fake.client()
    with pytest.raises(FetchError) as caught:
        client.get(URL, isolated=True)
    assert not isinstance(caught.value, SourceStopped)
    client.get(URL)
    # A throttle is never about one resource.
    with pytest.raises(SourceStopped):
        client.get(URL, isolated=True)


def test_failures_count_across_requests_until_a_success():
    fake = Fake(*[Response(500)] * 4, Response(200), *[Response(500)] * 4)
    client = fake.client()
    client.get(URL)
    client.get(URL)
    assert len(fake.requests) == 10


@pytest.mark.parametrize("status", [302, 400, 404])
def test_other_statuses_fail_at_once_without_url_or_body(status):
    fake = Fake(Response(status, b"Osoba Testowa"))
    with pytest.raises(FetchError) as caught:
        fake.client().get(URL, {"q": "Osoba"})
    assert caught.value.status == status
    assert str(caught.value) == f"bzp: request failed (HTTP {status})"
    assert len(fake.requests) == 1


def test_real_transport_follows_no_redirect():
    handlers = fetch._OPENER.handlers
    redirectors = [h for h in handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert [h.redirect_request(None, None, 302, "", {}, URL) for h in redirectors] == [None]


def test_real_transport_maps_an_error_status_without_reading_its_body(monkeypatch):
    def refuse(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 429, "slow", {"Retry-After": "7"}, None)

    monkeypatch.setattr(fetch._OPENER, "open", refuse)
    assert urllib_transport(URL, {}, 1.0) == Response(429, retry_after="7")


def answering(monkeypatch, raw):
    """Make the real transport read ``raw`` as the server's answer."""

    class Socket:
        def makefile(self, mode):
            return io.BytesIO(raw)

    def open_(request, timeout=None):
        response = http.client.HTTPResponse(Socket())
        response.begin()
        return response

    monkeypatch.setattr(fetch._OPENER, "open", open_)


def test_body_over_the_cap_is_refused_and_not_retried(monkeypatch):
    monkeypatch.setattr(fetch, "MAX_BODY_BYTES", 4)
    answering(monkeypatch, b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nfour")
    assert urllib_transport(URL, {}, 1.0).body == b"four"
    answering(monkeypatch, b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nfive!")
    sent = []

    def send(*args):
        sent.append(args)
        return urllib_transport(*args)

    with pytest.raises(FetchError, match="body too large"):
        Client(Source.EU_FUNDS, transport=send).get(URL)
    assert len(sent) == 1


def test_cut_off_body_is_not_taken_as_complete(monkeypatch):
    answering(monkeypatch, b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nhalf")
    with pytest.raises(http.client.IncompleteRead):
        urllib_transport(URL, {}, 1.0)


def test_user_agent_uses_package_version_matching_pyproject():
    import tomllib
    from pathlib import Path

    import public_spend

    pyproject = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    expected = pyproject["project"]["version"]
    assert public_spend.__version__ == expected
    assert USER_AGENT == f"public-spend-pl/{expected}"
    assert not USER_AGENT.endswith("/0")
