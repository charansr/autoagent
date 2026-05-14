from fastapi import FastAPI
from pydantic import BaseModel, Field


app = FastAPI()

class ListingPayload(BaseModel):
    title: str = Field(..., description="Full listing title, e.g. '2018 Honda Civic LX'")
    price: float = Field(..., gt=0, description="Asking price in USD")
    year: int = Field(..., ge=1900, le=2100, description="Model year")
    make: str = Field(..., description="Manufacturer, e.g. 'Honda'")
    model: str = Field(..., description="Model name, e.g. 'Civic'")
    mileage: int = Field(..., ge=0, description="Odometer reading in miles")
    description: str = Field(..., description="Full listing description text")

@app.post("/api/v1/analyze")
async def analyze_listing(listing: ListingPayload):
    return {
        "status": "ok",
        "received": {
            "title": listing.title,
            "price": listing.price,
            "year": listing.year,
            "make": listing.make,
            "model": listing.model,
            "mileage": listing.mileage,
        },
        "scores": {
            "deal_score": None,
            "risk_score": None,
            "true_monthly_cost": None,
        },
        "message": "Dummy response — scoring engine not yet implemented.",
    }