import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { parseYmm } from "../src/scrapers/parse";
import { platformFor, scrapeListing } from "../src/scrapers";

function load(name: string): Document {
  return new DOMParser().parseFromString(readFileSync(`test/fixtures/${name}`, "utf8"), "text/html");
}

const CL = "https://www.craigslist.org/view/d/campbell-2013-toyota-camry-le-owner/266xLcSQXK1qnoUnSeUUxf?x=1#top";
const CARS = "https://www.cars.com/vehicledetail/c317a926-8e97-49bc-ad15-2de113ed6331/?sid=abc";

describe("parseYmm", () => {
  it.each([
    ["2013 toyota camry le", { year: 2013, make: "Toyota", model: "Camry" }],
    ["Used 2012 Toyota Camry XLE", { year: 2012, make: "Toyota", model: "Camry" }],
    ["2018 Honda CR-V EX", { year: 2018, make: "Honda", model: "CR-V" }],
    ["2016 Chevrolet Silverado 1500 LT", { year: 2016, make: "Chevrolet", model: "Silverado 1500" }],
    ["Certified 2020 Mercedes-Benz C300", { year: 2020, make: "Mercedes-Benz", model: "C300" }],
    ["2015 land rover discovery", { year: 2015, make: "Land Rover", model: "Discovery" }],
  ])("%s", (text, expected) => expect(parseYmm(text)).toEqual(expected));

  it("returns null when there is no year or no known make", () => {
    expect(parseYmm("Toyota Camry LE")).toBeNull();
    expect(parseYmm("2013 sweet ride")).toBeNull();
  });
});

describe("platformFor", () => {
  it("recognises both Craigslist URL shapes and Cars.com", () => {
    expect(platformFor(new URL(CL))).toBe("craigslist");
    expect(platformFor(new URL("https://sfbay.craigslist.org/sfc/cto/d/some-car/7777777777.html"))).toBe("craigslist");
    expect(platformFor(new URL(CARS))).toBe("cars_com");
    expect(platformFor(new URL("https://www.cars.com/shopping/results/"))).toBeNull();
  });
});

describe("craigslist scraper", () => {
  it("reads a full listing and strips query/hash from the url", () => {
    const r = scrapeListing(load("craigslist-camry-2013.html"), new URL(CL));
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.listing).toMatchObject({
      url: "https://www.craigslist.org/view/d/campbell-2013-toyota-camry-le-owner/266xLcSQXK1qnoUnSeUUxf",
      platform: "craigslist",
      price: 9500,
      year: 2013,
      make: "Toyota",
      model: "Camry",
      mileage: 122000,
    });
    expect(r.listing.description).toContain("leather seats");
    expect(r.listing.description).toContain("VIN: 4T4BF1FK9DR336316");
    expect(r.listing.description).not.toContain("QR Code");
    expect(r.listing.days_on_market).toBeGreaterThanOrEqual(0);
  });

  it("works without a VIN attribute", () => {
    const r = scrapeListing(load("craigslist-camry-2007.html"), new URL(CL));
    expect(r.ok && r.listing.mileage).toBe(158635);
    expect(r.ok && r.listing.description).not.toContain("VIN:");
  });

  it("takes year/make/model from the structured attrs when the title has no year", () => {
    const r = scrapeListing(load("craigslist-camry-no-year-in-title.html"), new URL(CL));
    expect(r.ok && r.listing).toMatchObject({ year: 2006, make: "Toyota", model: "Camry", price: 4500 });
  });
});

describe("cars.com scraper", () => {
  it.each([
    ["cars-camry-2012.html", 12885, 123132, 2012, "VIN: 4T4BF1FK7CR220224"],
    ["cars-camry-2022.html", 25283, 22025, 2022, "VIN: 4T1G11AK8NU684325"],
    ["cars-camry-2017.html", 18489, 52272, 2017, "VIN: 4T1BF1FK3HU449338"],
  ])("%s", (file, price, mileage, year, vin) => {
    const r = scrapeListing(load(file), new URL(CARS));
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.listing).toMatchObject({
      url: "https://www.cars.com/vehicledetail/c317a926-8e97-49bc-ad15-2de113ed6331/",
      platform: "cars_com",
      price,
      mileage,
      year,
      make: "Toyota",
      model: "Camry",
    });
    expect(r.listing.description).toContain(vin);
    expect(r.listing.description).toContain("Accidents:");
  });
});

describe("unreadable pages", () => {
  it("reports why instead of throwing", () => {
    const r = scrapeListing(load("unreadable.html"), new URL(CL));
    expect(r).toEqual({ ok: false, reason: expect.stringContaining("price") });
  });
});
