"""MPG from fueleconomy.gov and gas price from EIA, each degrading to a fixed estimate."""

import httpx

from app.clients.fuel import DEFAULT_GAS_PRICE, FuelClient, state_for_zip


def client(handler, key="k"):
    return FuelClient(
        eia_api_key=key, client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


async def test_mpg_is_looked_up_and_cached():
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.path.endswith("/menu/model"):
            return httpx.Response(
                200,
                json={
                    "menuItem": [
                        {"text": "Accord", "value": "Accord"},
                        {"text": "Civic 4Dr", "value": "Civic 4Dr"},
                    ]
                },
            )
        if req.url.path.endswith("/menu/options"):
            return httpx.Response(
                200, json={"menuItem": {"text": "Auto", "value": "7"}}
            )  # single item: not a list
        return httpx.Response(200, json={"comb08": "33"})

    c = client(handler)
    assert await c.mpg("Honda", "Civic", 2015) == 33.0
    assert await c.mpg("Honda", "Civic", 2015) == 33.0
    assert len(calls) == 3


async def test_mpg_falls_back_to_the_table_when_the_site_is_down():
    c = client(lambda r: httpx.Response(200, text="<html>Site Down for Maintenance</html>"))
    assert await c.mpg("Honda", "Civic", 2015) == 32.0  # table entry
    assert await c.mpg("Rare", "Thing", 2015) == 25.0  # default


async def test_gas_price_uses_the_state_series_and_falls_back():
    def handler(req):
        assert req.url.params["facets[duoarea][]"] == "SCA"
        return httpx.Response(200, json={"response": {"data": [{"value": "4.61"}]}})

    assert await client(handler).gas_price("94568") == 4.61
    assert await client(handler, key=None).gas_price("94568") == DEFAULT_GAS_PRICE
    assert await client(lambda r: httpx.Response(500)).gas_price("94568") == DEFAULT_GAS_PRICE


def test_zip_to_state():
    assert [state_for_zip(z) for z in ("94568", "10001", "75001", "98101", "59001", None, "x")] == [
        "CA",
        "NY",
        "TX",
        "WA",
        None,
        None,
        None,
    ]


async def test_fallback_mpg_ignores_case_and_a_failed_lookup_is_not_retried_for_a_while():
    from app.clients.fuel import fallback_mpg

    assert fallback_mpg("honda", "civic") == 32.0 == fallback_mpg("Honda", "Civic")
    assert fallback_mpg("Foo", "Bar") == 25.0
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503)

    c = client(handler)
    assert await c.mpg("honda", "civic", 2016) == 32.0
    n = len(calls)
    assert await c.mpg("honda", "civic", 2016) == 32.0
    assert len(calls) == n  # outage: no second wait on the timeout
