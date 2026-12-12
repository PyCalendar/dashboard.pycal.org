"""Scrapers that ignore robots.txt: nginx limits the columns of visitors who are not signed in.

The behaviour of nginx is checked in the container by ``make docker-test``
(``scripts/check_columns_limit.py``); these tests check the configuration and the page.
"""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONF = (ROOT / "docker" / "nginx.conf").read_text()


def test_only_the_columns_of_visitors_who_are_not_signed_in_are_limited():
    assert 'map $cookie_sessionid $signed_out {\n        "" 1;' in CONF
    assert '"~^1:." visitors;' in CONF and 'default "";' in CONF
    assert "limit_req_zone $columns_of_visitors zone=columns:1m rate=COLUMNS_RATEr/s;" in CONF
    # every page passed to gunicorn, but not the static files
    site = CONF.split("location / {")[1]
    assert "limit_req zone=columns burst=5 nodelay;" in site
    assert "limit_req" not in CONF.split("location /static/ {")[1].split("}")[0]


def test_the_limit_keeps_no_address_of_a_visitor():
    """All visitors count together: the key is one word, not $remote_addr."""
    zones = re.findall(r"limit_req_zone (\S+)", CONF)
    assert zones == ["$columns_of_visitors"]
    assert "remote_addr" not in CONF.split("limit_req_zone")[0].split("map $cookie_sessionid")[1]


def test_too_many_requests_get_the_page_that_says_so():
    assert "limit_req_status 429;" in CONF and "error_page 429 /busy.html;" in CONF
    assert "Retry-After 60 always;" in CONF
    assert "docker/busy.html" in (ROOT / "Dockerfile").read_text()
    page = (ROOT / "docker" / "busy.html").read_text()
    assert '<a href="/accounts/login/" data-sign-in>Sign in</a>' in page
    assert '<script src="/static/busy.js" defer></script>' in page
    script = (ROOT / "static" / "busy.js").read_text()
    assert '"/accounts/login/?next=" + encodeURIComponent(here)' in script


def test_the_rate_is_a_setting_of_the_container():
    start = (ROOT / "docker" / "start-service.sh").read_text()
    assert '-e "s/COLUMNS_RATE/${COLUMNS_RATE}/g"' in start
    assert "ENV COLUMNS_RATE=1\n" in (ROOT / "Dockerfile").read_text()
