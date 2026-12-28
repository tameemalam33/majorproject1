# Scheduling integrity

Appointment booking, slot changes, roster updates and leave approval acquire the affected staff account lock before checking commitments. Appointment changes also lock the patient account and the appointment row. The account locks use a stable primary key order. Day and week rosters use the facility's time zone. Staff shift and leave intervals retain their UTC instants and the time zone used at creation.

An on-duty shift can contain consultations at its own facility. Another facility's shift, off-duty periods and approved leave block appointments. Shift assignment and leave approval check active appointments and staff commitments across facilities. Changing a handover does not change an interval. Handover text is for operational use and is visible to the assignee and facility administrators. Staff availability displays approved leave intervals while withholding private reasons from colleagues. The shared interval and account-lock services provide an entry point for future reservations that need travel buffers.

The Django admin appointment page allows inspection. The platform operator's **Cancel selected upcoming appointment reservations** action uses the same cancellation service as patient and doctor workflows with participant locks, consultation safeguards, audit events and notifications. The action applies to up to 50 reservations per selection. The appointment form does not expose write operations.

## PostgreSQL exclusion-constraint evaluation

The PostgreSQL 17.12 scratch cluster accepted a transaction-scoped trial of `btree_gist` and two partial GiST exclusion constraints using `tstzrange(start_at, end_at, '[)')`. The probe rejected conflicting active intervals for the same doctor and for the same patient. Adjacent intervals and cancelled reservations were accepted. The transaction was rolled back.

The migration retains the application locks and existing database constraints. A complete exclusion constraint must account for records created before UTC interval columns were introduced. An exclusion limited to the UTC columns would leave legacy and mixed overlaps outside its scope. The aggregate preflight checks all active reservations and reports canonical-only overlaps separately, with no record identifiers.

```sh
python manage.py check_appointment_overlaps --require-clean
```

Use the preflight on an authorized copy before enabling an exclusion constraint across all appointments. A legacy and canonical overlap seeded on PostgreSQL was detected and left unchanged. The live dataset and extension-install permissions remain unverified. Any existing conflicts require explicit review. Privileged raw database writes and other code paths that bypass the scheduling service can still create overlapping intervals. The current unique and check constraints continue to protect exact duplicate starts and invalid interval shapes.

Home Care proposals, confirmations and replacements use the same ordered patient and professional account locks as clinic bookings and roster changes. The reservation covers the configured travel buffer on each side of the visit. The managed appointment created for clinical documentation is excluded from scheduling conflict queries because the Home Care assignment already reserves the interval.

`check_appointment_overlaps` takes a read-only repeatable-read snapshot. It reports legacy appointments without UTC instants separately and evaluates their timezone-aware wall-clock intervals. It counts appointment overlap pairs for the doctor and patient, then checks active Home Care assignment holds, patient visit intervals, shifts, off-duty intervals, and approved leave. A same-facility on-duty shift intentionally contains a visit. Results contain only aggregate counts and conflict classes, with no patient or reservation identifiers. The command never repairs data. Review any conflicts on an authorized copy before considering stricter constraints.

PostgreSQL exclusion constraints can guard intervals in a single relation. They cannot enforce an overlap between appointment rows and Home Care assignment rows, or compare either relation with shift or approved-leave rows. Conditional Home Care holds and assignment expiry also depend on state in related rows. Existing database constraints and the application account-lock protocol therefore remain necessary. Privileged direct database writes can bypass cross-table locks. Do not describe same-user scheduling as database-proof against privileged writes unless all reservation types have moved to one database-enforced reservation relation.
