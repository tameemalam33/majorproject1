# Sprint 5B — Product Experience, Accuracy & Usability

Updated 2026-12-28. This report preserves Sprint 1–5 workspace changes. Sprint 6 has not started. No live provider settings or live migrations were changed in this continuation.

## Improvement checklist (43 items)

| # | Improvement | Status | Evidence / limit |
|---:|---|---|---|
| 1 | Address autocomplete with manual fallback | Partial | Replaceable Geoapify adapter and debounced, abortable suggestions are implemented. Manual entry works without a key; suggestions were provider-mocked only. |
| 2 | Current location, nearby facilities, maps and directions | Partial | Explicit browser permission sorts public providers by computed straight-line distance when coordinates exist. No map, pin selection, driving directions or travel-distance provider is configured. |
| 3 | Spelling-tolerant search across discovery | Partial | Accent, spacing and bounded edit matching covers doctor/facility discovery and the requested Hyderabad locality variations. Backend public APIs remain unpaginated; service search uses its existing paginated flow. |
| 4 | Eligible genuine doctor ratings and confidence ranking | Implemented | Completed-appointment feedback aggregates expose mean/count and a confidence score; private feedback text is not exposed. Backend tests passed. |
| 5 | Smart filters for all requested dimensions | Partial | Specialty, location, rating, fee, hospital affiliation and facility type exist. Distance filtering and a discovery availability/experience filter are absent; actual booking slots remain server validated. |
| 6 | Individual removal and clear-all filters | Implemented | Active filter chips and clear-all navigation preserve shareable URL filters. |
| 7 | Actual next-available appointment | Partial | Existing booking flow retrieves and revalidates real slots. Discovery cards do not calculate/display a next slot. |
| 8 | Approved verification badges | Existing/verified | Public endpoints and badges use approved verification state. |
| 9 | Low-cost mapping provider review and privacy boundary | Partial | Provider comparison and configuration guidance are in `LOCATION_PROVIDER.md`. No key configured; locality coverage and production licensing/limits are not operationally verified. Public Nominatim is not used for autocomplete. |
| 10 | Persistent visible light/dark switch | Implemented | Workspace topbar and public theme controls persist preference; synthetic six-role browser checks passed in both themes. |
| 11 | Sticky responsive header | Existing/verified | Public header and mobile drawer covered by browser suite. |
| 12 | Collapsible desktop workspace sidebar | Existing/verified | Workspace UI suite passed across all six synthetic roles. |
| 13 | Useful breadcrumb navigation | Existing/verified | Public and workspace route structures retain breadcrumbs. |
| 14 | Layout-matched skeleton loading | Existing | Shared loading states are in place. |
| 15 | Accessible toast and status feedback | Existing/verified | Shared action/status patterns and axe checks passed in covered browser routes. |
| 16 | Back-to-top on long pages | Not implemented | No back-to-top control was added. |
| 17 | Consistent controls, labels, icons and tooltips | Partial | Shared design controls and icons are reused; a full tooltip and all-screen consistency pass remains. |
| 18 | Mobile-friendly tables | Existing/partial | Responsive workspace checks show no overflow at selected routes; every table in every role was not exercised. |
| 19 | Keyboard, focus, reduced-motion and complete dark themes | Partial | Covered public pages and synthetic workspaces passed axe in both themes; complete WCAG conformance is not established. |
| 20 | Book again | Implemented | Past appointment action routes to that doctor’s current booking flow, which revalidates affiliation and availability. |
| 21 | Secure patient favorites | Implemented | Patient-scoped API, uniqueness/idempotency, approved-target validation, cards and workspace list; migration 0021 applied only on disposable test DB. |
| 22 | Copy appointment reference | Implemented | Copies only the appointment reference. |
| 23 | Timezone-safe calendar export | Implemented | `.ics` uses UTC-converted scheduled times and omits patient/clinical details; focused tests passed. |
| 24 | Secure PDF/image Vault previews | Implemented | Uses authorized no-store clean-document download endpoint; validates returned type and revokes temporary object URL on close/unmount. Real provider storage was not exercised. |
| 25 | Accurate per-file upload progress and stages | Partial | Transfer percentage is measurable and the UI changes to secure-processing wait after transfer. Scanner/processing progress is not exposed by the API. |
| 26 | Unsaved important form/draft protection | Partial | Consultation drafts already flag unsaved edits; general page-abandon guards and story draft autosave are absent. |
| 27 | Accessible show/hide password | Existing/verified | Auth forms have accessible visibility controls. |
| 28 | Confirmation resend cooldown and safe errors | Implemented | 60-second client cooldown follows an attempt; existing sanitized provider errors remain. No mail was sent. |
| 29 | Authorized notification quick actions | Partial | Existing notification destinations revalidate protected access; coverage for every notification resource and stale/deleted case is incomplete. |
| 30 | Organization profile completeness | Implemented | Progress derives from actual form fields and offers direct focus shortcuts; it is separate from platform verification. |
| 31 | Story draft preview, states, moderation and publishing | Partial | Existing consent/version/moderation workflow and saved-story details remain. Live unsaved preview and safe cover upload are absent. |
| 32 | Server-side story autosave with conflict handling | Not implemented | Existing explicit saves use expected-version protection; no autosave was added. |
| 33 | Doctor photograph upload/preview/replacement | Blocked | Existing URL-based profile media remains; no safe authorized upload/storage flow is configured. |
| 34 | Meaningful staff availability indicators | Partial | Existing schedules, shifts and leave are available in operational views; no universally reliable immediate-availability badge is exposed. |
| 35 | Searchable, tenant-scoped staff directory | Existing/partial | Existing staff search and organization scoping remain. A new paginated cross-status directory workflow was not added. |
| 36 | Genuine organization feedback averages/counts | Implemented | Aggregates are scoped to the organization and exclude private complaint content. |
| 37 | Public organization profile preview | Partial | Saved public profile route and unsaved profile preview are present; full fidelity draft-to-public comparison remains limited. |
| 38 | SPA navigation and workspace context | Existing/verified | Synthetic direct navigation/refresh and six-role context workflows passed. |
| 39 | Mobile layouts at requested widths | Verified for covered public routes | Chromium ran 360, 390, 768, 1024 and 1440 px. This does not cover every authenticated screen at every width. |
| 40 | Refresh relevant data without excessive polling | Partial | Existing resource hooks refresh on explicit actions; comprehensive visibility-aware polling for every appointment/task route was not added. |
| 41 | Offline/network feedback and safe retry | Partial | Existing request failures and reconciliation paths are retained; a unified online/offline experience is absent. |
| 42 | Safe session/account change handling | Existing/verified | Protected requests invalidate stale tokens on account change/logout; role browser suite passed with synthetic auth. |
| 43 | Immediate mutation feedback and duplicate prevention | Existing/verified | Shared busy/action guards are retained across tested workflows; no optimistic success was introduced for the added server writes. |

## Implementation and verification

- New patient favorite model/API and migration `0021_patientfavorite`; migration was not applied to staging or another live database.
- Public doctor rating aggregates and organization feedback summaries; public coordinates now support opt-in straight-line proximity ordering.
- Frontend additions cover favorite toggles, filter chips, fuzzy locality matching, appointment repeat/reference/calendar actions, Vault preview and resend cooldown.
- Optional Geoapify adapter remains disabled without `VITE_GEOAPIFY_API_KEY`; suggestions use only a public discovery query, not patient or clinical information.
- Disposable PostgreSQL 17 run `d02a9eb549be439e9b90170d51135877`: populated migration rehearsal 0016→0021, owner bootstrap, migration consistency, synthetic backup/restore and Django system check passed; backend suite **301 passed, 0 failed, 0 errors, 0 skipped**; owned cluster stopped and removed. Evidence: `reports/phase-7/postgres/d02a9eb549be439e9b90170d51135877/`.
- Frontend: **35 passed, 0 failed**; TypeScript and production build passed. Lint exited 0 with 21 warnings (mostly existing React key/ref/effect/purity warnings, plus the intentional control-character sanitization regex in the Vault download helper). `git diff --check` passed with existing line-ending notices.
- Public browser suite: 31 screenshots at 360/390/768/1024/1440, including light/dark landing; **0 axe violations, 0 horizontal overflow, 0 console/page/request/5xx errors**. Synthetic six-role workspace suite: **6 roles, no failures**, with light/dark screenshots and axe scans. Evidence: `reports/phase-7/browser/2026-12-28T05-52-05-599Z/` and `reports/phase-7/browser/2026-12-28T05-52-55-454Z/role-ui/`. These browser runs stubbed API/Auth responses; they do not prove live authentication or provider behavior.
- Main frontend JS bundle: 264.61 KB raw / 82.22 KB gzip versus the prior measured 262.17 KB / 81.29 KB, a +2.44 KB raw and +0.93 KB gzip change. Browser navigation timing samples were local and run-to-run conditions differed, so no hosted or causal performance improvement is claimed. No API p95 comparison was collected in this continuation.

## Blockers and readiness

Production mapping/autocomplete needs an approved provider key and coverage/license validation. Map rendering, directions, next-slot discovery, full pagination, story autosave/live preview, photo upload and universal unsaved-change guards remain incomplete. Hosted Auth, Storage, mail, ClamAV, workers and performance were not tested. Deployment/security and WCAG sign-offs remain separate. **Sprint 5B is partially complete, not fully closed. Sprint 6 readiness: no-go until the listed product gaps are either implemented or accepted as follow-up scope and operational checks are completed.**
