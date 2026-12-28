from hashlib import sha256
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.utils import timezone

from .models import MedicalDocument
from .test_phase_51b import Phase51BFixtures
from .vault_scan import ScanError, claim_scan, finish_scan, scan_document, scan_with_clamd


class VaultScanLifecycleTests(Phase51BFixtures, TestCase):
    def document(self, **fields):
        content = b"%PDF-1.4 synthetic scan fixture"
        values = {
            "patient": self.patient,
            "title": "Synthetic scan fixture",
            "storage_path": f"vault/{self.patient.supabase_uid}/scan-fixture.pdf",
            "file_name": "scan-fixture.pdf",
            "file_type": "application/pdf",
            "file_size": len(content),
        }
        values.update(fields)
        return MedicalDocument.objects.create(**values)

    def test_clamd_protocol_accepts_only_complete_clean_verdict(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.recv.return_value = b"stream: OK\0"
        with patch("core.vault_scan.socket.AF_UNIX", 1, create=True), patch(
            "core.vault_scan.socket.socket", return_value=connection,
        ):
            self.assertTrue(scan_with_clamd([b"%PDF-test"], "/synthetic/clamd.sock"))
        sent = b"".join(call.args[0] for call in connection.sendall.call_args_list)
        self.assertIn(b"zINSTREAM\0", sent)
        self.assertTrue(sent.endswith(b"\0\0\0\0"))

    def test_clamd_protocol_rejects_invalid_or_truncated_verdict(self):
        for reply in (b"", b"stream: MAYBE\0", b"stream: OK"):
            connection = MagicMock()
            connection.__enter__.return_value = connection
            connection.recv.return_value = reply
            with self.subTest(reply=reply), patch("core.vault_scan.socket.AF_UNIX", 1, create=True), patch(
                "core.vault_scan.socket.socket", return_value=connection,
            ):
                with self.assertRaises(ScanError):
                    scan_with_clamd([b"%PDF-test"], "/synthetic/clamd.sock")

    def test_clean_verdict_persists_full_digest_and_chunk_attestations(self):
        document = self.document()
        content = b"%PDF-1.4 synthetic scan fixture"
        stream = type("SyntheticStream", (), {"chunks": lambda self: iter([content]), "close": lambda self: None})()
        with patch("core.vault_scan.open_vault_object", return_value=stream), patch(
            "core.vault_scan.scan_with_clamd", side_effect=lambda chunks, _path: (list(chunks), True)[1],
        ):
            result = scan_document(document, "/synthetic/clamd.sock")
        self.assertEqual(result, (sha256(content).hexdigest(), [sha256(content).hexdigest()]))

        claimed = claim_scan()
        outcome = finish_scan(claimed, result=result)
        document.refresh_from_db()
        self.assertEqual(outcome, "clean")
        self.assertEqual(document.scan_status, MedicalDocument.ScanStatus.CLEAN)
        self.assertEqual(document.scan_source_sha256, sha256(content).hexdigest())
        self.assertEqual(document.scan_chunk_digests, [sha256(content).hexdigest()])
        self.assertIsNotNone(document.scan_checked_at)

    def test_scanner_outage_defers_and_stale_lease_cannot_override_new_claim(self):
        document = self.document()
        first_claim = claim_scan()
        self.assertEqual(finish_scan(first_claim, result=None, failure="scanner_unavailable"), "deferred")
        document.refresh_from_db()
        self.assertEqual(document.scan_status, MedicalDocument.ScanStatus.PENDING)
        self.assertGreater(document.scan_next_attempt_at, timezone.now())

        MedicalDocument.objects.filter(pk=document.pk).update(scan_next_attempt_at=timezone.now())
        stale_claim = claim_scan()
        old_claim = stale_claim.scan_claim
        MedicalDocument.objects.filter(pk=document.pk).update(scan_next_attempt_at=timezone.now())
        current_claim = claim_scan()
        self.assertNotEqual(old_claim, current_claim.scan_claim)
        result = (sha256(b"scanned bytes").hexdigest(), [sha256(b"scanned bytes").hexdigest()])
        self.assertEqual(finish_scan(stale_claim, result=result), "discarded")
        self.assertEqual(finish_scan(current_claim, result=result), "clean")
        document.refresh_from_db()
        self.assertEqual(document.scan_status, MedicalDocument.ScanStatus.CLEAN)

    def test_flagged_document_is_quarantined_and_workers_claim_distinct_rows(self):
        first = self.document()
        second = self.document(storage_path=f"vault/{self.patient.supabase_uid}/scan-fixture-2.pdf")
        first_claim = claim_scan()
        second_claim = claim_scan()
        self.assertNotEqual(first_claim.pk, second_claim.pk)

        self.assertEqual(finish_scan(first_claim, result=None, failure="scanner_flagged"), "quarantined")
        first.refresh_from_db()
        self.assertEqual(first.scan_status, MedicalDocument.ScanStatus.QUARANTINED)
        self.assertEqual(second.scan_status, MedicalDocument.ScanStatus.PENDING)
