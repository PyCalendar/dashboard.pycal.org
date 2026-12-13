dashboard.pycal.org protects itself against bots that ignore ``robots.txt``, with the package
`django-slow-bot-visitors <https://github.com/niccokunzmann/django-slow-bot-visitors>`_, which
builds on `django-waf <https://github.com/icvoss/django-waf>`_ and which the sites of PyCalendar
share. Crawlers get ``403`` for what ``robots.txt`` forbids them; visitors who are not signed in
load ``BOTS_PAGES_PER_MINUTE`` and ``BOTS_PAGES_PER_HOUR`` pages from one address, and all of them
together ``BOTS_VARIANTS_PER_MINUTE`` pages that show the same pages again in other ways
(``?step=``, ``?col=``, ``?tab=``, ...); visitors who look like bots solve a small puzzle in
JavaScript first, or sign in. The JSON, the text files, the badges and the webhooks of GitHub are
never asked, and people who are signed in are never limited. The counters live in the new
``redis`` service of ``docker-compose.yml`` (``REDIS_URL``); the privacy policy says what the
protection keeps, for 7 days.
