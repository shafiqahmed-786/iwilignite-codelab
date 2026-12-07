"""Trusted harness client for Task 3.

Runs in the trusted pytest process. The candidate FastAPI app runs in
its own candidate process serving HTTP over a Unix-domain socket; it is
NEVER imported here. Assertions run on real HTTP responses.
"""
import os
import time

import httpx
import pytest


def _make_client():
    uds = os.environ["CODELAB_CANDIDATE_UDS"]
    transport = httpx.HTTPTransport(uds=uds)
    return httpx.Client(transport=transport, base_url="http://candidate",
                        timeout=10)


@pytest.fixture(scope="session")
def _candidate():
    client = _make_client()
    # Wait for the candidate server to accept connections.
    deadline = time.monotonic() + 10
    while True:
        try:
            client.get("/")
            break
        except httpx.TransportError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)
    yield client
    client.close()


@pytest.fixture()
def client(_candidate):
    # Fresh database per test, via the test-runtime reset route.
    r = _candidate.post("/__codelab/reset__")
    assert r.status_code == 200, r.text
    return _candidate


def fresh_client():
    """A brand-new HTTP client to the same candidate server."""
    return _make_client()
