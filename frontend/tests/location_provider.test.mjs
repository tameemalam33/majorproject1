import test from "node:test";
import assert from "node:assert/strict";
import { requestAddressSuggestions } from "../src/features/public/locationProvider.mjs";

test("location suggestions stay manual when the optional provider is not configured", async () => {
  let calls = 0;
  const rows = await requestAddressSuggestions("Ameerpet", "", async () => { calls += 1; });
  assert.deepEqual(rows, []);
  assert.equal(calls, 0);
});

test("Geoapify adapter requests India results and returns only safe place fields", async () => {
  let requested;
  const rows = await requestAddressSuggestions("Ameerpet", "test-key", async (url, options) => {
    requested = { url, options };
    return { ok: true, json: async () => ({ features: [{
      properties: { formatted: "Ameerpet, Hyderabad, India", city: "Hyderabad", suburb: "Ameerpet", state: "Telangana", postcode: "500016" },
      geometry: { coordinates: [78.4483, 17.4375] },
    }, { properties: { formatted: "Invalid", city: "Hyderabad" } }] }) };
  });
  assert.match(requested.url, /filter=countrycode%3Ain/);
  assert.equal(requested.options.credentials, "omit");
  assert.equal(requested.options.cache, "no-store");
  assert.deepEqual(rows, [{ label: "Ameerpet, Hyderabad, India", locality: "Ameerpet", city: "Hyderabad", state: "Telangana",
    postalCode: "500016", longitude: 78.4483, latitude: 17.4375 }]);
});

test("provider failures stay explicit for manual fallback", async () => {
  await assert.rejects(() => requestAddressSuggestions("SR Nagar", "test-key", async () => ({ ok: false })),
    /Address suggestions are unavailable/);
});
