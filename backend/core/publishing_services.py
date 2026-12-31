from django.db.models import Q
from django.utils import timezone

from .models import DoctorProfile, HealthcareStory, NurseProfile, Organization


def visible_healthcare_stories(stories):
    return stories.filter(
        status=HealthcareStory.Status.PUBLISHED,
        is_active=True,
        moderated_by__isnull=False,
        published_at__lte=timezone.now(),
    ).filter(Q(
        organization__verification_status=Organization.VerificationStatus.APPROVED
    ) | Q(
        organization__isnull=True,
        category=HealthcareStory.Category.EDUCATIONAL_CONTENT,
        author__is_active=True,
        author__role="DOCTOR",
        author__doctor_profile__is_verified=True,
    ) | Q(
        organization__isnull=True,
        category=HealthcareStory.Category.EDUCATIONAL_CONTENT,
        author__is_active=True,
        author__role="NURSE",
        author__nurse_profile__is_verified=True,
    )).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    ).filter(
        ~Q(category=HealthcareStory.Category.PATIENT_SUCCESS_STORY) | Q(patient_consent_confirmed=True)
    )


def publication_error(story):
    if story.organization_id:
        if story.organization.verification_status != Organization.VerificationStatus.APPROVED:
            return "Only approved organizations may publish stories."
    else:
        author = story.author
        if story.category != HealthcareStory.Category.EDUCATIONAL_CONTENT or not author or not author.is_active:
            return "Only verified professionals may submit educational articles."
        if author.role == "DOCTOR":
            if not DoctorProfile.objects.filter(user=author, is_verified=True).exists():
                return "A verified doctor account is required."
        elif author.role == "NURSE":
            if not NurseProfile.objects.filter(user=author, is_verified=True).exists():
                return "A verified nurse account is required."
        else:
            return "Only verified doctors and nurses may submit educational articles."
    if story.expires_at is not None and story.expires_at <= timezone.now():
        return "This story has expired."
    if story.category == HealthcareStory.Category.PATIENT_SUCCESS_STORY and not story.patient_consent_confirmed:
        return "Explicit patient consent must be confirmed for patient success stories."
    return None
