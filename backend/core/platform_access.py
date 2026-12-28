from django.db.models import Q
from rest_framework.response import Response

from .platform_models import PlatformGrant, PlatformPermission, PlatformSettings


def platform_admins_with(permission):
    from .models import User

    return User.objects.filter(
        role=User.Role.SUPER_ADMIN, is_staff=True, is_active=True,
        platform_grants__permission__in=(permission, PlatformPermission.OWNER),
    ).distinct()


def platform_permissions(actor):
    if actor.role != "SUPER_ADMIN" or not actor.is_staff or not actor.is_active:
        return []
    return list(PlatformGrant.objects.filter(user=actor).order_by("permission").values_list("permission", flat=True))


def require_platform(request, permission=None, *, lock=False):
    from .models import User
    from .views import get_authenticated_superadmin

    actor, error = get_authenticated_superadmin(request)
    if error is not None:
        return None, error
    if lock:
        actor = User.objects.select_for_update().filter(pk=actor.pk, is_active=True, is_staff=True, role=User.Role.SUPER_ADMIN).first()
        if actor is None:
            return None, Response({"error": "Platform access denied."}, status=403)
    grants = PlatformGrant.objects.filter(user=actor)
    if permission is not None:
        grants = grants.filter(Q(permission=permission) | Q(permission=PlatformPermission.OWNER))
    if not grants.exists():
        return None, Response({"error": "Platform permission required."}, status=403)
    return actor, None


def lock_platform_settings():
    return PlatformSettings.objects.select_for_update().get_or_create(pk=1)[0]
