"""A visitor whom the protection against bots finds suspicious: the puzzle in JavaScript (BOTS)."""

import types

import pytest
from django_redis import get_redis_connection
from django_waf.enums import RuleAction, RuleType
from django_waf.testing.factories import BlockRuleFactory
from fakeredis import FakeConnection
from playwright.sync_api import expect


@pytest.fixture
def challenged(site, settings, monkeypatch):
    """The protection of the live site with Redis (fakeredis); this browser has to solve a puzzle."""
    import django_waf.services.rule_engine as rule_engine
    from django_slow_bot_visitors import counter

    settings.CACHES = {
        **settings.CACHES,
        "bots": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": "redis://redis:6379/0",
            "OPTIONS": {"CONNECTION_POOL_KWARGS": {"connection_class": FakeConnection}},
        },
    }
    settings.DJANGO_WAF_ENABLED = True
    settings.DJANGO_WAF_CHALLENGE_DIFFICULTY = 12  # quick: the browser test checks the way
    monkeypatch.setattr(counter, "time", types.SimpleNamespace(time=lambda: 3600 * 500_000.0))
    get_redis_connection("bots").flushall()
    rule_engine._process_cache = None
    rule_engine._process_cache_version = -1
    BlockRuleFactory(rule_type=RuleType.IP, pattern="127.0.0.1", action=RuleAction.CHALLENGE)
    yield site
    get_redis_connection("bots").flushall()
    rule_engine._process_cache = None
    rule_engine._process_cache_version = -1


def test_the_browser_solves_the_puzzle_and_shows_the_page(page, challenged):
    page.goto(f"{challenged}/about/")
    expect(page).to_have_url(f"{challenged}/about/", timeout=30_000)
    expect(page.get_by_role("heading", name="About dashboard.pycal.org")).to_be_visible()
    page.goto(f"{challenged}/projects/")  # solved once: no puzzle again
    expect(page).to_have_url(f"{challenged}/projects/")


def test_without_javascript_the_puzzle_page_offers_to_sign_in(browser, challenged):
    context = browser.new_context(java_script_enabled=False, locale="de-DE")
    page = context.new_page()
    page.goto(f"{challenged}/about/")
    expect(page.get_by_role("heading", name="Einen Moment, bitte")).to_be_visible()
    expect(page.get_by_text("Das Rätsel braucht JavaScript")).to_be_visible()
    expect(page.get_by_role("link", name="Anmelden")).to_have_attribute(
        "href", "/accounts/login/?next=%2Fabout%2F"
    )
    context.close()
