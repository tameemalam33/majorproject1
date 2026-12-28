from django.db import models


class HomeCareEscalation(models.Model):
    class Response(models.TextChoices):
        INSTRUCTIONS = "INSTRUCTIONS", "Clinical instructions"
        FACILITY_REFERRAL = "FACILITY_REFERRAL", "Recommend facility care"
        FOLLOW_UP = "FOLLOW_UP", "Additional consultation recommended"

    visit = models.ForeignKey("core.HomeCareVisit", on_delete=models.PROTECT, related_name="escalations")
    raised_by = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="raised_homecare_escalations")
    clinician = models.ForeignKey("core.User", on_delete=models.PROTECT, related_name="homecare_escalations")
    reason = models.TextField()
    observations = models.TextField(blank=True)
    response_type = models.CharField(max_length=24, choices=Response.choices, blank=True)
    response = models.TextField(blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
