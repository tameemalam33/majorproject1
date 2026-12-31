from django.test import SimpleTestCase

from .testing_safety import assert_disposable_test_database, assert_local_test_database, is_test_invocation


class LocalDatabaseSafetyTests(SimpleTestCase):
    def test_django_and_pytest_entry_points_are_guarded(self):
        self.assertTrue(is_test_invocation(["manage.py", "test", "core"]))
        self.assertTrue(is_test_invocation(["pytest", "backend/core/test_community_phase9.py"]))
        self.assertTrue(is_test_invocation(["pytest.exe", "-q"]))
        self.assertFalse(is_test_invocation(["manage.py", "check"]))

    def test_loopback_postgres_is_allowed(self):
        assert_local_test_database({"ENGINE": "django.db.backends.postgresql", "HOST": "127.0.0.1"})
        assert_local_test_database({"ENGINE": "django.db.backends.postgresql", "HOST": "::1"})

    def test_remote_and_unresolved_postgres_hosts_are_rejected(self):
        for host in ("db.example.supabase.co", "aws-0-region.pooler.supabase.com", "10.0.0.12", "postgres"):
            with self.subTest(host_class="remote-or-unresolved"):
                with self.assertRaises(RuntimeError):
                    assert_local_test_database({"ENGINE": "django.db.backends.postgresql", "HOST": host})

    def test_sqlite_is_allowed_for_local_unit_tests(self):
        assert_local_test_database({"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"})

    def test_disposable_marker_and_database_identity_are_required(self):
        database = {"ENGINE": "django.db.backends.postgresql", "HOST": "127.0.0.1", "PORT": "55444",
                    "NAME": "postgres", "TEST": {"NAME": "test_mediqo_sprint5_0123456789ab"}}
        with self.assertRaises(RuntimeError):
            assert_disposable_test_database(database, {})
        environment = {"MEDIQO_DISPOSABLE_TEST_DB": "verified", "MEDIQO_EXPECTED_TEST_DB_HOST": "127.0.0.1",
                       "MEDIQO_EXPECTED_TEST_DB_PORT": "55444", "MEDIQO_EXPECTED_TEST_DB_NAME": "test_mediqo_sprint5_0123456789ab"}
        assert_disposable_test_database(database, environment)
        database["HOST"] = "remote.invalid"
        with self.assertRaises(RuntimeError):
            assert_disposable_test_database(database, environment)
