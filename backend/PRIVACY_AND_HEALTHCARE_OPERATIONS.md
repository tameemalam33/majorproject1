# Privacy and healthcare operations preparation

This document records technical controls and decisions for organizational, legal and clinical review. It does not declare legal compliance, certification or a government integration.

## Technical controls already in the application

API authorization is based on an active Supabase identity mapped to an active Mediqo account and role. Organization access uses active memberships. Clinical reads and writes check care relationships, assignment, current professional verification and patient ownership. Vault documents remain private objects and doctor access requires an explicit patient grant. Home Care limits address disclosure to the patient and currently eligible assigned professional. Clinical and administrative actions have append-only audit events. Account status changes do not delete clinical records.

Sprint 5 adds narrowly scoped platform permissions, an explicit reviewer role for verification evidence, incident case assignments, worker health summaries, scan state and private-store recovery checks. Keep security and clinical safety details available only to assigned authorized reviewers. Do not include medical contents or private object paths in analytics, notifications, audit previews or public support logs.

## Consent and purpose limits

Obtain clear patient consent for care requests, professional access and material schedule or charge changes. Explain the purpose before collecting a data field. Collect only fields needed for treatment, coordination, security or a legally approved record. Give patients a channel to inspect or correct profile details and request their records. Document lawful restrictions on corrections to signed clinical records.

Maintain plain-language privacy notices describing data categories, purposes, recipients, retention, contact channels, safeguards and complaint handling. Organization access should end when membership or care authorization ends, subject to a documented clinical retention obligation. Record credential evidence reviewer, purpose, decision, time and version.

## Retention, deletion and incidents

Set retention periods only after qualified legal and clinical review. Account closure requests must distinguish replaceable profile data from statutory, clinical, safety and append-only audit records. Preserve the original record, apply an approved access restriction or de-identification policy where appropriate, and record the decision. Never silently delete medical history or audit evidence.

Maintain a human incident process covering triage, containment, evidence preservation, patient and organization communication, required regulator notices, remediation and post-incident review. Clinical safety escalations require qualified human assessment. Security staff cannot make clinical decisions. Assign a case reviewer and retain the case event trail.

## India-specific review required

Obtain Indian privacy, health-record retention and clinical governance advice before launch. The 13 November 2025 commencement notification phases provisions of the Digital Personal Data Protection Act over immediate, 12-month and 18-month dates. The notified Rules of 14 November 2025 also phase provisions over immediate, 12-month and 18-month dates. Legal counsel should map the currently effective provisions to Mediqo's roles, notices, consent, rights requests, processors and incident procedure and recheck amendments before release. [Official commencement notification](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf) [Official Rules notification](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf)

Clinical leadership must approve professional credential checks, home-visit duties, record retention, medication and emergency escalation. Security leadership must approve evidence storage, incident response and access review.
