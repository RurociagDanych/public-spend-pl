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
