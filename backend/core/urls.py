
from django.urls import include, path
from . import reception_views, scheduling_views, views, workflow_views
from . import community_views

urlpatterns = [
    path("health/ready/", views.health_ready, name="health-ready"),
    path("", include("core.platform_urls")),
    path("", include("core.governance_urls")),
    path("", include("core.connected_urls")),
    path("", include("core.home_catalogue_urls")),
    path("", include("core.homecare_clinical_urls")),
    path("", include("core.home_recurring_urls")),
    path("", include("core.homecare_urls")),
    path("", include("core.organization_operations_urls")),
    path("", include("core.patient_hub_urls")),
    path("", include("core.roster_urls")),
    path("reception/<int:organization_id>/appointments/", reception_views.reception_appointments, name="reception-appointments"),
    path("reception/<int:organization_id>/doctors/", reception_views.reception_doctors, name="reception-doctors"),
    path("reception/<int:organization_id>/availability/", reception_views.reception_availability, name="reception-availability"),
    path("appointments/<int:appointment_id>/queue/", workflow_views.appointment_queue, name="appointment-queue"),
    path("doctor/queue/", workflow_views.doctor_queue, name="doctor-queue"),
    path("notifications/", workflow_views.notifications, name="notifications"),
    path("notifications/<int:notification_id>/", workflow_views.notification_read, name="notification-read"),
    path("profile/sync/", views.sync_profile, name="sync-profile"),
    path("public/doctors/", views.public_doctors, name="public-doctors"),
    path("public/hospitals/", views.public_hospitals, name="public-hospitals"),
    path("public/availability/", scheduling_views.doctor_available_slots, name="doctor-available-slots"),
    path("public/next-available/", scheduling_views.public_next_available, name="public-next-available"),
    path("appointments/book/", scheduling_views.book_appointment, name="book-appointment"),
    path("patient/availability/", scheduling_views.patient_available_slots, name="patient-available-slots"),
    path("patient/overview/", views.patient_overview, name="patient-overview"),
    path("patient/appointments/", views.patient_appointments, name="patient-appointments"),
    path("patient/appointments/<int:appointment_id>/cancel/", views.patient_cancel_appointment, name="patient-cancel-appointment"),
    path("patient/profile/", views.patient_profile, name="patient-profile"),


    path("doctor/appointments/", views.doctor_appointments, name="doctor-appointments"),
    path("doctor/calendar/", scheduling_views.doctor_calendar, name="doctor-calendar"),
    path("doctor/appointments/<int:appointment_id>/decision/", views.doctor_appointment_decision, name="doctor-appointment-decision"),
    path("doctor/overview/", views.doctor_overview, name="doctor-overview"),
    path("doctor/profile/", views.doctor_profile, name="doctor-profile"),
    path("doctor/profile/photo/", views.doctor_profile_photo, name="doctor-profile-photo"),
    path("doctor/organizations/", views.doctor_organizations, name="doctor-organizations"),
    path("doctor/availability/", scheduling_views.doctor_availability, name="doctor-availability"),
    path("doctor/availability/<int:availability_id>/", scheduling_views.doctor_availability_detail, name="doctor-availability-detail"),
    path("doctor/availability/exceptions/", scheduling_views.doctor_availability_exceptions, name="doctor-availability-exceptions"),
    path("doctor/availability/exceptions/<int:exception_id>/", scheduling_views.doctor_availability_exception_detail, name="doctor-availability-exception-detail"),
    path("doctor/patients/", views.doctor_patients, name="doctor-patients"),

    path("organization/register/", views.register_organization, name="organization-register"),
    path("superadmin/organizations/", views.superadmin_organization_applications, name="superadmin-organization-applications"),
    path("superadmin/organization-directory/", views.superadmin_organization_directory, name="superadmin-organization-directory"),
    path("superadmin/organizations/<int:application_id>/review/", views.review_organization_application, name="review-organization-application"),
    path("superadmin/organizations/<int:application_id>/invite-admin/", views.invite_organization_admin, name="invite-organization-admin"),
    path("superadmin/organizations/<int:organization_id>/status/", views.superadmin_organization_status, name="superadmin-organization-status"),

    path("organization/<int:organization_id>/dashboard/", views.organization_dashboard_overview, name="organization-dashboard-overview"),
    path("organization/<int:organization_id>/profile/", views.organization_public_profile, name="organization-public-profile"),

    path("organization/<int:organization_id>/departments/", views.organization_departments, name="organization-departments"),
    path("organization/<int:organization_id>/departments/<int:department_id>/", views.organization_department_detail, name="organization-department-detail"),

    path("organization/<int:organization_id>/doctors/", 
         views.organization_doctors,
           name="organization-doctors"),
    path("organization/<int:organization_id>/doctors/<int:doctor_id>/",
          views.organization_doctor_detail, 
          name="organization-doctor-detail"),
    path("organization/<int:organization_id>/doctors/<int:doctor_id>/departments/", 
         views.assign_doctor_departments, 
         name="assign-doctor-departments"),
    path("organization/<int:organization_id>/doctors/<int:doctor_id>/departments/<int:department_id>/", 
         views.remove_doctor_department, 
         name="remove-doctor-department"),
    path("organization/<int:organization_id>/doctors/<int:doctor_id>/status/",
          views.organization_doctor_status,
            name="organization-doctor-status"),

    # Regenerate doctor activation link
    path(
        "organization/<int:organization_id>/doctors/<int:doctor_id>/activation-link/",
        views.regenerate_doctor_activation_link,
        name="regenerate-doctor-activation-link",
    ),

    path("organization/<int:organization_id>/nurses/", 
         views.organization_nurses, 
         name="organization-nurses"),
    path("organization/<int:organization_id>/nurses/<int:nurse_id>/", 
         views.organization_nurse_detail, 
         name="organization-nurse-detail"),
    path("organization/<int:organization_id>/nurses/<int:nurse_id>/status/", 
         views.organization_nurse_status, 
         name="organization-nurse-status"),

    path("organization/<int:organization_id>/nurses/<int:nurse_id>/setup-email/", views.request_nurse_setup_email, name="organization-nurse-setup-email"),

    path("organization/<int:organization_id>/appointments/", 
         views.organization_appointments, 
         name="organization-appointments"),

     
path(
    "organization/<int:organization_id>/availability/",
    scheduling_views.organization_doctor_availability,
    name="organization-doctor-availability",
),
path(
    "organization/<int:organization_id>/availability/<int:availability_id>/",
    scheduling_views.organization_doctor_availability_detail,
    name="organization-doctor-availability-detail",
),


    # Nurse endpoints
    path("nurse/overview/", views.nurse_overview, name="nurse-overview"),
    path("nurse/assignments/", views.nurse_assignments, name="nurse-assignments"),
    path("nurse/tasks/<int:task_id>/update/", views.nurse_task_update, name="nurse-task-update"),
    path("nurse/schedule/", views.nurse_schedule, name="nurse-schedule"),
    path("nurse/profile/", views.nurse_profile, name="nurse-profile"),

    # Digital Prescription endpoints
    path("doctor/prescriptions/", views.doctor_prescriptions, name="doctor-prescriptions"),
    path("patient/prescriptions/", views.patient_prescriptions, name="patient-prescriptions"),

    # SuperAdmin Verification & Stats
    path("superadmin/stats/", views.superadmin_stats, name="superadmin-stats"),
    path("superadmin/users/", views.superadmin_users, name="superadmin-users"),
    path("superadmin/users/<int:user_id>/status/", views.superadmin_user_status, name="superadmin-user-status"),
    path("superadmin/professionals/", views.superadmin_professionals, name="superadmin-professionals"),
    path("superadmin/doctors/<int:doctor_id>/verify/", views.superadmin_verify_doctor, name="superadmin-verify-doctor"),
    path("superadmin/nurses/<int:nurse_id>/verify/", views.superadmin_verify_nurse, name="superadmin-verify-nurse"),

    # Phase 3: Clinical records, vitals, consultation notes, rescheduling, audit logs
    path("patient/records/", views.patient_clinical_records, name="patient-clinical-records"),
    path("doctor/consultations/", views.doctor_consultation_notes, name="doctor-consultation-notes"),
    path("doctor/patients/<int:patient_id>/records/", views.doctor_patient_records, name="doctor-patient-records"),
    path("vitals/", views.clinical_vitals, name="clinical-vitals"),
    path("appointments/<int:appointment_id>/reschedule/", scheduling_views.appointment_reschedule, name="appointment-reschedule"),
    path("patient/appointments/<int:appointment_id>/reschedule/", scheduling_views.appointment_reschedule, name="patient-appointment-reschedule"),
    path("superadmin/audit-logs/", views.superadmin_audit_logs, name="superadmin-audit-logs"),

    # Phase 4: Public Healthcare Ecosystem & Organization Publishing
    path("public/hospitals/<int:organization_id>/", views.public_hospital_detail, name="public-hospital-detail"),
    path("public/doctors/<int:doctor_id>/", views.public_doctor_detail, name="public-doctor-detail"),
    path("public/stories/", views.public_healthcare_stories, name="public-healthcare-stories"),
    path("public/stories/<int:story_id>/", views.public_healthcare_story_detail, name="public-healthcare-story-detail"),
    path("community/feed/", community_views.community_feed, name="community-feed"),
    path("public/community/feed/", community_views.community_feed, name="public-community-feed"),
    path("community/articles/", community_views.professional_articles, name="professional-articles"),
    path("community/articles/<int:story_id>/", community_views.professional_article_detail, name="professional-article-detail"),
    path("community/stories/<int:story_id>/reaction/", community_views.community_reaction, name="community-reaction"),
    path("community/stories/<int:story_id>/comments/", community_views.community_comments, name="community-comments"),
    path("community/comments/<int:comment_id>/", community_views.community_comment_detail, name="community-comment-detail"),
    path("community/stories/<int:story_id>/bookmark/", community_views.community_bookmark, name="community-bookmark"),
    path("community/reports/", community_views.community_report, name="community-report"),
    path("superadmin/community/moderation/", community_views.community_moderation, name="community-moderation"),
    path("public/nurses/", community_views.public_nurses, name="public-nurses"),
    path("public/nurses/<int:nurse_id>/", community_views.public_nurse_detail, name="public-nurse-detail"),
    path("public/reviews/", community_views.public_healthcare_reviews, name="public-healthcare-reviews"),
    path("patient/public-reviews/", community_views.patient_public_review_eligibility, name="patient-public-review-eligibility"),
    path("organization/<int:organization_id>/stories/", views.organization_stories, name="organization-stories"),
    path("organization/<int:organization_id>/stories/<int:story_id>/", views.organization_story_detail, name="organization-story-detail"),
    path("superadmin/stories/", views.superadmin_stories, name="superadmin-stories"),
    path("superadmin/stories/<int:story_id>/", views.superadmin_story_detail, name="superadmin-story-detail"),
    path("superadmin/stories/<int:story_id>/moderate/", views.superadmin_story_moderate, name="superadmin-story-moderate"),

    # Phase 5: Health Vault & Medical Document Management
    path("patient/health-vault/", views.patient_health_vault_overview, name="patient-health-vault-overview"),
    path("patient/documents/", views.patient_documents, name="patient-documents"),
    path("patient/documents/upload/", views.patient_document_upload, name="patient-document-upload"),
    path("patient/documents/<int:document_id>/", views.patient_document_detail, name="patient-document-detail"),
    path("patient/documents/<int:document_id>/download/", views.patient_document_download, name="patient-document-download"),
    path("patient/health-timeline/", views.patient_health_timeline_view, name="patient-health-timeline"),
    path("patient/health-summary/", views.patient_health_summary_view, name="patient-health-summary"),
    path("patient/doctor-access/", views.patient_doctor_access, name="patient-doctor-access"),
    path("patient/doctor-access/<int:permission_id>/", views.patient_doctor_access_revoke, name="patient-doctor-access-revoke"),
    path("patient/access-history/", views.patient_access_history, name="patient-access-history"),

    # Doctor Health Vault Access
    path("doctor/patients/<int:patient_id>/health-vault/", views.doctor_patient_vault_overview, name="doctor-patient-vault-overview"),
    path("doctor/patients/<int:patient_id>/documents/", views.doctor_patient_documents, name="doctor-patient-documents"),
    path("doctor/patients/<int:patient_id>/documents/<int:document_id>/download/", views.doctor_patient_document_download, name="doctor-patient-document-download"),
    path("doctor/patients/<int:patient_id>/timeline/", views.doctor_patient_timeline, name="doctor-patient-timeline"),
]
