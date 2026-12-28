from django.urls import path

from . import governance_cases, governance_verification

urlpatterns = [
    path("superadmin/cases/", governance_cases.platform_cases, name="platform-cases"),
    path("superadmin/cases/<int:case_id>/", governance_cases.platform_case, name="platform-case"),
    path("superadmin/case-reviewers/", governance_cases.case_reviewers, name="platform-case-reviewers"),
    path("superadmin/complaints/", governance_cases.platform_complaint_queue, name="platform-complaint-queue"),
    path("organization/<int:organization_id>/platform-cases/", governance_cases.organization_platform_cases, name="organization-platform-cases"),
    path("organization/<int:organization_id>/platform-cases/<int:case_id>/response/", governance_cases.organization_case_response, name="organization-case-response"),
    path("superadmin/verifications/", governance_verification.verification_queue, name="platform-verification-queue"),
    path("professional/verification/", governance_verification.submit_professional_verification, name="professional-verification-submit"),
    path("superadmin/verifications/professionals/<int:review_id>/decision/", governance_verification.professional_decision, name="platform-credential-decision"),
    path("superadmin/verifications/evidence/<int:evidence_id>/", governance_verification.verification_evidence, name="platform-verification-evidence"),
    path("superadmin/verifications/organizations/<int:application_id>/clarification/", governance_verification.request_organization_clarification, name="platform-organization-clarification"),
    path("organization/applications/<int:application_id>/clarification/", governance_verification.respond_organization_clarification, name="organization-application-clarification"),
    path("superadmin/verifications/evidence/organization/<int:subject_id>/", governance_verification.verification_evidence_upload, {"kind": "organization"}, name="organization-verification-evidence-upload"),
    path("superadmin/verifications/evidence/professional/<int:subject_id>/", governance_verification.verification_evidence_upload, {"kind": "professional"}, name="professional-verification-evidence-upload"),
]
