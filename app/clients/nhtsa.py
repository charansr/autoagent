import logging
import time
from dataclasses import dataclass, field

import httpx

logger = logging.getLogger(__name__)

# Base URLs for the two separate NHTSA APIs.
# vPIC (Vehicle Product Information Catalog) handles VIN decoding.
# The complaints and recalls endpoints are on a different subdomain.
VPIC_BASE = "https://vpic.nhtsa.dot.gov/api/vehicles"
NHTSA_BASE = "https://api.nhtsa.gov"

# 5-second timeout applied to every request.
# httpx.Timeout lets you set separate limits for connection vs. read.
# Using a single float sets both to the same value.
# If NHTSA doesn't respond within 5 seconds, httpx raises
# httpx.TimeoutException — we catch that and return degraded data.
TIMEOUT = httpx.Timeout(5.0)


@dataclass
class VehicleSpecs:
    vin: str
    year: int | None
    make: str | None
    model: str | None
    trim: str | None
    engine: str | None
    transmission: str | None
    vehicle_class: str | None  # e.g. "Passenger Car", "Truck" — used by insurance estimate
    decoded: bool = True  # False when VIN decode failed or timed out


@dataclass
class Complaint:
    component: str | None
    summary: str  # free-text narrative — fed into RAG corpus
    mileage: int | None


@dataclass
class VinReport:
    vin_or_ymm: str  # VIN if available, else "make/model/year"
    recalls: list[dict] = field(default_factory=list)
    complaints: list[Complaint] = field(default_factory=list)
    open_recall_count: int = 0
    closed_recall_count: int = 0
    complaint_count: int = 0
    data_available: bool = True  # False when NHTSA timed out or returned nothing


class NHTSAClient:
    # The client is instantiated once and reused across requests.
    # httpx.AsyncClient maintains a connection pool internally —
    # reusing it avoids the overhead of a new TCP handshake per call.
    # It's stored on app.state (wired up in main.py lifespan) so the
    # same instance is shared across all requests in a worker.

    def __init__(self):
        # The client is created without entering async context here.
        # It gets properly opened/closed in the lifespan event in main.py.
        self._client = httpx.AsyncClient(timeout=TIMEOUT)
        self._count_cache: dict[tuple, tuple[float, int]] = {}

    async def get_complaint_count(self, make: str, model: str, year: int) -> int | None:
        """Number of NHTSA complaints for a make/model/year, or None if NHTSA failed (a failure
        must not read as "zero complaints"). Cached 24h: the neighbour-year baseline asks for the
        same counts again and again."""
        key = (make.lower(), model.lower(), year)
        hit = self._count_cache.get(key)
        if hit and time.monotonic() - hit[0] < 86_400:
            return hit[1]
        try:
            response = await self._client.get(
                f"{NHTSA_BASE}/complaints/complaintsByVehicle",
                params={"make": make, "model": model, "modelYear": year},
            )
            response.raise_for_status()
            count = len(response.json().get("results", []))
        except Exception as e:
            logger.warning("NHTSA complaint count failed (%s)", type(e).__name__)
            return None
        self._count_cache[key] = (time.monotonic(), count)
        return count

    async def close(self):
        await self._client.aclose()

    async def decode_vin(self, vin: str) -> VehicleSpecs:
        # vPIC returns a flat list of {"Variable": "...", "Value": "..."}
        # dicts. We pull out only the fields AutoAgent needs.
        url = f"{VPIC_BASE}/DecodeVin/{vin}?format=json"
        try:
            response = await self._client.get(url)
            response.raise_for_status()
            results = response.json().get("Results", [])

            # Build a lookup dict from the flat list so we can access
            # fields by name instead of iterating every time.
            decoded = {r["Variable"]: r["Value"] for r in results}

            def _int(val):
                try:
                    return int(val)
                except (TypeError, ValueError):
                    return None

            return VehicleSpecs(
                vin=vin,
                year=_int(decoded.get("Model Year")),
                make=decoded.get("Make") or None,
                model=decoded.get("Model") or None,
                trim=decoded.get("Trim") or None,
                # Engine Displacement (L) gives a human-readable engine string
                engine=decoded.get("Displacement (L)") or None,
                transmission=decoded.get("Transmission Style") or None,
                # Body Class maps to vehicle_class used in insurance lookup table
                vehicle_class=decoded.get("Body Class") or None,
            )

        except Exception as e:  # graceful by design; log the type only
            logger.warning("NHTSA VIN decode failed (%s)", type(e).__name__)
            # Return a degraded object rather than crashing.
            # The scoring engine checks decoded=False and marks
            # the score "estimated (no VIN data)".
            return VehicleSpecs(
                vin=vin,
                year=None,
                make=None,
                model=None,
                trim=None,
                engine=None,
                transmission=None,
                vehicle_class=None,
                decoded=False,
            )

    async def get_complaints(self, make: str, model: str, year: int) -> list[Complaint]:
        # NHTSA complaints API returns all owner-filed complaints for a YMM.
        # Each complaint has a component category (e.g. "ENGINE") and a
        # free-text summary written by the owner — that summary is what
        # gets chunked and embedded into the RAG corpus in Phase 3.
        url = f"{NHTSA_BASE}/complaints/complaintsByVehicle"
        try:
            response = await self._client.get(
                url,
                params={"make": make, "model": model, "modelYear": year},
            )
            response.raise_for_status()
            results = response.json().get("results", [])

            return [
                Complaint(
                    component=r.get("components"),
                    summary=r.get("summary", ""),
                    mileage=r.get("mileage"),
                )
                for r in results
            ]

        except Exception as e:  # graceful by design; log the type only
            logger.warning("NHTSA complaints failed (%s)", type(e).__name__)
            # Empty list = no complaint data available.
            # The Risk Score complaint sub-score will be excluded and
            # its weight redistributed to the remaining sub-scores.
            return []

    async def get_recalls(self, make: str, model: str, year: int) -> VinReport:
        # NHTSA recalls API returns all recall notices for a YMM.
        # Each recall has a "Completed" field: True = closed (fixed),
        # False = open (still active). The Risk Score formula uses:
        #   open recalls  → each costs 15 points
        #   closed recalls → each adds 2 points (capped at 100)
        url = f"{NHTSA_BASE}/recalls/recallsByVehicle"
        try:
            response = await self._client.get(
                url,
                params={"make": make, "model": model, "modelYear": year},
            )
            response.raise_for_status()
            results = response.json().get("results", [])

            open_count = sum(1 for r in results if not r.get("Completed", True))
            closed_count = sum(1 for r in results if r.get("Completed", False))

            return VinReport(
                vin_or_ymm=f"{make}/{model}/{year}",
                recalls=results,
                open_recall_count=open_count,
                closed_recall_count=closed_count,
                data_available=True,
            )

        except Exception as e:  # graceful by design; log the type only
            logger.warning("NHTSA recalls failed (%s)", type(e).__name__)
            return VinReport(
                vin_or_ymm=f"{make}/{model}/{year}",
                data_available=False,
            )
