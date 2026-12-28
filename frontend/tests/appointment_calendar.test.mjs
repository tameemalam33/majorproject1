import test from "node:test";
import assert from "node:assert/strict";
import { appointmentCalendarFile } from "../src/features/appointments/appointmentCalendar.mjs";

test("calendar export converts facility offsets to UTC and contains no patient details", () => {
  const file = appointmentCalendarFile(17, "2026-03-02T09:00:00+05:30", "2026-03-02T09:30:00+05:30");
  assert.match(file, /DTSTART:20260302T033000Z/);
  assert.match(file, /DTEND:20260302T040000Z/);
  assert.match(file, /SUMMARY:Mediqo appointment/);
  assert.doesNotMatch(file, /patient|diagnos|phone|doctor/i);
});

test("calendar export rejects invalid and non-positive appointment intervals", () => {
  assert.throws(() => appointmentCalendarFile(0, "2026-01-01T09:00:00Z", "2026-01-01T10:00:00Z"));
  assert.throws(() => appointmentCalendarFile(1, "not-a-date", "2026-01-01T10:00:00Z"));
  assert.throws(() => appointmentCalendarFile(1, "2026-01-01T10:00:00Z", "2026-01-01T09:00:00Z"));
});
