# Home Care worker

Run `python manage.py process_home_care_recurrences` from the backend using the application’s PostgreSQL settings. Schedule it once per minute alongside the patient reminder worker after the Home Care migration has been applied. The command reports aggregate counts for expired holds, generated requests, reminded visits and closed plans.

Use `--batch-size` and `--max-batches` to bound processing. The defaults are 75 rows per operation and at most 10 passes. A database failure leaves each uncommitted operation available for the next run. Completed events remain committed. Monitor the time of the last successful run and alert on repeated failures.

A recurring plan starts with an explicit proposal from the source visit’s assessing doctor. The patient confirms the version with its service estimate and preferred times. The assessment limits the last treatment date. The plan retains its time zone and rejects skipped or ambiguous local times at creation.

The worker considers preferred visits up to seven days ahead and checks the current care authorization, membership, coverage, price and availability. A temporary blocker is checked again within an hour. A preferred time that elapses without generation is recorded as missed. An occurrence and its created visit commit together, so overlapping worker runs produce one request for each preferred time. Generated requests use the same professional acceptance and patient confirmation path as other visits. Medication-dependent requests require a fresh assessment and a distinct clinician-authorized order.

Pause and cancellation stop future generation. Existing generated requests and confirmed appointments remain visible and can be cancelled through the visit workflow. A paused plan can resume once its authorization, pricing and remaining preferred dates pass validation. An elapsed plan completes after its generated visits reach terminal states.

Provisional assignments lapse at their expiry. The reminder pass sends one event per confirmed assignment to the patient and the currently eligible assigned professional in the 24 hours before the visit. Assignments at an elapsed time receive no catch-up alert.
