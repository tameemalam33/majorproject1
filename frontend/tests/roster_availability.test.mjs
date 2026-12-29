import test from "node:test";
import assert from "node:assert/strict";
import { currentRosterState } from "../src/features/organization/rosterAvailability.mjs";

test("roster state reflects approved leave and the current scheduled shift only", () => {
  const now = new Date("2026-12-29T05:00:00Z");
  const shifts = [
    { staff_id: 1, kind: "MORNING", date: "2026-12-29", end_date: "2026-12-29", start_time: "09:00", end_time: "12:00" },
    { staff_id: 2, kind: "OFF_DUTY", date: "2026-12-29", end_date: "2026-12-29", start_time: "09:00", end_time: "12:00" },
  ];
  assert.equal(currentRosterState(1, shifts, [], "Asia/Kolkata", now), "On scheduled shift");
  assert.equal(currentRosterState(2, shifts, [], "Asia/Kolkata", now), "Scheduled off duty");
  assert.equal(currentRosterState(1, shifts, [{ staff_id: 1, status: "APPROVED", date: "2026-12-29", end_date: "2026-12-29" }], "Asia/Kolkata", now), "On approved leave");
  assert.equal(currentRosterState(3, shifts, [], "Asia/Kolkata", now), "No active roster entry");
  assert.equal(currentRosterState(1, shifts, [], "invalid/timezone", now), "Roster status unavailable");
});
