export function currentRosterState(staffId, shifts, leave, timezone, now = new Date()) {
  if (!timezone || !Number.isFinite(now.getTime())) return "Roster status unavailable";
  let parts;
  try {
    parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
      timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(now).filter(item => item.type !== "literal").map(item => [item.type, item.value]));
  } catch { return "Roster status unavailable"; }
  const day = `${parts.year}-${parts.month}-${parts.day}`;
  const stamp = `${day}T${parts.hour}:${parts.minute}`;
  if (leave.some(item => item.staff_id === staffId && item.status === "APPROVED" && item.date <= day && item.end_date >= day)) {
    return "On approved leave";
  }
  const active = shifts.find(item => item.staff_id === staffId
    && `${item.date}T${item.start_time}` <= stamp && `${item.end_date}T${item.end_time}` > stamp);
  if (!active) return "No active roster entry";
  return active.kind === "OFF_DUTY" ? "Scheduled off duty" : "On scheduled shift";
}

export function rosterLocalDate(timezone, now = new Date()) {
  try { return new Intl.DateTimeFormat("en-CA", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" }).format(now); }
  catch { return ""; }
}
