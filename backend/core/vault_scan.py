"""Scan private Vault objects on a local ClamAV socket and attest immutable bytes."""
import socket
from datetime import timedelta
from hashlib import sha256
from pathlib import PurePosixPath
from struct import pack
from time import monotonic
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .clinical_services import log_audit_event
from .models import AuditLog, MedicalDocument
from .vault_services import MAX_UPLOAD_SIZE, FILE_TYPES
from .vault_storage import VaultStorageError, open_vault_object


SCAN_LIMIT = 10
SCAN_TIMEOUT = 60
SCAN_LEASE = timedelta(minutes=5)
MAX_VERDICT_BYTES = 4096


class ScanError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def scanner_socket_path():
    path = settings.VAULT_CLAMD_SOCKET
    if not path or not PurePosixPath(path).is_absolute() or "\x00" in path:
        raise ScanError("scanner_unconfigured")
    return path


def scan_with_clamd(chunks, path):
    """Submit bounded anonymous bytes and interpret only a complete, known reply."""
    deadline = monotonic() + SCAN_TIMEOUT

    def set_remaining(connection):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ScanError("scanner_timeout")
        connection.settimeout(remaining)

    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            set_remaining(connection)
            connection.connect(path)
            set_remaining(connection)
            connection.sendall(b"zINSTREAM\0")
            transferred = 0
            for chunk in chunks:
                transferred += len(chunk)
                if not chunk or transferred > MAX_UPLOAD_SIZE:
                    raise ScanError("invalid_content")
                set_remaining(connection)
                connection.sendall(pack(">I", len(chunk)) + chunk)
            if not transferred:
                raise ScanError("invalid_content")
            set_remaining(connection)
            connection.sendall(pack(">I", 0))
            response = bytearray()
            while b"\x00" not in response and len(response) < MAX_VERDICT_BYTES:
                set_remaining(connection)
                part = connection.recv(MAX_VERDICT_BYTES - len(response))
                if not part:
                    break
                response.extend(part)
    except TimeoutError:
        raise ScanError("scanner_timeout") from None
    except (OSError, AttributeError):
        raise ScanError("scanner_unavailable") from None

    if response == b"stream: OK\0":
        return True
    if response.startswith(b"stream: ") and response.endswith(b" FOUND\0") and response.count(b"\x00") == 1:
        return False
    raise ScanError("scanner_invalid_reply")


def due_documents(now):
    return MedicalDocument.objects.filter(
        scan_status=MedicalDocument.ScanStatus.PENDING, scan_next_attempt_at__lte=now, is_archived=False,
    )


@transaction.atomic
def claim_scan():
    now = timezone.now()
    document = due_documents(now).select_for_update(skip_locked=True).order_by("scan_next_attempt_at", "pk").first()
    if document is not None:
        document.scan_attempts += 1
        document.scan_next_attempt_at = now + SCAN_LEASE
        document.scan_claim = uuid4()
        document.save(update_fields=["scan_attempts", "scan_next_attempt_at", "scan_claim"])
    return document


def scan_document(document, path):
    if not 0 < document.file_size <= MAX_UPLOAD_SIZE:
        raise ScanError("invalid_content")
    signature = FILE_TYPES.get("." + document.storage_path.rpartition(".")[2], (None, b""))[1]
    digests = []
    full_digest = sha256()
    stream = open_vault_object(document)

    def checked_chunks():
        for chunk in stream.chunks():
            if not digests and not chunk.startswith(signature):
                raise ScanError("invalid_content")
            full_digest.update(chunk)
            digests.append(sha256(chunk).hexdigest())
            yield chunk

    try:
        passed = scan_with_clamd(checked_chunks(), path)
    finally:
        stream.close()

    scanned_digest = full_digest.hexdigest()
    if document.scan_source_sha256 and document.scan_source_sha256 != scanned_digest:
        raise ScanError("invalid_content")
    if not passed:
        raise ScanError("scanner_flagged")
    return scanned_digest, digests


@transaction.atomic
def finish_scan(document, *, result, failure=""):
    now = timezone.now()
    # The compare-and-set discards late replies after lease expiry, reclaim or archive.
    claimed = MedicalDocument.objects.filter(
        pk=document.pk, is_archived=False, scan_status=MedicalDocument.ScanStatus.PENDING,
        scan_claim=document.scan_claim, scan_next_attempt_at__gt=now,
    )
    updates = {"scan_claim": None, "scan_error": failure}
    action = None
    if result is not None:
        source_digest, chunk_digests = result
        updates.update(
            scan_status=MedicalDocument.ScanStatus.CLEAN, scan_source_sha256=source_digest,
            scan_chunk_digests=chunk_digests, scan_next_attempt_at=None, scan_checked_at=now,
        )
        action = AuditLog.Action.DOCUMENT_SCAN_CLEAN
    elif failure in {"invalid_content", "invalid_path", "invalid_response", "scanner_flagged"}:
        updates.update(scan_status=MedicalDocument.ScanStatus.QUARANTINED, scan_next_attempt_at=None, scan_checked_at=now)
        action = AuditLog.Action.DOCUMENT_SCAN_QUARANTINE
    else:
        retry_minutes = min(2 ** min(document.scan_attempts, 6), 60)
        updates["scan_next_attempt_at"] = now + timedelta(minutes=retry_minutes)
    if not claimed.update(**updates):
        return "discarded"
    if action is not None:
        log_audit_event(action, target_model="MedicalDocument", target_id=document.pk)
    if result is not None:
        return "clean"
    return "quarantined" if action else "deferred"


def process_vault_scans(path, limit):
    totals = dict(clean=0, quarantined=0, deferred=0, discarded=0)
    for _ in range(limit):
        document = claim_scan()
        if document is None:
            break
        try:
            result = scan_document(document, path)
        except (ScanError, VaultStorageError) as error:
            result = None
            failure = error.code
        else:
            failure = ""
        outcome = finish_scan(document, result=result, failure=failure)
        totals[outcome] += 1
        if failure in {"scanner_timeout", "scanner_unavailable", "scanner_invalid_reply", "bucket_not_private", "unavailable"}:
            break
    return totals
