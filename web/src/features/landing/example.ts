import type { Schemas } from "@autoagent/shared/types";

/** The sample sticker on the home page. An invented car; the cost lines are what
 *  scoring/cost.py returns for it (1,000 miles a month, age 25-34, $9,400). */
export const EXAMPLE: Schemas["ListingResponse"] = {
  id: "example", platform: "craigslist", title: "2015 Honda Civic LX", price: 9400, year: 2015,
  make: "Honda", model: "Civic", mileage: 86500, description: "", status: null, url: null, saved: false,
  scores: { deal_score: 78, risk_score: 83, monthly_cost: 490.61 },
  score_components: { cost: { loan_payment: 173.57, fuel_cost: 109.38, insurance_monthly: 143.0, maintenance_monthly: 33.33, depreciation_monthly: 31.33 }, inputs: { vin_decoded: true } },
  explanation: null,
}; // fmt: skip
