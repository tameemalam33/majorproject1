from django.apps import AppConfig
import sys
import os


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        # Django test commands must never inherit a remotely configured database.
        # Keep this check before the runner creates or drops its test database.
        from .testing_safety import assert_disposable_test_database, is_test_invocation
        if is_test_invocation(sys.argv):
            from django.conf import settings
            assert_disposable_test_database(settings.DATABASES.get("default", {}), os.environ)
