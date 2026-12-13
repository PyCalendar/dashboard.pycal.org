"""Check a running site from outside, as a visitor who is not signed in.

Usage: ``make check-live``, or ``LIVE_URL=https://dashboard.example.org make check-live``.
``LIVE_URL`` is not ``SITE_URL``, so that the setting of a local site does not change it.

The check

1. waits while the site starts or is updated (5xx or no connection), up to ``LIVE_WAIT`` seconds;
2. follows every link from the start page that leads to a public page and expects each to open
   without signing in;
3. reads the JSON of every public page, ``<page>.json``, which other sites may read (CORS);
4. checks that errors get their pages: a missing page is 404, not 500, pages that need
   privileges ask to sign in, and the webhook refuses unsigned deliveries.

It only reads, except for one unsigned webhook delivery, which the site refuses and logs. It
names itself in its User-Agent; over the limits of visitors (429), it waits as the site asks.
"""

import os
import re
import sys
import time
import uuid
from collections import deque
from urllib.parse import urljoin, urlsplit

import httpx

DEFAULT_URL = "https://dashboard.pycal.org"
# the pages without personal information or configuration that needs privileges
PUBLIC = re.compile(
    r"^/(|about/|licenses/.*|health/|favicon\.ico|accounts/login/|setup/github-app/)$"
)
# links that are not pages to check: leaving the site, signing out, the admin and setup
SKIP = re.compile(r"^/(accounts/(?!login/$)|admin/|setup/(?!github-app/$)|static/|theme/|github/)")
SIGN_IN = "/accounts/login/"
# pages that act for a person, such as signing: they ask visitors to sign in
PERSONAL = re.compile(r"^/(account/.*)$")
MAX_PAGES = 300
# the pages with JSON, see pycal_dashboard/public_json.py
JSON_PAGES = {"/", "/about/", "/licenses/"}
TRIES = 3  # tries of a request that gets no answer, such as a timeout
RETRY_PAUSE = 10
# the check says what it is; the protection against bots counts it as a visitor who is not
# signed in (BOTS of the settings): over a limit, it waits as long as Retry-After asks
USER_AGENT = "dashboard-check-live/1.0 (+https://github.com/PyCalendar/dashboard.pycal.org)"
LIMITED = 20  # waits for the limits of visitors (429) of one request at most
LONGEST_WAIT = 65  # seconds of one wait at most


class LiveCheck:
    """Walk the public pages of a site and check its error pages."""

    def __init__(self, url: str, client: httpx.Client | None = None, wait: float = 600):
        """The check of the site at *url*.

        Parameters:
            url: The address of the site, such as ``https://dashboard.pycal.org``.
            client: The HTTP client; one without redirects by default.
            wait: How long to wait for the site to start, in seconds.
        """
        self.url = url.rstrip("/")
        self.client = client or httpx.Client(
            timeout=30, follow_redirects=False, headers={"User-Agent": USER_AGENT}
        )
        self.wait = wait
        self.failures: list[str] = []
        self.checked: dict[str, int] = {}

    def report(self, ok: bool, status: int | str, path: str, note: str = "") -> None:
        """Print one result and keep the failures.

        Parameters:
            ok: Whether the result is as expected.
            status: The HTTP status, or what happened.
            path: The page.
            note: What was expected, for failures.
        """
        line = f"{'ok  ' if ok else 'FAIL'} {status} {path}" + (f"  ({note})" if note else "")
        print(line, flush=True)
        if not ok:
            self.failures.append(line)

    def get(self, path: str) -> httpx.Response:
        """GET a page of the site, without following redirects.

        Parameters:
            path: The path, such as ``/about/``.

        Returns:
            The answer; one with the status 599 and the reason if there was none after
            ``TRIES`` tries, such as after timeouts while the site is busy after a restart. Over a
            limit of visitors (429), it waits as ``Retry-After`` asks and asks again.
        """
        address = urljoin(self.url + "/", path.lstrip("/"))
        for _ in range(LIMITED):
            response = self.request(path, address)
            if response.status_code != 429:
                return response
            wait = self.retry_after(response)
            print(f"wait {wait:g} s {path}: the limit of visitors (429)", flush=True)
            time.sleep(wait)
        return response

    def request(self, path: str, address: str) -> httpx.Response:
        """GET an address, again after errors of the connection.

        Parameters:
            path: The path, for the output.
            address: The address.

        Returns:
            The answer; one with the status 599 and the reason if there was none after
            ``TRIES`` tries.
        """
        for attempt in range(TRIES):
            try:
                return self.client.get(address)
            except httpx.TransportError as error:
                reason = f"{type(error).__name__}: {error}"
                print(f"retry {path}: {reason}", flush=True)
                if attempt + 1 < TRIES:
                    time.sleep(RETRY_PAUSE)
        return httpx.Response(599, text=reason)

    @staticmethod
    def retry_after(response: httpx.Response) -> float:
        """How long a refused request waits: its ``Retry-After``, at least 1 s.

        Parameters:
            response: The answer 429.

        Returns:
            Seconds, at most ``LONGEST_WAIT``.

        >>> LiveCheck.retry_after(httpx.Response(429, headers={"Retry-After": "7"}))
        7.0
        >>> LiveCheck.retry_after(httpx.Response(429))
        5.0
        """
        try:
            seconds = float(response.headers.get("retry-after", "5"))
        except ValueError:
            seconds = 5.0
        return min(max(seconds, 1.0), LONGEST_WAIT)

    def wait_until_up(self, pause: float = 10) -> bool:
        """Wait while the site starts: 5xx answers and refused connections are retried.

        Parameters:
            pause: Seconds between the tries.

        Returns:
            True when /health/ answers 200 within the time.
        """
        end = time.monotonic() + self.wait
        while True:
            try:
                status = self.get("/health/").status_code
            except httpx.HTTPError as error:
                status = type(error).__name__
            if status == 200:
                return True
            if time.monotonic() >= end:
                self.report(False, status, "/health/", f"the site did not start in {self.wait:g} s")
                return False
            print(f"wait {status} /health/: the site is starting", flush=True)
            time.sleep(pause)

    @staticmethod
    def links(html: str) -> list[str]:
        """The paths of the links of a page to pages of the same site.

        Parameters:
            html: The page.

        Returns:
            The paths, without queries and fragments, in their order.

        Examples:
            >>> LiveCheck.links('<a href="/about/">a</a> <a href="https://x.org/">b</a>'
            ...                 '<a href="/projects/#top">c</a> <a href="/about/?next=/">d</a>')
            ['/about/', '/projects/']
        """
        found = []
        for href in re.findall(r'href="([^"]+)"', html):
            href = href.replace("&amp;", "&")
            parts = urlsplit(href)
            if parts.scheme or parts.netloc or not parts.path.startswith("/"):
                continue
            if parts.path not in found:  # each page once: queries such as ?next= repeat it
                found.append(parts.path)
        return found

    def check_page(self, path: str) -> str | None:
        """Open a public page: it must open without signing in.

        Parameters:
            path: The page.

        Returns:
            The HTML of the page, or None if it failed.
        """
        response = self.get(path)
        self.checked[path] = response.status_code
        location = response.headers.get("location", "")
        if response.status_code == 200:
            text = response.text
            if "Traceback" in text or "Server Error" in text:
                self.report(False, 200, path, "the page shows a server error")
                return None
            self.report(True, 200, path)
            if "html" not in response.headers.get("content-type", ""):
                return ""
            self.check_json(path)
            return text
        if response.status_code in (301, 302) and SIGN_IN in location:
            self.report(False, response.status_code, path, "public, but asks to sign in")
        elif response.status_code in (301, 302, 307, 308):
            target = urlsplit(urljoin(self.url + path, location))
            # the icon may be an address elsewhere (the setting FAVICON)
            same = f"{target.scheme}://{target.netloc}" == self.url or path == "/favicon.ico"
            self.report(same, response.status_code, path, "" if same else f"leaves to {location}")
            return None
        else:
            self.report(False, response.status_code, path, "expected 200")
        return None

    def check_json(self, path: str) -> None:
        """Read the JSON of a public page: it must be JSON that other sites may read.

        Parameters:
            path: The page, such as ``/projects/``.
        """
        address = "/index.json" if path == "/" else path.rstrip("/") + ".json"
        if path not in JSON_PAGES:
            return
        response = self.get(address)
        self.checked[address] = response.status_code
        problem = ""
        if response.status_code != 200:
            problem = "expected 200"
        elif not response.headers.get("content-type", "").startswith("application/json"):
            problem = "not JSON"
        elif response.headers.get("access-control-allow-origin") != "*":
            problem = "other sites may not read it (CORS)"
        else:
            try:
                response.json()
            except ValueError:
                problem = "invalid JSON"
        self.report(not problem, response.status_code, address, problem)

    def walk(self, start: list[str]) -> None:
        """Follow the links of the public pages, from *start*.

        Parameters:
            start: The first pages.
        """
        queue = deque(start)
        seen = set(start)
        while queue and len(self.checked) < MAX_PAGES:
            path = queue.popleft()
            html = self.check_page(path)
            for link in self.links(html or ""):
                if link in seen or SKIP.match(link):
                    continue
                if PERSONAL.match(link):
                    seen.add(link)
                    self.expect(link, (302,))
                    continue
                if not PUBLIC.match(link):
                    continue
                seen.add(link)
                queue.append(link)

    def expect(self, path: str, statuses: tuple[int, ...], page: bool = True) -> None:
        """Check the answer of a page that is not public or does not exist.

        Parameters:
            path: The page.
            statuses: The statuses that are right.
            page: Whether the answer must be the page of the error of the site.
        """
        response = self.get(path)
        status = response.status_code
        ok = status in statuses
        note = f"expected {' or '.join(map(str, statuses))}"
        if ok and status in (301, 302):
            ok = any(
                address in response.headers.get("location", "")
                for address in (SIGN_IN, "/admin/login/")
            )
            note = "expected to ask to sign in"
        elif ok and page and status >= 400:
            ok = 'class="status-page' in response.text
            note = "expected the error page of the site"
        self.report(ok, status, path, "" if ok else note)

    def check_errors(self) -> None:
        """Errors get their pages, and pages that need privileges are not public."""
        unknown = uuid.uuid4().hex[:12]
        for path in (
            f"/no-page-{unknown}/x/y/",
            "/licenses/no-such-license/",
            f"/licenses/packages/no-such-package-{unknown}/",
        ):
            self.expect(path, (404,))
        for path in ("/account/", "/account/deliveries/"):
            self.expect(path, (302,))
        self.expect("/admin/", (302,), page=False)
        self.expect("/github/webhook/", (405,), page=False)
        response = self.client.post(
            f"{self.url}/github/webhook/",
            content=b"{}",
            headers={"X-GitHub-Event": "ping", "Content-Type": "application/json"},
        )
        refused = response.status_code == 401 and "WebhookSignatureMissing" in response.text
        self.report(
            refused,
            response.status_code,
            "POST /github/webhook/",
            "" if refused else "expected 401 WebhookSignatureMissing",
        )

    def run(self) -> int:
        """Check the site.

        Returns:
            The exit code: 0 if everything is right.
        """
        print(f"Checking {self.url}", flush=True)
        if not self.wait_until_up():
            return 1
        self.walk(["/", "/about/", "/licenses/", "/health/", "/favicon.ico", SIGN_IN])
        self.check_errors()
        print(
            f"{len(self.checked)} public pages and their JSON, {len(self.failures)} failures",
            flush=True,
        )
        for line in self.failures:
            print(line, flush=True)
        return 1 if self.failures else 0


if __name__ == "__main__":
    check = LiveCheck(
        os.environ.get("LIVE_URL") or DEFAULT_URL, wait=float(os.environ.get("LIVE_WAIT", 600))
    )
    sys.exit(check.run())
