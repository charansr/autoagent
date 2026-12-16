"""NHTSA failures stay graceful but are no longer silent. Fake transport, no network."""

import logging

import httpx

from app.clients.nhtsa import NHTSAClient


def failing_client() -> NHTSAClient:
    c = NHTSAClient()
    c._client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(500, text="secret-body"))
    )
    return c


async def test_failures_degrade_and_log_a_warning_with_type_only(caplog):
    c = failing_client()
    with caplog.at_level(logging.WARNING):
        assert await c.get_complaint_count("Honda", "Civic", 2015) is None
        assert (await c.get_recalls("Honda", "Civic", 2015)).data_available is False
        assert (await c.decode_vin("1HGCM82633A004352")).decoded is False
        assert await c.get_complaints("Honda", "Civic", 2015) == []
    assert caplog.text.count("HTTPStatusError") == 4 and "secret-body" not in caplog.text
