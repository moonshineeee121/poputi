"""Django и PostgreSQL для Behave; рабочая БД не очищается и не меняется."""
from datetime import datetime
import os
from unittest.mock import patch
from zoneinfo import ZoneInfo

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.db import connections
from django.test import Client, override_settings
from django.test.runner import DiscoverRunner


def before_all(context):
    if context.config.dry_run:
        return
    assert connections["default"].vendor == "postgresql", (
        "Для проверки блокировок и одновременных запросов нужен PostgreSQL."
    )
    # Уникальное имя позволяет запускать тесты параллельно с сайтом и другими тестами.
    name = f"test_poputi_behave_{os.getpid()}"
    assert name != settings.DATABASES["default"]["NAME"]
    connections["default"].settings_dict.setdefault("TEST", {})["NAME"] = name
    connections["default"].settings_dict.setdefault("OPTIONS", {})["connect_timeout"] = 5
    context.test_database_name = name
    runner = DiscoverRunner(verbosity=0, interactive=False, keepdb=False)
    runner.setup_test_environment()
    context.add_cleanup(runner.teardown_test_environment)
    old_config = runner.setup_databases()
    context.add_cleanup(runner.teardown_databases, old_config)
    print(f"Behave: создана отдельная временная БД {name}; после прогона она удаляется.")


def before_scenario(context, scenario):
    assert connections["default"].settings_dict["NAME"] == context.test_database_name, (
        "Очистка разрешена только в отдельной тестовой БД."
    )
    # Autocommit нужен для реальных конкурентных транзакций в отдельных потоках.
    call_command("flush", verbosity=0, interactive=False)
    overrides = override_settings(
        PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
        ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
        SECURE_SSL_REDIRECT=False,
        SESSION_COOKIE_SECURE=False,
    )
    overrides.enable()
    context.add_cleanup(overrides.disable)
    context.now = datetime(2027, 6, 1, 12, tzinfo=ZoneInfo("Europe/Moscow"))
    clock = patch("django.utils.timezone.now", side_effect=lambda: context.now)
    clock.start()
    context.add_cleanup(clock.stop)
    context.client = Client()
    context.user = AnonymousUser()
    context.users = {}
    context.tours = {}
    context.departures = {}
    context.bookings = {}
    context.booking_rows = []
    context.filters = {}
    context.response = None
    context.error = None
    context.last_booking = None
    context.request_key = None


def after_scenario(context, scenario):
    connections.close_all()
