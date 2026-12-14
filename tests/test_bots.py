"""The protection against bots: django-slow-bot-visitors on django-waf, with Redis (BOTS).

The other tests run without it (no ``REDIS_URL``); these turn it on with a Redis of fakeredis.
"""

import os
import re
import subprocess
import sys
import types

import pytest
from django.core.management import call_command
from django_redis import get_redis_connection
from django_waf.enums import RuleAction, RuleType
from django_waf.testing.factories import BlockRuleFactory
from fakeredis import FakeConnection

from pycal_dashboard import robots
from tests.conftest import send_webhook

BROWSER = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
GOOGLE = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
ADDRESS = "203.0.113.9"


@pytest.fixture
def bots(settings, db, monkeypatch):
    """The protection of the live site, with its counters in a Redis of fakeredis.

    The counters see a time that stands still at the start of an hour, so that no window of a
    limit ends during a test.
    """
    import django_waf.services.rule_engine as rule_engine
    from django_slow_bot_visitors import counter
    from django_slow_bot_visitors import robots as robot_rules

    monkeypatch.setattr(counter, "time", types.SimpleNamespace(time=lambda: 3600 * 500_000.0))

    settings.CACHES = {
        **settings.CACHES,
        "bots": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": "redis://redis:6379/0",
            "OPTIONS": {"CONNECTION_POOL_KWARGS": {"connection_class": FakeConnection}},
        },
    }
    settings.DJANGO_WAF_ENABLED = True
    get_redis_connection("bots").flushall()
    robot_rules.LOADED.clear()
    rule_engine._process_cache = None  # the rules of django-waf, kept in the process
    rule_engine._process_cache_version = -1
    yield
    get_redis_connection("bots").flushall()
    rule_engine._process_cache = None
    rule_engine._process_cache_version = -1


def visit(client, path, address=ADDRESS, agent=BROWSER):
    """A request through Caddy and nginx, which name the visitor in X-Forwarded-For."""
    return client.get(
        path, HTTP_X_FORWARDED_FOR=address, REMOTE_ADDR="127.0.0.1", HTTP_USER_AGENT=agent
    )


def challenge(address=ADDRESS):
    """A rule of django-waf: the visitor of the address solves a puzzle in JavaScript first."""
    BlockRuleFactory(rule_type=RuleType.IP, pattern=address, action=RuleAction.CHALLENGE)


def test_the_tests_of_the_protection_and_of_django_waf_pass():
    """The tests of django-slow-bot-visitors and of the django-waf it pins, in this environment.

    Three suites: the package, django-waf, and django-waf with the middleware of the package.
    """
    environment = {**os.environ, "SLOW_BOT_VISITORS_TEST_WORKERS": "2"}
    environment.pop("DJANGO_SETTINGS_MODULE", None)
    result = subprocess.run(  # noqa: S603 - this Python
        [sys.executable, "-m", "django_slow_bot_visitors.testsuite"],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
        timeout=600,
    )
    assert result.returncode == 0, result.stdout[-5000:] + result.stderr[-2000:]
    assert len(re.findall(r"^\d+ passed", result.stdout, flags=re.M)) == 3  # the three suites
    assert "All suites passed." in result.stdout


def test_the_robots_follow_the_page_robots_txt(client, db):
    assert client.get("/robots.txt").content.decode() == robots.text()
    assert "Disallow: /*?col=" in robots.text()
    assert "Disallow: /waf/" in robots.text()


def test_a_crawler_reads_what_robots_txt_allows(client, bots):
    assert visit(client, "/projects/", agent=GOOGLE).status_code == 200


@pytest.mark.parametrize(
    "path", ["/projects/?col=label~bug", "/account/", "/projects/x/pull/1/badge.svg"]
)
def test_a_crawler_gets_no_page_that_robots_txt_forbids(client, bots, path):
    response = visit(client, path, agent=GOOGLE)
    assert response.status_code == 403
    assert response["Cache-Control"] == "no-store"


def test_a_program_gets_no_page_that_robots_txt_forbids(client, bots):
    assert visit(client, "/projects/?step=1", agent="python-requests/2.32").status_code == 403
    assert visit(client, "/projects.json", agent="python-requests/2.32").status_code == 200


def test_a_visitor_loads_some_pages_per_minute(client, bots, settings):
    settings.SLOW_BOT_VISITORS = {
        **settings.SLOW_BOT_VISITORS,
        "RULES": [
            {"name": "pages-minute", "rate": "3/m"},
        ],
    }
    assert [visit(client, "/about/").status_code for _ in range(4)] == [200, 200, 200, 429]
    response = visit(client, "/about/")
    assert int(response["Retry-After"]) > 0
    assert "/accounts/login/" in response.content.decode()  # or sign in
    assert visit(client, "/about/", address="198.51.100.1").status_code == 200


def test_people_who_are_signed_in_are_never_limited(client, bots, settings, bob):
    settings.SLOW_BOT_VISITORS = {
        **settings.SLOW_BOT_VISITORS,
        "RULES": [
            {"name": "pages-minute", "rate": "1/m"},
        ],
    }
    client.force_login(bob)
    assert {visit(client, "/about/").status_code for _ in range(3)} == {200}


def test_crawlers_on_many_addresses_share_the_variants_of_pages(client, bots, settings):
    settings.SLOW_BOT_VISITORS = {
        **settings.SLOW_BOT_VISITORS,
        "RULES": [
            rule if rule["name"] != "variants" else {**rule, "rate": "2/m"}
            for rule in settings.SLOW_BOT_VISITORS["RULES"]
        ],
    }
    codes = [
        visit(client, f"/projects/?tab=x{n}", address=f"198.51.100.{n}").status_code
        for n in range(3)
    ]
    assert codes[-1] == 429
    assert visit(client, "/projects/", address="198.51.100.9").status_code == 200


def test_a_page_asks_a_suspicious_visitor_to_solve_a_puzzle(client, bots):
    challenge()
    response = visit(client, "/projects/")
    assert response.status_code == 302 and "/waf/challenge/" in response["Location"]
    assert visit(client, response["Location"]).status_code == 200  # the puzzle


@pytest.mark.parametrize("path", ["/projects.json", "/llms.txt", "/about.json"])
def test_programs_are_never_asked_to_solve_a_puzzle(client, bots, path):
    challenge()
    assert visit(client, path).status_code == 200


def test_badges_in_readmes_are_never_asked_to_solve_a_puzzle(client, bots):
    challenge()
    response = visit(client, "/projects/x/pull/1/badge.svg", agent="github-camo (876de43e)")
    assert response.status_code != 302


def test_the_webhooks_of_github_are_never_asked_nor_limited(client, bots, settings):
    challenge("127.0.0.1")
    settings.SLOW_BOT_VISITORS = {
        **settings.SLOW_BOT_VISITORS,
        "RULES": [
            {"name": "everything", "rate": "1/m", "methods": ["GET", "POST"]},
        ],
    }
    for _ in range(3):
        assert send_webhook(client, "ping", {"zen": "Keep it simple."}).json() == {"done": "pong"}


def test_a_blocked_address_is_blocked_everywhere(client, bots):
    BlockRuleFactory(rule_type=RuleType.IP, pattern=ADDRESS, action=RuleAction.BLOCK)
    assert visit(client, "/projects.json").status_code == 403
    assert visit(client, "/projects/").status_code == 403


def test_the_background_runs_the_tasks_of_django_waf(bots, caplog):
    from pycal_dashboard.management.commands.fetch_worker import Command

    caplog.set_level("INFO")
    Command().bot_tasks()
    assert "detect_anomalies" in caplog.text
    caplog.clear()
    Command().bot_tasks()
    assert "detect_anomalies" not in caplog.text  # not due again yet


def test_without_redis_the_background_runs_no_tasks_of_django_waf(db, caplog):
    from pycal_dashboard.management.commands.fetch_worker import Command

    caplog.set_level("INFO")
    Command().bot_tasks()
    assert "django-waf" not in caplog.text


def test_the_tasks_of_django_waf_run_without_celery():
    """Celery would cost every process of the site about 8 MB; it is not installed."""
    call_command("check")
    assert "celery" not in sys.modules or not hasattr(sys.modules["celery"], "Celery")


def test_people_who_are_signed_in_are_never_asked_to_solve_a_puzzle(client, bots, bob):
    challenge()
    client.force_login(bob)
    assert visit(client, "/projects/").status_code == 200


@pytest.mark.parametrize(
    ("days", "text"),
    [(7, "deleted after 7 days."), (30, "deleted after 30 days."), (1, "deleted after 1 day.")],
)
def test_the_privacy_policy_says_how_long_the_log_of_django_waf_is_kept(
    client, db, settings, days, text
):
    """``DJANGO_WAF_LOG_RETENTION_DAYS`` sets the days, which the page Privacy shows."""
    settings.DJANGO_WAF_LOG_RETENTION_DAYS = days
    page = client.get("/about/privacy/", HTTP_ACCEPT_LANGUAGE="en").content.decode()
    assert text in page


def test_the_privacy_policy_says_how_long_the_log_is_kept_in_german(client, db, settings):
    """The days of the log of django-waf are translated with their plural."""
    settings.DJANGO_WAF_LOG_RETENTION_DAYS = 3
    page = client.get("/about/privacy/", HTTP_ACCEPT_LANGUAGE="de").content.decode()
    assert "3 Tagen" in page


def test_the_log_of_django_waf_is_kept_for_the_days_of_the_setting(bots, settings):
    """The background deletes the entries of the log that are older than the setting."""
    from datetime import timedelta

    from django.utils import timezone
    from django_slow_bot_visitors.task_functions import waf_tasks
    from django_waf.models import RequestLog
    from django_waf.testing.factories import RequestLogFactory

    settings.DJANGO_WAF_LOG_RETENTION_DAYS = 3
    old, new = RequestLogFactory.create_batch(2, ip_address=ADDRESS)
    RequestLog.objects.filter(pk=old.pk).update(timestamp=timezone.now() - timedelta(days=4))
    RequestLog.objects.filter(pk=new.pk).update(timestamp=timezone.now() - timedelta(days=2))
    waf_tasks().prune_request_logs()
    assert list(RequestLog.objects.values_list("pk", flat=True)) == [new.pk]
