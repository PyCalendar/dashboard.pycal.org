"""The public information of every page as JSON: ``/about.json`` and so on.

The JSON of a page is at its address with ``.json`` instead of the last ``/``; that of the
start page is ``/index.json``. It holds what a visitor who is not signed in sees: the request
is answered as for such a visitor, also if it carries the cookie of a session. Every answer
allows other sites to read it with JavaScript (CORS).
"""

from __future__ import annotations

from collections.abc import Callable

from django.contrib.auth.models import AnonymousUser
from django.http import HttpRequest, HttpResponse, HttpResponsePermanentRedirect, JsonResponse
from django.urls import Resolver404, resolve

# the pages that have JSON: those that are public
JSON_PAGES = {
    "home",
    "about",
    "licenses",
    "projects",
    "project",
    "project_pull_requests",
    "project_filters",
    "project_pull_request",
}
# the addresses from before that lead to a page now: their JSON leads to the JSON of the page
MOVED = "project_moved"
CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
}
READING = {"GET", "HEAD"}


def page_address(json_path: str) -> str:
    """The address of the page of a JSON address.

    Parameters:
        json_path: The path, ending with ``.json``.

    Returns:
        The path of the page.

    Examples:
        >>> page_address("/about.json")
        '/about/'
        >>> page_address("/index.json")
        '/'
    """
    return "/" if json_path == "/index.json" else json_path.removesuffix(".json") + "/"


def json_address(page: str) -> str:
    """The address of the JSON of a page; the reverse of :func:`page_address`.

    Parameters:
        page: The path of the page.

    Returns:
        The path of its JSON.

    Examples:
        >>> json_address("/licenses/"), json_address("/")
        ('/licenses.json', '/index.json')
    """
    return "/index.json" if page == "/" else page.rstrip("/") + ".json"


def moved_json_address(location: str) -> str:
    """The address of the JSON of the page that an address from before leads to.

    Parameters:
        location: The address of the page, with its query, such as of a permanent redirect.

    Returns:
        The address of its JSON with the query; "" for a page without JSON or of another site.

    Examples:
        >>> moved_json_address("/about/?x=1"), moved_json_address("/account/")
        ('/about.json?x=1', '')
    """
    path, _, query = location.partition("?")
    try:
        known = path.startswith("/") and resolve(path).url_name in JSON_PAGES
    except Resolver404:
        known = False
    if not known:
        return ""
    return json_address(path) + (f"?{query}" if query else "")


class PublicJsonMiddleware:
    """Answer ``<page>.json`` with the public information of the page, readable by any site."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        """The middleware.

        Parameters:
            get_response: The next step of Django.
        """
        self.get_response = get_response

    def __call__(self, request: HttpRequest):
        """Answer the request; ``<page>.json`` as JSON with the headers of CORS.

        Parameters:
            request: The request.

        Returns:
            The answer.
        """
        path = request.path_info
        if not path.endswith(".json"):
            return self.get_response(request)
        try:
            resolve(path)  # an address of its own
        except Resolver404:
            pass
        else:
            return self.cors(self.get_response(request))
        page = page_address(path)
        try:
            known = resolve(page).url_name in JSON_PAGES | {MOVED}
        except Resolver404:
            known = False
        if not known:
            return self.cors(self.failure(404, "NotFound", "This page has no JSON."))
        request.path_info = page
        request.public_json = True
        if request.method == "OPTIONS":
            return self.cors(HttpResponse(status=204))
        if request.method not in READING:
            response = self.failure(405, "MethodNotAllowed", "The JSON can only be read.")
            response["Allow"] = CORS["Access-Control-Allow-Methods"]
            return self.cors(response)
        return self.cors(self.as_json(self.get_response(request)))

    def process_view(self, request: HttpRequest, view: Callable, args: tuple, kwargs: dict):
        """Answer ``<page>.json`` as for a visitor who is not signed in.

        Parameters:
            request: The request.
            view: The view.
            args: Its arguments.
            kwargs: Its keyword arguments.

        Returns:
            None: the view answers.
        """
        if getattr(request, "public_json", False):
            request.user = AnonymousUser()
        return None

    @staticmethod
    def failure(status: int, code: str, detail: str) -> JsonResponse:
        """A failure as JSON.

        Parameters:
            status: The HTTP status.
            code: The name of the failure.
            detail: What happened.

        Returns:
            ``error``, ``status`` and ``detail``.
        """
        return JsonResponse({"error": code, "status": status, "detail": detail}, status=status)

    def as_json(self, response: HttpResponse):
        """Keep JSON; turn the pages of failures and redirects into JSON.

        A redirect means that the page needs a sign-in, so it has no public JSON.

        Parameters:
            response: The answer of the view.

        Returns:
            JSON.
        """
        if response.get("Content-Type", "").startswith("application/json"):
            return response
        moved = (
            moved_json_address(response.get("Location", "")) if response.status_code == 301 else ""
        )
        if moved:
            return HttpResponsePermanentRedirect(moved)
        if 300 <= response.status_code < 400:
            return self.failure(404, "NotPublic", "This page needs a sign-in: it has no JSON.")
        return self.failure(
            response.status_code, response.reason_phrase.replace(" ", ""), response.reason_phrase
        )

    @staticmethod
    def cors(response: HttpResponse):
        """Allow every site to read the answer with JavaScript.

        Parameters:
            response: The answer.

        Returns:
            The answer, with the headers of CORS.
        """
        for name, value in CORS.items():
            response[name] = value
        return response
