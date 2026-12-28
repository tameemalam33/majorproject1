import test from "node:test";
import assert from "node:assert/strict";
import { discoveryMatches, discoveryScore } from "../src/features/public/discoverySearch.mjs";

test("discovery search handles local Hyderabad spellings and spacing variants", () => {
  assert.equal(discoveryMatches("Ameerpet, Hyderabad", "ammeerpet"), true);
  assert.equal(discoveryMatches("Yellareddyguda", "Yellareddy Guda"), true);
  assert.equal(discoveryMatches("SR Nagar, Hyderabad", "S R Nager"), true);
  assert.equal(discoveryMatches("Madhura Nagar", "Madhura Nager"), true);
});

test("discovery search is accent tolerant and ranks exact matches above spelling edits", () => {
  assert.equal(discoveryMatches("Sāgar Clinic", "sagar"), true);
  assert.ok(discoveryScore("Ameerpet Clinic", "Ameerpet") > discoveryScore("Ameerpet Clinic", "Ameerpett"));
  assert.equal(discoveryMatches("Cardiology", "zoology"), false);
});
