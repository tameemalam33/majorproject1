from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import AuditLog, User
from .platform_access import PlatformPermission, lock_platform_settings, require_platform
from .platform_models import PlatformAnnouncement, PlatformAnnouncementRead, PlatformFeature, PlatformGrant, PlatformServiceCategory


class PlatformAnnouncementWrite(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    message = serializers.CharField(max_length=3000)
    audience = serializers.ChoiceField(choices=("ALL", "PATIENT", "CLINICIAN", "ORGANIZATION"))
    publish_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate(self, data):
        if data.get("expires_at") and data["expires_at"] <= data["publish_at"]:
            raise serializers.ValidationError({"expires_at": "Choose a time after publication."})
        return data


class MaintenanceWrite(serializers.Serializer):
    enabled = serializers.BooleanField()
    message = serializers.CharField(max_length=240, allow_blank=True)
    start_at = serializers.DateTimeField(required=False, allow_null=True)
    end_at = serializers.DateTimeField(required=False, allow_null=True)
    blocked_operations = serializers.ListField(
        child=serializers.ChoiceField(choices=("public_discovery", "new_booking", "new_home_care_request", "story_submission")),
        allow_empty=True, max_length=4,
    )
    version = serializers.IntegerField(min_value=1)

    def validate(self, data):
        if data.get("start_at") and data.get("end_at") and data["end_at"] <= data["start_at"]:
            raise serializers.ValidationError({"end_at": "Choose a time after maintenance starts."})
        return data


class FeatureWrite(serializers.Serializer):
    key = serializers.RegexField(r"^[a-z][a-z0-9_]{1,39}$")
    organization_id = serializers.IntegerField(min_value=1, allow_null=True, required=False, default=None)
    enabled = serializers.BooleanField()
    version = serializers.IntegerField(required=False, min_value=1)


class PlatformGrantWrite(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1)
    permission = serializers.ChoiceField(choices=PlatformPermission.choices)


def audit_control(actor, model, identifier):
    AuditLog.objects.create(
        action=AuditLog.Action.PLATFORM_CASE_CHANGE, actor=actor, actor_role=actor.role,
        target_model=model, target_id=str(identifier),
    )


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_permission_grants(request):
    actor, error = require_platform(request, PlatformPermission.OWNER, lock=True)
    if error is not None:
        return error
    lock_platform_settings()
    if request.method == "GET":
        rows = PlatformGrant.objects.select_related("user").order_by("user_id", "permission")
        return Response({"grants": [{
            "id": row.pk, "user_id": row.user_id, "username": row.user.username,
            "permission": row.permission, "active": row.user.is_active and row.user.is_staff
            and row.user.role == User.Role.SUPER_ADMIN,
        } for row in rows], "eligible_users": [{
            "id": user.pk, "username": user.username,
            "name": user.get_full_name() or user.username,
        } for user in User.objects.filter(
            role=User.Role.SUPER_ADMIN, is_staff=True, is_active=True,
        ).only("id", "username", "first_name", "last_name").order_by("username", "pk")]})

    payload = PlatformGrantWrite(data=request.data)
    if not payload.is_valid():
        return Response(payload.errors, status=400)
    target = User.objects.select_for_update().filter(
        pk=payload.validated_data["user_id"], role=User.Role.SUPER_ADMIN,
        is_staff=True, is_active=True,
    ).first()
    if target is None:
        return Response({"error": "Active Super Admin account unavailable."}, status=404)
    grant, created = PlatformGrant.objects.get_or_create(
        user=target, permission=payload.validated_data["permission"],
    )
    if created:
        audit_control(actor, "PlatformGrant", grant.pk)
    return Response({"id": grant.pk, "user_id": target.pk, "permission": grant.permission},
                    status=201 if created else 200)


@api_view(["DELETE"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_permission_grant_detail(request, grant_id):
    actor, error = require_platform(request, PlatformPermission.OWNER, lock=True)
    if error is not None:
        return error
    lock_platform_settings()
    grant = PlatformGrant.objects.select_for_update().filter(pk=grant_id).first()
    if grant is None:
        return Response({"error": "Permission grant unavailable."}, status=404)
    if grant.permission == PlatformPermission.OWNER:
        active_owners = PlatformGrant.objects.filter(
            permission=PlatformPermission.OWNER, user__role=User.Role.SUPER_ADMIN,
            user__is_staff=True, user__is_active=True,
        ).count()
        if active_owners <= 1:
            return Response({"error": "The final active platform owner cannot be removed."}, status=409)
    audit_control(actor, "PlatformGrant", grant.pk)
    grant.delete()
    return Response({"removed": True})


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def platform_announcements(request):
    if request.method == "GET":
        actor, error = require_platform(request, PlatformPermission.SETTINGS)
        if error:
            return error
        rows = PlatformAnnouncement.objects.order_by("-publish_at", "-pk")[:100]
        return Response({"announcements": [{
            "id": row.pk, "title": row.title, "message": row.message, "audience": row.audience,
            "publish_at": row.publish_at, "expires_at": row.expires_at, "archived_at": row.archived_at,
        } for row in rows]})
    actor, error = require_platform(request, PlatformPermission.SETTINGS, lock=True)
    if error:
        return error
    payload = PlatformAnnouncementWrite(data=request.data)
    if not payload.is_valid():
        return Response(payload.errors, status=400)
    row = PlatformAnnouncement.objects.create(author=actor, **payload.validated_data)
    audit_control(actor, "PlatformAnnouncement", row.pk)
    return Response({"id": row.pk}, status=201)


@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_announcement_archive(request, announcement_id):
    actor, error = require_platform(request, PlatformPermission.SETTINGS, lock=True)
    if error:
        return error
    row = PlatformAnnouncement.objects.select_for_update().filter(pk=announcement_id).first()
    if row is None:
        return Response({"error": "Announcement unavailable."}, status=404)
    if row.archived_at is None:
        row.archived_at = timezone.now()
        row.save(update_fields=["archived_at"])
        audit_control(actor, "PlatformAnnouncement", row.pk)
    return Response({"archived": True})


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def current_announcements(request):
    from .views import get_active_local_user

    actor, error = get_active_local_user(request)
    if error:
        return error
    audience = "PATIENT" if actor.role == User.Role.PATIENT else "ORGANIZATION" if actor.role == User.Role.ORGANIZATION_ADMIN else "CLINICIAN" if actor.role in (User.Role.DOCTOR, User.Role.NURSE) else "ALL"
    now = timezone.now()
    rows = PlatformAnnouncement.objects.filter(
        audience__in=("ALL", audience), publish_at__lte=now, archived_at__isnull=True,
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).order_by("-publish_at")[:20]
    ids = list(rows.values_list("pk", flat=True))
    read = set(PlatformAnnouncementRead.objects.filter(user=actor, announcement_id__in=ids).values_list("announcement_id", flat=True))
    return Response({"announcements": [{
        "id": row.pk, "title": row.title, "message": row.message, "publish_at": row.publish_at, "read": row.pk in read,
    } for row in rows]})


@api_view(["POST"])
@permission_classes([AllowAny])
def mark_announcement_read(request, announcement_id):
    from .views import get_active_local_user

    actor, error = get_active_local_user(request)
    if error:
        return error
    row = PlatformAnnouncement.objects.filter(pk=announcement_id, publish_at__lte=timezone.now(), archived_at__isnull=True).first()
    if row is None:
        return Response({"error": "Announcement unavailable."}, status=404)
    PlatformAnnouncementRead.objects.get_or_create(announcement=row, user=actor)
    return Response({"read": True})


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def platform_categories(request):
    if request.method == "GET":
        actor, error = require_platform(request, PlatformPermission.SETTINGS)
        if error:
            return error
        rows = PlatformServiceCategory.objects.order_by("name")
        return Response({"categories": list(rows.values("id", "name", "is_active"))})
    actor, error = require_platform(request, PlatformPermission.SETTINGS, lock=True)
    if error:
        return error
    name = request.data.get("name")
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100:
        return Response({"error": "Provide a category name between 2 and 100 characters."}, status=400)
    try:
        row = PlatformServiceCategory.objects.create(name=name.strip())
    except IntegrityError:
        return Response({"error": "That category already exists."}, status=409)
    audit_control(actor, "PlatformServiceCategory", row.pk)
    return Response({"id": row.pk, "name": row.name, "is_active": row.is_active}, status=201)


@api_view(["PATCH"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_category_detail(request, category_id):
    actor, error = require_platform(request, PlatformPermission.SETTINGS, lock=True)
    if error:
        return error
    row = PlatformServiceCategory.objects.select_for_update().filter(pk=category_id).first()
    if row is None:
        return Response({"error": "Category unavailable."}, status=404)
    if type(request.data.get("is_active")) is not bool:
        return Response({"error": "is_active must be true or false."}, status=400)
    row.is_active = request.data["is_active"]
    row.save(update_fields=["is_active"])
    audit_control(actor, "PlatformServiceCategory", row.pk)
    return Response({"id": row.pk, "name": row.name, "is_active": row.is_active})


@never_cache
@api_view(["GET", "PUT"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_controls(request):
    if request.method == "GET":
        actor, error = require_platform(request, PlatformPermission.SETTINGS)
        if error:
            return error
        from .platform_models import PlatformSettings
        settings, _ = PlatformSettings.objects.get_or_create(pk=1)
        features = PlatformFeature.objects.select_related("organization").order_by("key", "organization_id")
        return Response({
            "version": settings.version, "maintenance_enabled": settings.maintenance_enabled,
            "maintenance_message": settings.maintenance_message, "start_at": settings.maintenance_start,
            "end_at": settings.maintenance_end, "blocked_operations": settings.blocked_operations,
            "features": [{"id": row.pk, "key": row.key, "organization_id": row.organization_id,
                          "organization_name": row.organization.name if row.organization_id else "Global", "enabled": row.enabled} for row in features],
        })
    actor, error = require_platform(request, PlatformPermission.SETTINGS, lock=True)
    if error:
        return error
    payload = MaintenanceWrite(data=request.data)
    if not payload.is_valid():
        return Response(payload.errors, status=400)
    from .platform_models import PlatformSettings
    row = lock_platform_settings()
    values = payload.validated_data
    if row.version != values.pop("version"):
        return Response({"error": "Platform settings changed. Reload before saving."}, status=409)
    row.maintenance_enabled = values["enabled"]
    row.maintenance_message = values["message"]
    row.maintenance_start = values.get("start_at")
    row.maintenance_end = values.get("end_at")
    row.blocked_operations = values["blocked_operations"]
    row.version += 1
    row.save()
    audit_control(actor, "PlatformSettings", row.pk)
    return Response({"version": row.version, "maintenance_enabled": row.maintenance_enabled})


@api_view(["POST"])
@permission_classes([AllowAny])
@transaction.atomic
def platform_feature(request):
    actor, error = require_platform(request, PlatformPermission.SETTINGS, lock=True)
    if error:
        return error
    payload = FeatureWrite(data=request.data)
    if not payload.is_valid():
        return Response(payload.errors, status=400)
    values = payload.validated_data
    organization = None
    if values["organization_id"] is not None:
        from .models import Organization
        organization = Organization.objects.filter(pk=values["organization_id"]).first()
        if organization is None:
            return Response({"error": "Organization unavailable."}, status=404)
    query = PlatformFeature.objects.select_for_update().filter(key=values["key"], organization=organization)
    row = query.first()
    created = row is None
    if row is None:
        row = PlatformFeature.objects.create(key=values["key"], organization=organization, enabled=values["enabled"])
    elif values.get("version") != row.version:
        return Response({"error": "Reload the feature before changing its state."}, status=409)
    else:
        row.enabled = values["enabled"]
        row.version += 1
        row.save(update_fields=["enabled", "version"])
    audit_control(actor, "PlatformFeature", row.pk)
    return Response({"id": row.pk, "key": row.key, "enabled": row.enabled, "version": row.version}, status=201 if created else 200)


def feature_enabled(key, organization_id=None, default=True):
    row = PlatformFeature.objects.filter(key=key, organization_id=organization_id).first()
    if row is None and organization_id is not None:
        row = PlatformFeature.objects.filter(key=key, organization__isnull=True).first()
    return default if row is None else row.enabled


def maintenance_blocks(operation):
    from .platform_models import PlatformSettings

    row = PlatformSettings.objects.filter(pk=1, maintenance_enabled=True).first()
    now = timezone.now()
    return bool(row and (row.maintenance_start is None or row.maintenance_start <= now)
                and (row.maintenance_end is None or now < row.maintenance_end)
                and operation in row.blocked_operations)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def platform_worker_health(request):
    actor, error = require_platform(request, PlatformPermission.SETTINGS)
    if error:
        return error
    from .worker_operations import worker_health_data

    return Response({"workers": worker_health_data()})


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def public_readiness(request):
    from django.db import connection
    try:
        connection.ensure_connection()
    except Exception:
        return Response({"status": "unavailable"}, status=503)
    return Response({"status": "ready"})


class PlatformMaintenanceMiddleware:
    restricted_routes = {
        ("POST", "/api/appointments/book/"): "new_booking",
        ("POST", "/api/home-care/visits/"): "new_home_care_request",
        ("POST", "/api/organization/"): "story_submission",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        operation = self.restricted_routes.get((request.method, request.path))
        if request.method == "POST" and request.path.startswith("/api/organization/") and request.path.endswith("/stories/"):
            operation = "story_submission"
        if operation and maintenance_blocks(operation):
            return Response({"error": "This operation is temporarily unavailable during planned maintenance."}, status=503)
        return self.get_response(request)
