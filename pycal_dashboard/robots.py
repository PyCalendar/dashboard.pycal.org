"""The text of ``/robots.txt``: the page shows it and the crawler guard enforces it."""

from django.conf import settings
from django.template.loader import render_to_string

from pycal_dashboard.json_api import PRIVATE, REPEATED


def text() -> str:
    """The rules for robots: the private pages and those that repeat others are not for them.

    ``SLOW_BOT_VISITORS["ROBOTS"]`` names this function: crawlers that read what it forbids get
    403 (``CrawlerGuard`` of django-slow-bot-visitors).

    Returns:
        The text of ``/robots.txt``.
    """
    return render_to_string(
        "pycal_dashboard/robots.txt",
        {
            "private": PRIVATE,
            "repeated": REPEATED,
            "site_url": settings.SITE_URL.rstrip("/"),
            "site_name": settings.SITE_NAME,
        },
    )
