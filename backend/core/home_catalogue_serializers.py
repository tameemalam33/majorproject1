import re
from decimal import Decimal

from rest_framework import serializers

from .home_catalogue_models import HomeCareCoverage, HomeCareService
from .home_catalogue_services import normalized_locality, normalized_postal_code
from .serializers import PositiveIdentifierField


TIME_VALUE = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")


class ServiceInput(serializers.ModelSerializer):
    description = serializers.CharField(max_length=3000)
    operating_hours = serializers.JSONField()
    currency = serializers.RegexField(r"^[A-Z]{3}$", default="INR")

    class Meta:
        model = HomeCareService
        fields = (
            "name", "description", "professional_role", "qualification_requirements", "duration_minutes",
            "operating_hours", "currency", "service_fee", "professional_fee", "additional_fee",
            "additional_fee_description", "recurring_eligible", "requires_medication_order", "is_active",
        )
        extra_kwargs = {
            field: {"min_value": Decimal("0")} for field in ("service_fee", "professional_fee", "additional_fee")
        }

    def validate_duration_minutes(self, value):
        if not 10 <= value <= 720:
            raise serializers.ValidationError("Enter a duration of 10 to 720 minutes.")
        return value

    def validate_operating_hours(self, value):
        if not isinstance(value, dict) or not value or not set(value) <= set("0123456"):
            raise serializers.ValidationError("Select at least one day from Monday to Sunday.")
        days = {}
        for day, windows in value.items():
            if not isinstance(windows, list) or not 1 <= len(windows) <= 4:
                raise serializers.ValidationError("Enter one to four working windows per selected day.")
            cleaned = []
            for window in windows:
                if not isinstance(window, dict) or set(window) != {"start", "end"}:
                    raise serializers.ValidationError("Each working window needs a start and end time.")
                start, end = window["start"], window["end"]
                if not isinstance(start, str) or not isinstance(end, str) or not TIME_VALUE.fullmatch(start) or (
                    end != "24:00" and not TIME_VALUE.fullmatch(end)
                ) or start >= end:
                    raise serializers.ValidationError("Enter working times in HH:MM with the end after the start.")
                cleaned.append({"start": start, "end": end})
            ordered = sorted(cleaned, key=lambda window: window["start"])
            if any(left["end"] > right["start"] for left, right in zip(ordered, ordered[1:])):
                raise serializers.ValidationError("The working windows for a day cannot overlap.")
            days[day] = ordered
        return days

    def validate(self, attrs):
        def value(name, default=None):
            return attrs.get(name, getattr(self.instance, name, default))

        def minutes(clock):
            hours, minute = map(int, clock.split(":"))
            return hours * 60 + minute

        windows = value("operating_hours")
        duration = value("duration_minutes")
        if windows and duration and not any(
            minutes(window["end"]) - minutes(window["start"]) >= duration
            for day in windows.values() for window in day
        ):
            raise serializers.ValidationError({"operating_hours": "At least one working window must fit the service duration."})
        if value("additional_fee", Decimal("0")) > 0 and not value("additional_fee_description"):
            raise serializers.ValidationError({"additional_fee_description": "Describe the additional service charge."})
        return attrs


class CoverageInput(serializers.ModelSerializer):
    class Meta:
        model = HomeCareCoverage
        fields = ("locality", "postal_code", "travel_buffer_minutes", "travel_fee", "travel_notes", "is_active")
        extra_kwargs = {"travel_fee": {"min_value": Decimal("0")}}

    def validate_locality(self, value):
        return normalized_locality(value)

    def validate_postal_code(self, value):
        cleaned = normalized_postal_code(value)
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{1,19}", cleaned):
            raise serializers.ValidationError("Enter a valid postal code.")
        return cleaned

    def validate_travel_buffer_minutes(self, value):
        if value > 240:
            raise serializers.ValidationError("Enter a travel buffer between 0 and 240 minutes.")
        return value


class EligibilityInput(serializers.Serializer):
    service_id = PositiveIdentifierField()
    staff_id = PositiveIdentifierField()
    is_active = serializers.BooleanField()
    qualifications_confirmed = serializers.BooleanField(default=False)

    def validate(self, values):
        if values["is_active"] and not values["qualifications_confirmed"]:
            raise serializers.ValidationError({"qualifications_confirmed": "Confirm the professional meets the service requirements."})
        return values


class DiscoveryQuery(serializers.Serializer):
    service_id = PositiveIdentifierField(required=False)
    service = serializers.CharField(max_length=140, required=False, allow_blank=True)
    locality = serializers.CharField(max_length=120, required=False, allow_blank=True)
    postal_code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    page = serializers.IntegerField(min_value=1, max_value=1000, default=1)
