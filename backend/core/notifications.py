from django.db import transaction

from .queue_models import InAppNotification


PREFERENCE_FIELDS = {
    InAppNotification.Kind.MEDICATION_REMINDER: "medication_reminders",
    InAppNotification.Kind.FOLLOW_UP_REMINDER: "follow_up_reminders",
    InAppNotification.Kind.MEDICAL_RECORD_UPDATED: "medical_record_events",
    InAppNotification.Kind.VAULT_PERMISSION_CHANGED: "vault_permission_events",
}


def notify(recipient_id, kind, subject_id, event_key):
    """Create a user-scoped event in the transaction that made the change."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Notification creation requires the mutation transaction.")
    if kind not in InAppNotification.Kind.values:
        raise ValueError("Unsupported notification kind.")
    preference = PREFERENCE_FIELDS.get(kind)
    if preference:
        from .patient_hub_models import PatientNotificationPreference

        if PatientNotificationPreference.objects.filter(patient_id=recipient_id, **{preference: False}).exists():
            return None
    return InAppNotification.objects.get_or_create(
        recipient_id=recipient_id, kind=kind, subject_id=subject_id, event_key=str(event_key),
    )[0]


def notify_organization_operations(appointment, event_key, *, exclude_user_id=None):
    """Notify active organization administrators and reception staff of a visit change."""
    from django.db.models import F
    from .models import OrganizationMembership, User

    recipients = OrganizationMembership.objects.filter(
        organization_id=appointment.organization_id,
        role__in=(User.Role.ORGANIZATION_ADMIN, User.Role.RECEPTIONIST),
        is_active=True,
        user__is_active=True,
        user__role=F("role"),
    )
    if exclude_user_id is not None:
        recipients = recipients.exclude(user_id=exclude_user_id)
    recipients = recipients.values_list("user_id", flat=True)
    for recipient_id in recipients:
        notify(recipient_id, InAppNotification.Kind.QUEUE_CHANGED, appointment.pk, event_key)
