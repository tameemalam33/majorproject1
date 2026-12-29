"""Validate and store sanitized public doctor profile photos."""
import warnings
from io import BytesIO
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError


PHOTO_BUCKET = "profile-photos"
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 20_000_000
MAX_PHOTO_DIMENSION = 8192


class DoctorPhotoError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def sanitized_webp(upload):
    if not upload or not upload.size or upload.size > MAX_PHOTO_BYTES:
        raise DoctorPhotoError("invalid_size")
    raw = upload.read(MAX_PHOTO_BYTES + 1)
    if not raw or len(raw) > MAX_PHOTO_BYTES:
        raise DoctorPhotoError("invalid_size")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            source = Image.open(BytesIO(raw))
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise DoctorPhotoError("unsupported_image")
            if (source.width > MAX_PHOTO_DIMENSION or source.height > MAX_PHOTO_DIMENSION
                    or source.width * source.height > MAX_PHOTO_PIXELS):
                raise DoctorPhotoError("invalid_dimensions")
            source.verify()
            source = Image.open(BytesIO(raw))
            image = ImageOps.exif_transpose(source)
            image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            output = BytesIO()
            image.save(output, format="WEBP", quality=84, method=5)
            result = output.getvalue()
    except DoctorPhotoError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise DoctorPhotoError("invalid_image") from None
    if not result or len(result) > MAX_PHOTO_BYTES:
        raise DoctorPhotoError("invalid_size")
    return result


def owned_photo_path(raw_url, user_id):
    if not raw_url or not user_id or not settings.SUPABASE_URL:
        return ""
    try:
        base = urlsplit(settings.SUPABASE_URL)
        candidate = urlsplit(raw_url)
        path = unquote(candidate.path)
        prefix = f"/storage/v1/object/public/{PHOTO_BUCKET}/{user_id}/"
        name = path[len(prefix):] if path.startswith(prefix) else ""
        if (base.scheme != "https" or candidate.scheme != "https" or candidate.netloc.lower() != base.netloc.lower()
                or candidate.username or candidate.password or candidate.fragment or not name or "/" in name
                or name in {".", ".."} or not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))):
            return ""
        return f"{user_id}/{name}"
    except (TypeError, ValueError):
        return ""


def upload_photo(upload, user_id):
    if not settings.SUPABASE_URL or not settings.SUPABASE_SECRET_KEY:
        raise DoctorPhotoError("storage_unavailable")
    encoded = sanitized_webp(upload)
    path = f"{user_id}/doctor-{uuid4().hex}.webp"
    try:
        # Resolve lazily to avoid the Django views module import cycle.
        from .views import get_supabase_admin_client

        storage = get_supabase_admin_client().storage.from_(PHOTO_BUCKET)
        storage.upload(path, encoded, {"content-type": "image/webp", "cache-control": "3600", "x-upsert": "false"})
        public_url = storage.get_public_url(path)
    except Exception:
        raise DoctorPhotoError("storage_unavailable") from None
    if not isinstance(public_url, str) or owned_photo_path(public_url, user_id) != path:
        try:
            storage.remove([path])
        except Exception:
            pass
        raise DoctorPhotoError("storage_unavailable")
    return path, public_url


def delete_photo(path, user_id):
    prefix = f"{user_id}/" if user_id else ""
    name = path[len(prefix):] if prefix and isinstance(path, str) and path.startswith(prefix) else ""
    if (not name or "/" in name or name in {".", ".."}
            or not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
            or not settings.SUPABASE_URL or not settings.SUPABASE_SECRET_KEY):
        raise DoctorPhotoError("storage_unavailable")
    try:
        from .views import get_supabase_admin_client

        get_supabase_admin_client().storage.from_(PHOTO_BUCKET).remove([path])
    except Exception:
        raise DoctorPhotoError("storage_unavailable") from None
