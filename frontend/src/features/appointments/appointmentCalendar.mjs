function utcStamp(value) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) throw new Error("Appointment time is unavailable.");
  return date.toISOString().replaceAll("-", "").replaceAll(":", "").replace(/\.\d{3}Z$/, "Z");
}

export function appointmentCalendarFile(appointmentId, start, end) {
  if (!Number.isSafeInteger(Number(appointmentId)) || Number(appointmentId) < 1) {
    throw new Error("Appointment reference is unavailable.");
  }
  if (Date.parse(end) <= Date.parse(start)) throw new Error("Appointment time is unavailable.");
  const stamp = utcStamp(new Date().toISOString());
  return [
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Mediqo//Appointment//EN", "CALSCALE:GREGORIAN",
    "BEGIN:VEVENT", `UID:appointment-${appointmentId}@mediqo.local`, `DTSTAMP:${stamp}`,
    `DTSTART:${utcStamp(start)}`, `DTEND:${utcStamp(end)}`, "SUMMARY:Mediqo appointment",
    "END:VEVENT", "END:VCALENDAR", "",
  ].join("\r\n");
}
