type RosterShift = { staff_id: number; kind: string; date: string; end_date: string; start_time: string; end_time: string };
type RosterLeave = { staff_id: number; status: string; date: string; end_date: string };
export function currentRosterState(staffId: number, shifts: RosterShift[], leave: RosterLeave[], timezone: string, now?: Date): string;
export function rosterLocalDate(timezone: string, now?: Date): string;
