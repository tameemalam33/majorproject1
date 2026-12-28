from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from django.db import DatabaseError
from django.test import SimpleTestCase
from rest_framework.test import APIClient


class LocalReadinessTests(SimpleTestCase):
    @patch("core.views.MigrationExecutor")
    def test_ready_endpoint_requires_current_schema(self, executor_factory):
        executor_factory.return_value.loader.graph.leaf_nodes.return_value = [("core", "0020_example")]
        executor_factory.return_value.migration_plan.return_value = []

        response = APIClient().get("/api/health/ready/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})
        executor_factory.return_value.migration_plan.assert_called_once_with([("core", "0020_example")])

    @patch("core.views.MigrationExecutor")
    def test_pending_migrations_return_generic_unavailable(self, executor_factory):
        executor_factory.return_value.loader.graph.leaf_nodes.return_value = [("core", "0020_example")]
        executor_factory.return_value.migration_plan.return_value = [(MagicMock(), False)]

        response = APIClient().get("/api/health/ready/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})

    @patch("core.views.MigrationExecutor", side_effect=DatabaseError("sensitive provider details"))
    def test_database_failure_is_generic_and_does_not_leak_details(self, _executor_factory):
        response = APIClient().get("/api/health/ready/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
        self.assertNotIn("sensitive provider details", response.content.decode())
