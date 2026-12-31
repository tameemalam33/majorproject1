from django.db import models


class CommunityReaction(models.Model):
    story = models.ForeignKey("core.HealthcareStory", on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="community_reactions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("story", "user"), name="community_story_user_reaction")]
        indexes = [models.Index(fields=("story", "created_at"), name="community_reaction_story_idx")]


class CommunityComment(models.Model):
    story = models.ForeignKey("core.HealthcareStory", on_delete=models.CASCADE, related_name="community_comments")
    author = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="community_comments")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="replies")
    body = models.CharField(max_length=2000)
    is_active = models.BooleanField(default=True)
    moderated_by = models.ForeignKey("core.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="moderated_community_comments")
    moderation_reason = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at", "id")
        indexes = [models.Index(fields=("story", "is_active", "created_at"), name="community_comment_story_idx")]


class CommunityBookmark(models.Model):
    story = models.ForeignKey("core.HealthcareStory", on_delete=models.CASCADE, related_name="bookmarks")
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="community_bookmarks")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("story", "user"), name="community_story_user_bookmark")]


class CommunityReport(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        DISMISSED = "DISMISSED", "Dismissed"
        ACTIONED = "ACTIONED", "Actioned"

    class Reason(models.TextChoices):
        PRIVACY = "PRIVACY", "Possible privacy disclosure"
        MEDICAL_MISINFORMATION = "MEDICAL_MISINFORMATION", "Potential medical misinformation"
        HARASSMENT = "HARASSMENT", "Harassment or abuse"
        SPAM = "SPAM", "Spam or misleading content"
        OTHER = "OTHER", "Other concern"

    reporter = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="community_reports")
    story = models.ForeignKey("core.HealthcareStory", null=True, blank=True, on_delete=models.CASCADE, related_name="reports")
    comment = models.ForeignKey(CommunityComment, null=True, blank=True, on_delete=models.CASCADE, related_name="reports")
    reason = models.CharField(max_length=32, choices=Reason.choices)
    details = models.CharField(max_length=1200, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    moderator = models.ForeignKey("core.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_community_reports")
    moderation_reason = models.CharField(max_length=1200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=(models.Q(story__isnull=False, comment__isnull=True) | models.Q(story__isnull=True, comment__isnull=False)),
            name="community_report_one_target",
        )]
        indexes = [models.Index(fields=("status", "created_at"), name="community_report_queue_idx")]


class PublicHealthcareReview(models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = "PENDING_REVIEW", "Pending review"
        PUBLISHED = "PUBLISHED", "Published"
        REJECTED = "REJECTED", "Rejected"
        HIDDEN = "HIDDEN", "Hidden"

    appointment = models.ForeignKey("core.Appointment", on_delete=models.PROTECT, related_name="public_reviews")
    patient = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="public_healthcare_reviews")
    doctor = models.ForeignKey("core.DoctorProfile", null=True, blank=True, on_delete=models.PROTECT, related_name="public_reviews")
    nurse = models.ForeignKey("core.NurseProfile", null=True, blank=True, on_delete=models.PROTECT, related_name="public_reviews")
    organization = models.ForeignKey("core.Organization", null=True, blank=True, on_delete=models.PROTECT, related_name="public_reviews")
    rating = models.PositiveSmallIntegerField()
    body = models.CharField(max_length=2000, blank=True)
    public_consent_confirmed = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING_REVIEW)
    moderated_by = models.ForeignKey("core.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="moderated_public_reviews")
    moderation_reason = models.CharField(max_length=1200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(doctor__isnull=False, nurse__isnull=True, organization__isnull=True)
                           | models.Q(doctor__isnull=True, nurse__isnull=False, organization__isnull=True)
                           | models.Q(doctor__isnull=True, nurse__isnull=True, organization__isnull=False)),
                name="public_review_one_target",
            ),
            models.CheckConstraint(condition=models.Q(rating__range=(1, 5)), name="public_review_rating_range"),
            models.UniqueConstraint(fields=("appointment", "doctor"), condition=models.Q(doctor__isnull=False), name="review_appt_doctor_unique"),
            models.UniqueConstraint(fields=("appointment", "nurse"), condition=models.Q(nurse__isnull=False), name="review_appt_nurse_unique"),
            models.UniqueConstraint(fields=("appointment", "organization"), condition=models.Q(organization__isnull=False), name="review_appt_org_unique"),
        ]
        indexes = [
            models.Index(fields=("status", "created_at"), name="review_moderation_queue_idx"),
            models.Index(fields=("doctor", "status"), name="pubreview_doct_status_idx"),
            models.Index(fields=("nurse", "status"), name="pubreview_nurse_status_idx"),
            models.Index(fields=("organization", "status"), name="pubreview_org_status_idx"),
        ]
