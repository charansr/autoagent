"""Runs an Apify scraper and returns its items. Every run has a hard item and dollar cap."""

import httpx

RUN_TIMEOUT_S = 240


class ApifyClient:
    def __init__(
        self,
        token: str,
        actors: dict[str, str],
        max_items: int,
        max_charge_usd: float,
        client: httpx.AsyncClient | None = None,
        base_url: str = "https://api.apify.com",
    ):
        self._base = base_url
        self._token, self._actors = token, actors
        self._max_items, self._max_charge = max_items, max_charge_usd
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(RUN_TIMEOUT_S + 30))

    async def close(self) -> None:
        await self._client.aclose()

    async def search(self, platform: str, url: str) -> list[dict]:
        actor = self._actors[platform].replace("/", "~")
        response = await self._client.post(
            f"{self._base}/v2/acts/{actor}/run-sync-get-dataset-items",
            # The token goes in a header: URLs end up in logs.
            headers={"Authorization": f"Bearer {self._token}"},
            params={
                "maxItems": self._max_items,
                "maxTotalChargeUsd": self._max_charge,
                "timeout": RUN_TIMEOUT_S,
            },
            json={
                "startUrls": [{"url": url}],
                "maxItems": self._max_items,
                "maxPagesPerSearch": 1,
                "scrapeItemDetails": True,  # description, mileage and VIN are on the posting
            },
        )
        response.raise_for_status()
        return response.json()
