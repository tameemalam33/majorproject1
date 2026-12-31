from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, ExpressionWrapper, F, FloatField, Prefetch, Q, Value
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .clinical_services import log_audit_event
from .models import (
    Appointment, DoctorProfile, HealthcareStory, NurseProfile, Organization,
    OrganizationMembership, User,
)
from .homecare_models import HomeCareVisit
from .patient_hub_models import AppointmentFeedback
from .platform_models import PlatformPermission
from .platform_access import require_platform
from .community_models import CommunityBookmark, CommunityComment, CommunityReaction, CommunityReport, PublicHealthcareReview
from .publishing_services import visible_healthcare_stories
from .serializers import HealthcareStorySerializer, StoryWriteSerializer
from .views import get_active_local_user, invalid_clinical_payload


def _actor(request):
    return get_active_local_user(request)


def _story_visible(story_id):
    return visible_healthcare_stories(HealthcareStory.objects.filter(pk=story_id)).first()


def _public_story_row(story, user=None, liked_ids=None, bookmarked_ids=None):
    author_profile_id = None
    if story.author_id:
        try:
            if story.author.role == User.Role.NURSE and story.author.nurse_profile.public_profile_visible and story.author.nurse_profile.is_verified:
                author_profile_id = story.author.nurse_profile.pk
            elif story.author.role == User.Role.DOCTOR and story.author.doctor_profile.is_verified:
                author_profile_id = story.author.doctor_profile.pk
        except (NurseProfile.DoesNotExist, DoctorProfile.DoesNotExist):
            author_profile_id = None
    return {
        "id": story.pk, "title": story.title, "description": story.description,
        "category": story.category, "cover_image_url": story.cover_image_url,
        "organization": ({"id": story.organization_id, "name": story.organization.name,
                          "city": story.organization.city} if story.organization_id else None),
        "author": ({"id": story.author_id, "profile_id": author_profile_id,
                    "name": story.author.get_full_name() or story.author.username, "role": story.author.role} if story.author_id else None),
        "published_at": story.published_at,
        "likes": story.community_like_count, "comments": story.community_comment_count,
        "liked": story.pk in liked_ids if liked_ids is not None else bool(user and CommunityReaction.objects.filter(story=story, user=user).exists()),
        "bookmarked": story.pk in bookmarked_ids if bookmarked_ids is not None else bool(user and CommunityBookmark.objects.filter(story=story, user=user).exists()),
    }


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def community_feed(request):
    stories = visible_healthcare_stories(HealthcareStory.objects.select_related(
        "organization", "author", "author__doctor_profile", "author__nurse_profile"))
    search = request.query_params.get("search", "").strip()[:120]
    category = request.query_params.get("category", "").strip().upper()
    if search:
        stories = stories.filter(Q(title__icontains=search) | Q(description__icontains=search) |
                                 Q(organization__name__icontains=search) | Q(author__first_name__icontains=search) |
                                 Q(author__last_name__icontains=search))
    if category:
        stories = stories.filter(category=category)
    organization_id = request.query_params.get("organization_id", "").strip()
    organization_name = request.query_params.get("organization", "").strip()[:120]
    if organization_id:
        if not organization_id.isdecimal():
            return Response({"error": "organization_id must be a numeric identifier."}, status=400)
        stories = stories.filter(organization_id=int(organization_id))
    if organization_name:
        stories = stories.filter(organization__name__icontains=organization_name)
    stories = stories.annotate(
        community_like_count=Count("reactions", distinct=True),
        community_comment_count=Count("community_comments", filter=Q(community_comments__is_active=True), distinct=True),
    )
    if request.query_params.get("sort") == "popular":
        stories = stories.order_by("-community_like_count", "-community_comment_count", "-published_at", "-pk")
    else:
        stories = stories.order_by("-published_at", "-pk")
    try:
        page = max(1, int(request.query_params.get("page", "1")))
        size = min(50, max(1, int(request.query_params.get("page_size", "12"))))
    except ValueError:
        return Response({"error": "Page and page_size must be positive integers."}, status=400)
    count = stories.count()
    actor, auth_error = _actor(request) if request.headers.get("Authorization") else (None, None)
    if auth_error:
        return auth_error
    rows = list(stories[(page - 1) * size:page * size])
    story_ids = [row.pk for row in rows]
    liked_ids = set(CommunityReaction.objects.filter(user=actor, story_id__in=story_ids).values_list("story_id", flat=True)) if actor else set()
    bookmarked_ids = set(CommunityBookmark.objects.filter(user=actor, story_id__in=story_ids).values_list("story_id", flat=True)) if actor else set()
    return Response({"count": count, "page": page, "page_size": size,
                     "has_next": page * size < count, "has_previous": page > 1,
                     "results": [_public_story_row(row, actor, liked_ids, bookmarked_ids) for row in rows]})


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@transaction.atomic
def professional_articles(request):
    actor, error = _actor(request)
    if error:
        return error
    profile = None
    if actor.role == User.Role.DOCTOR:
        profile = DoctorProfile.objects.filter(user=actor, is_verified=True).first()
    elif actor.role == User.Role.NURSE:
        profile = NurseProfile.objects.filter(user=actor, is_verified=True).first()
    if profile is None:
        return Response({"error": "A verified doctor or nurse account is required."}, status=403)
    if request.method == "GET":
        rows = HealthcareStory.objects.filter(author=actor, organization__isnull=True).order_by("-updated_at")
        return Response({"articles": HealthcareStorySerializer(rows, many=True).data})
    payload = StoryWriteSerializer(data=request.data)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    data = payload.validated_data
    if data.get("category", HealthcareStory.Category.EDUCATIONAL_CONTENT) != HealthcareStory.Category.EDUCATIONAL_CONTENT:
        return Response({"error": "Verified professionals may publish educational articles only."}, status=400)
    if data.get("status", HealthcareStory.Status.DRAFT) != HealthcareStory.Status.DRAFT:
        return Response({"error": "Save a draft before requesting review."}, status=400)
    story = HealthcareStory.objects.create(author=actor, organization=None,
        category=HealthcareStory.Category.EDUCATIONAL_CONTENT, **{k: v for k, v in data.items() if k not in {"status", "category"}})
    return Response({"message": "Draft created.", "story": HealthcareStorySerializer(story).data}, status=201)


@api_view(["PATCH", "DELETE"])
@permission_classes([AllowAny])
@transaction.atomic
def professional_article_detail(request, story_id):
    actor, error = _actor(request)
    if error:
        return error
    story = HealthcareStory.objects.select_for_update().filter(pk=story_id, author=actor, organization__isnull=True).first()
    if story is None:
        return Response({"error": "Article not found."}, status=404)
    if story.status in (HealthcareStory.Status.PUBLISHED, HealthcareStory.Status.ARCHIVED):
        return Response({"error": "Published or archived articles cannot be edited or removed."}, status=409)
    if request.method == "DELETE":
        story.status = HealthcareStory.Status.ARCHIVED
        story.is_active = False
        story.save(update_fields=["status", "is_active", "updated_at"])
        return Response({"message": "Article archived."})
    payload = StoryWriteSerializer(data=request.data, partial=True)
    if not payload.is_valid():
        return invalid_clinical_payload(payload)
    data = payload.validated_data
    expected = data.pop("expected_version", None)
    if expected:
        parsed_version = expected if hasattr(expected, "tzinfo") else (parse_datetime(expected) if isinstance(expected, str) else None)
        if parsed_version is None or story.updated_at != parsed_version:
            return Response({"error": "The article changed. Reload it before saving."}, status=409)
    desired = data.pop("status", None)
    if data.get("category", HealthcareStory.Category.EDUCATIONAL_CONTENT) != HealthcareStory.Category.EDUCATIONAL_CONTENT:
        return Response({"error": "Professional articles must remain educational content."}, status=400)
    for key, value in data.items():
        setattr(story, key, value)
    if desired == HealthcareStory.Status.PENDING_REVIEW:
        story.status = HealthcareStory.Status.PENDING_REVIEW
        story.published_at = None
        story.moderated_by = None
        story.moderation_notes = ""
    elif desired not in (None, HealthcareStory.Status.DRAFT):
        return Response({"error": "Articles can be saved as drafts or submitted for review."}, status=400)
    story.save()
    return Response({"message": "Article submitted for review." if desired == HealthcareStory.Status.PENDING_REVIEW else "Draft saved.",
                     "story": HealthcareStorySerializer(story).data})


@api_view(["GET", "POST", "DELETE"])
@permission_classes([AllowAny])
@transaction.atomic
def community_reaction(request, story_id):
    actor, error = _actor(request)
    if error:
        return error
    story = _story_visible(story_id)
    if story is None:
        return Response({"error": "Published content not found."}, status=404)
    if request.method == "GET":
        liked = CommunityReaction.objects.filter(story=story, user=actor).exists()
    elif request.method == "POST":
        CommunityReaction.objects.get_or_create(story=story, user=actor)
        liked = True
    else:
        CommunityReaction.objects.filter(story=story, user=actor).delete()
        liked = False
    return Response({"liked": liked, "count": CommunityReaction.objects.filter(story=story).count()})


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@transaction.atomic
def community_comments(request, story_id):
    story = _story_visible(story_id)
    if story is None:
        return Response({"error": "Published content not found."}, status=404)
    if request.method == "GET":
        comments = CommunityComment.objects.filter(story=story, is_active=True, parent__isnull=True).select_related("author").prefetch_related("replies__author")[:100]
        data = [{"id": c.pk, "author": c.author.get_full_name() or c.author.username, "body": c.body,
                 "created_at": c.created_at, "replies": [{"id": r.pk, "author": r.author.get_full_name() or r.author.username,
                 "body": r.body, "created_at": r.created_at} for r in c.replies.filter(is_active=True)[:50]]} for c in comments]
        return Response({"comments": data})
    actor, error = _actor(request)
    if error:
        return error
    body = request.data.get("body")
    if not isinstance(body, str) or not body.strip() or len(body.strip()) > 2000:
        return Response({"error": "Comments must contain 1 to 2,000 characters."}, status=400)
    if CommunityComment.objects.filter(author=actor, created_at__gte=timezone.now() - timedelta(minutes=1)).count() >= 5:
        return Response({"error": "Please wait before posting another comment."}, status=429)
    parent_id = request.data.get("parent_id")
    parent = None
    if parent_id:
        parent = CommunityComment.objects.filter(pk=parent_id, story=story, is_active=True, parent__isnull=True).first()
        if parent is None:
            return Response({"error": "Reply target not found."}, status=400)
    comment = CommunityComment.objects.create(story=story, author=actor, parent=parent, body=body.strip())
    return Response({"id": comment.pk, "body": comment.body, "created_at": comment.created_at}, status=201)


@api_view(["PATCH", "DELETE"])
@permission_classes([AllowAny])
@transaction.atomic
def community_comment_detail(request, comment_id):
    actor, error = _actor(request)
    if error:
        return error
    comment = CommunityComment.objects.select_for_update().filter(pk=comment_id, is_active=True).first()
    if comment is None or _story_visible(comment.story_id) is None:
        return Response({"error": "Comment not found."}, status=404)
    if comment.author_id != actor.pk:
        return Response({"error": "Only the comment author may edit or remove this comment."}, status=403)
    if request.method == "DELETE":
        comment.is_active = False
        comment.save(update_fields=["is_active", "updated_at"])
        return Response({"message": "Comment removed."})
    body = request.data.get("body")
    if not isinstance(body, str) or not body.strip() or len(body.strip()) > 2000:
        return Response({"error": "Comments must contain 1 to 2,000 characters."}, status=400)
    comment.body = body.strip()
    comment.save(update_fields=["body", "updated_at"])
    return Response({"id": comment.pk, "body": comment.body, "updated_at": comment.updated_at})


@api_view(["GET", "POST", "DELETE"])
@permission_classes([AllowAny])
@transaction.atomic
def community_bookmark(request, story_id):
    actor, error = _actor(request)
    if error:
        return error
    story = _story_visible(story_id)
    if story is None:
        return Response({"error": "Published content not found."}, status=404)
    if request.method == "GET":
        rows = CommunityBookmark.objects.filter(user=actor).select_related("story")
        return Response({"story_ids": list(rows.values_list("story_id", flat=True))})
    if request.method == "POST":
        CommunityBookmark.objects.get_or_create(story=story, user=actor)
        saved = True
    else:
        CommunityBookmark.objects.filter(story=story, user=actor).delete()
        saved = False
    return Response({"bookmarked": saved})


@api_view(["POST"])
@permission_classes([AllowAny])
def community_report(request):
    actor, error = _actor(request)
    if error:
        return error
    reason = request.data.get("reason")
    if reason not in CommunityReport.Reason.values:
        return Response({"error": "Choose a valid report reason."}, status=400)
    story_id, comment_id = request.data.get("story_id"), request.data.get("comment_id")
    if bool(story_id) == bool(comment_id):
        return Response({"error": "Report one published story or active comment."}, status=400)
    story = _story_visible(story_id) if story_id else None
    comment = CommunityComment.objects.filter(pk=comment_id, is_active=True).first() if comment_id else None
    if comment and _story_visible(comment.story_id):
        story = comment.story
    if story is None:
        return Response({"error": "Published content not found."}, status=404)
    details = request.data.get("details", "")
    if not isinstance(details, str) or len(details) > 1200:
        return Response({"error": "Report details are limited to 1,200 characters."}, status=400)
    report = CommunityReport.objects.create(reporter=actor, story=story if comment is None else None, comment=comment,
        reason=reason, details=details.strip())
    return Response({"id": report.pk, "status": report.status}, status=201)


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@transaction.atomic
def community_moderation(request):
    actor, error = require_platform(request, PlatformPermission.MODERATION, lock=request.method == "POST")
    if error:
        return error
    if request.method == "GET":
        stories = HealthcareStory.objects.filter(status=HealthcareStory.Status.PENDING_REVIEW).select_related("author", "organization").order_by("created_at")
        reports = CommunityReport.objects.filter(status=CommunityReport.Status.OPEN).order_by("created_at")
        reviews = PublicHealthcareReview.objects.filter(status=PublicHealthcareReview.Status.PENDING_REVIEW).select_related("patient", "doctor__user", "nurse__user", "organization").order_by("created_at")
        return Response({"stories": HealthcareStorySerializer(stories[:100], many=True).data,
                         "reviews": [{"id": r.pk, "rating": r.rating, "body": r.body, "patient": r.patient.get_full_name() or r.patient.username,
                                      "target": (r.doctor.user.get_full_name() if r.doctor_id else r.nurse.user.get_full_name() if r.nurse_id else r.organization.name),
                                      "created_at": r.created_at} for r in reviews[:100]],
                         "reports": [{"id": r.pk, "reason": r.reason, "details": r.details, "story_id": r.story_id,
                                      "comment_id": r.comment_id, "created_at": r.created_at} for r in reports[:100]]})
    kind, target_id, action, reason = (request.data.get(k) for k in ("kind", "id", "action", "reason"))
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1200:
        return Response({"error": "A moderation reason of up to 1,200 characters is required."}, status=400)
    if kind == "story":
        story = HealthcareStory.objects.select_for_update().filter(pk=target_id, status=HealthcareStory.Status.PENDING_REVIEW, is_active=True).first()
        if not story or action not in ("APPROVE", "REJECT"):
            return Response({"error": "Pending story and valid decision required."}, status=404)
        if action == "APPROVE":
            from .publishing_services import publication_error
            if publication_error(story):
                return Response({"error": publication_error(story)}, status=400)
            story.status = HealthcareStory.Status.PUBLISHED
            story.published_at = timezone.now()
        else:
            story.status = HealthcareStory.Status.REJECTED
        story.moderated_by, story.moderation_notes = actor, reason.strip()
        story.save()
        log_audit_event(AuditLogAction.STORY_MODERATE, actor=actor, organization=story.organization,
                        target_model="HealthcareStory", target_id=str(story.pk), request=request,
                        details={"moderation_action": action})
        return Response({"status": story.status})
    if kind == "report":
        report = CommunityReport.objects.select_for_update().filter(pk=target_id, status=CommunityReport.Status.OPEN).first()
        if not report or action not in ("DISMISS", "ACTION"):
            return Response({"error": "Open report and valid decision required."}, status=404)
        report.status = CommunityReport.Status.ACTIONED if action == "ACTION" else CommunityReport.Status.DISMISSED
        report.moderator, report.moderation_reason = actor, reason.strip()
        report.save()
        if action == "ACTION" and report.comment_id:
            CommunityComment.objects.filter(pk=report.comment_id).update(is_active=False, moderated_by=actor, moderation_reason=reason.strip())
        if action == "ACTION" and report.story_id:
            HealthcareStory.objects.filter(pk=report.story_id).update(status=HealthcareStory.Status.ARCHIVED, is_active=False, moderated_by=actor, moderation_notes=reason.strip())
        log_audit_event(AuditLogAction.STORY_MODERATE, actor=actor, target_model="CommunityReport", target_id=str(report.pk), request=request,
                        details={"moderation_action": "TAKE_DOWN" if action == "ACTION" else "REJECT"})
        return Response({"status": report.status})
    if kind == "review":
        review = PublicHealthcareReview.objects.select_for_update().filter(pk=target_id, status=PublicHealthcareReview.Status.PENDING_REVIEW).first()
        if not review or action not in ("APPROVE", "REJECT"):
            return Response({"error": "Pending review and valid decision required."}, status=404)
        review.status = PublicHealthcareReview.Status.PUBLISHED if action == "APPROVE" else PublicHealthcareReview.Status.REJECTED
        review.moderated_by, review.moderation_reason = actor, reason.strip()
        review.save()
        log_audit_event(AuditLogAction, actor=actor, organization=review.organization,
                        target_model="PublicHealthcareReview", target_id=str(review.pk), request=request,
                        details={"moderation_action": action})
        return Response({"status": review.status})
    return Response({"error": "Unknown moderation item."}, status=400)


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
@transaction.atomic
def public_healthcare_reviews(request):
    if request.method == "GET":
        rows = PublicHealthcareReview.objects.filter(status=PublicHealthcareReview.Status.PUBLISHED).select_related(
            "patient", "doctor__user", "nurse__user", "organization")
        target_kind = request.query_params.get("target", "")
        target_id = request.query_params.get("target_id", "")
        if target_kind not in {"doctor", "nurse", "organization"} or not target_id.isdecimal():
            return Response({"error": "A valid target and target_id are required."}, status=400)
        target_id = int(target_id)
        target_rows = rows.filter(**{f"{target_kind}_id": target_id})[:100]
        visible = [{"id": r.pk, "rating": r.rating, "body": r.body,
            "author": "Verified patient", "created_at": r.created_at} for r in target_rows]
        old = AppointmentFeedback.objects.filter(appointment__status=Appointment.Status.COMPLETED)
        if target_kind == "doctor":
            old = old.filter(appointment__doctor_id=target_id)
        elif target_kind == "organization":
            old = old.filter(appointment__organization_id=target_id)
        else:
            old = old.none()
        legacy = old.aggregate(count=Count("pk"), average=Avg(ExpressionWrapper(
            (F("service_rating") + F("waiting_rating") + F("professionalism_rating")) / Value(3.0),
            output_field=FloatField(),
        )))
        legacy_average = legacy["average"]
        public_average = PublicHealthcareReview.objects.filter(status=PublicHealthcareReview.Status.PUBLISHED,
            **{f"{target_kind}_id": target_id}).aggregate(average=Avg("rating"))["average"]
        public_count = PublicHealthcareReview.objects.filter(status=PublicHealthcareReview.Status.PUBLISHED,
            **{f"{target_kind}_id": target_id}).count()
        total = (legacy["count"] or 0) + public_count
        rating_average = None if not total else ((float(legacy_average or 0) * (legacy["count"] or 0) + float(public_average or 0) * public_count) / total)
        return Response({"reviews": visible, "rating_count": total,
                         "rating_average": round(rating_average, 1) if rating_average is not None else None})
    actor, error = _actor(request)
    if error:
        return error
    if actor.role != User.Role.PATIENT:
        return Response({"error": "Only patients can review completed care."}, status=403)
    try:
        appointment_id = int(request.data.get("appointment_id"))
        rating = int(request.data.get("rating"))
    except (TypeError, ValueError):
        return Response({"error": "Completed appointment and 1 to 5 rating are required."}, status=400)
    if rating < 1 or rating > 5:
        return Response({"error": "Ratings must be between 1 and 5."}, status=400)
    appointment = Appointment.objects.filter(pk=appointment_id, patient=actor, status=Appointment.Status.COMPLETED).select_related("doctor", "organization").first()
    if appointment is None:
        return Response({"error": "A completed appointment belonging to you is required."}, status=403)
    target_kind, target_id = request.data.get("target"), request.data.get("target_id")
    target = {"doctor": None, "nurse": None, "organization": None}
    if target_kind == "doctor" and str(target_id) == str(appointment.doctor_id):
        target["doctor"] = appointment.doctor
    elif target_kind == "organization" and str(target_id) == str(appointment.organization_id):
        target["organization"] = appointment.organization
    elif target_kind == "nurse":
        visit = HomeCareVisit.objects.filter(clinical_appointment=appointment, patient=actor, state=HomeCareVisit.State.COMPLETED,
            current_assignment__professional__role=User.Role.NURSE, current_assignment__professional__nurse_profile__pk=target_id).select_related("current_assignment__professional").first()
        if visit:
            target["nurse"] = visit.current_assignment.professional.nurse_profile
    if not any(target.values()):
        return Response({"error": "The selected professional or organization did not provide this completed care."}, status=403)
    body = request.data.get("body", "")
    if not isinstance(body, str) or len(body) > 2000:
        return Response({"error": "Review text is limited to 2,000 characters."}, status=400)
    if request.data.get("public_consent_confirmed") is not True:
        return Response({"error": "Confirm that your review may be shown publicly without your identity."}, status=400)
    target_filter = {f"{target_kind}_id": target_id}
    existing = PublicHealthcareReview.objects.select_for_update().filter(
        appointment=appointment, patient=actor, **target_filter,
    ).first()
    if existing:
        if existing.status != PublicHealthcareReview.Status.REJECTED:
            return Response({"error": "A review for this completed interaction already exists."}, status=409)
        existing.rating, existing.body = rating, body.strip()
        existing.public_consent_confirmed = True
        existing.status = PublicHealthcareReview.Status.PENDING_REVIEW
        existing.moderated_by = None
        existing.moderation_reason = ""
        existing.save(update_fields=["rating", "body", "public_consent_confirmed", "status", "moderated_by", "moderation_reason", "updated_at"])
        return Response({"id": existing.pk, "status": existing.status}, status=200)
    try:
        with transaction.atomic():
            review = PublicHealthcareReview.objects.create(appointment=appointment, patient=actor, rating=rating,
                body=body.strip(), public_consent_confirmed=True, **target)
    except IntegrityError:
        return Response({"error": "A review for this completed interaction already exists."}, status=409)
    return Response({"id": review.pk, "status": review.status}, status=201)


@api_view(["GET"])
@permission_classes([AllowAny])
@never_cache
def patient_public_review_eligibility(request):
    actor, error = get_active_local_user(request, User.Role.PATIENT)
    if error:
        return error
    appointments = Appointment.objects.filter(patient=actor, status=Appointment.Status.COMPLETED).select_related(
        "doctor__user", "organization", "home_care_visit__current_assignment__professional__nurse_profile")[:100]
    review_rows = PublicHealthcareReview.objects.filter(patient=actor)
    reviewed = set(review_rows.exclude(status=PublicHealthcareReview.Status.REJECTED).values_list("appointment_id", "doctor_id", "nurse_id", "organization_id"))
    items = []
    for appointment in appointments:
        targets = [{"type": "doctor", "id": appointment.doctor_id, "name": appointment.doctor.user.get_full_name() or appointment.doctor.user.username},
                   {"type": "organization", "id": appointment.organization_id, "name": appointment.organization.name}]
        visit = getattr(appointment, "home_care_visit", None)
        assignment = visit.current_assignment if visit and visit.state == HomeCareVisit.State.COMPLETED else None
        professional = assignment.professional if assignment else None
        nurse_profile = getattr(professional, "nurse_profile", None) if professional and professional.role == User.Role.NURSE else None
        if nurse_profile and nurse_profile.is_verified:
            targets.append({"type": "nurse", "id": nurse_profile.pk, "name": professional.get_full_name() or professional.username})
        available = [target for target in targets if (appointment.pk,
            target["id"] if target["type"] == "doctor" else None,
            target["id"] if target["type"] == "nurse" else None,
            target["id"] if target["type"] == "organization" else None) not in reviewed]
        if available:
            items.append({"appointment_id": appointment.pk, "date": appointment.appointment_date,
                          "targets": available})
    submitted = [{"id": row.pk, "appointment_id": row.appointment_id, "target": "doctor" if row.doctor_id else "nurse" if row.nurse_id else "organization",
                  "target_id": row.doctor_id or row.nurse_id or row.organization_id, "rating": row.rating,
                  "status": row.status, "moderation_reason": row.moderation_reason, "created_at": row.created_at}
                 for row in review_rows.order_by("-created_at")[:100]]
    return Response({"eligible_interactions": items, "submitted_reviews": submitted})


@api_view(["GET", "PATCH"])
@permission_classes([AllowAny])
@transaction.atomic
def public_nurses(request):
    if request.method == "PATCH":
        actor, error = _actor(request)
        if error:
            return error
        if actor.role != User.Role.NURSE:
            return Response({"error": "Nurse account required."}, status=403)
        profile = NurseProfile.objects.filter(user=actor, is_verified=True).first()
        if profile is None or type(request.data.get("public_profile_visible")) is not bool:
            return Response({"error": "A verified nurse and boolean visibility setting are required."}, status=400)
        profile.public_profile_visible = request.data["public_profile_visible"]
        profile.save(update_fields=["public_profile_visible"])
        return Response({"public_profile_visible": profile.public_profile_visible})
    rows = NurseProfile.objects.filter(is_verified=True, public_profile_visible=True, user__is_active=True,
        user__role=User.Role.NURSE, user__organization_memberships__is_active=True,
        user__organization_memberships__role=OrganizationMembership.MembershipRole.NURSE,
        user__organization_memberships__organization__verification_status=Organization.VerificationStatus.APPROVED).select_related("user").prefetch_related(Prefetch(
            "user__organization_memberships",
            queryset=OrganizationMembership.objects.filter(is_active=True, role=OrganizationMembership.MembershipRole.NURSE,
                organization__verification_status=Organization.VerificationStatus.APPROVED).select_related("organization"),
            to_attr="public_nurse_memberships",
        )).distinct()
    data = [{"id": n.pk, "name": n.user.get_full_name() or n.user.username, "qualification": n.qualification,
             "experience_years": n.experience_years,
             "specialties": [],
             "organizations": [{"organization_id": membership.organization_id, "organization__name": membership.organization.name}
                 for membership in n.user.public_nurse_memberships]}
            for n in rows[:100]]
    return Response({"nurses": data})


@api_view(["GET"])
@permission_classes([AllowAny])
@never_cache
def public_nurse_detail(request, nurse_id):
    nurse = NurseProfile.objects.filter(pk=nurse_id, is_verified=True, public_profile_visible=True,
        user__is_active=True, user__role=User.Role.NURSE,
        user__organization_memberships__is_active=True,
        user__organization_memberships__role=OrganizationMembership.MembershipRole.NURSE,
        user__organization_memberships__organization__verification_status=Organization.VerificationStatus.APPROVED).select_related("user").distinct().first()
    if nurse is None:
        return Response({"error": "Public verified nurse profile not found."}, status=404)
    memberships = nurse.user.organization_memberships.filter(is_active=True, role=OrganizationMembership.MembershipRole.NURSE,
        organization__verification_status=Organization.VerificationStatus.APPROVED).select_related("organization")
    articles = visible_healthcare_stories(HealthcareStory.objects.filter(author=nurse.user).select_related("organization", "author"))[:20]
    reviews = PublicHealthcareReview.objects.filter(nurse=nurse, status=PublicHealthcareReview.Status.PUBLISHED)
    aggregate = reviews.aggregate(average=Avg("rating"), count=Count("id"))
    return Response({"id": nurse.pk, "name": nurse.user.get_full_name() or nurse.user.username,
        "qualification": nurse.qualification, "experience_years": nurse.experience_years, "is_verified": True,
        "organizations": [{"id": m.organization_id, "name": m.organization.name, "city": m.organization.city} for m in memberships],
        "articles": [{"id": s.pk, "title": s.title, "published_at": s.published_at} for s in articles],
        "rating_average": round(float(aggregate["average"]), 1) if aggregate["average"] is not None else None,
        "rating_count": aggregate["count"]})


from .models import AuditLog
AuditLogAction = AuditLog.Action.STORY_MODERATE
