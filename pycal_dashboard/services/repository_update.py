"""Update a repository from GitHub: whether it is private, its issues and pull requests."""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from pycal_dashboard.conditions import DATA_SPECS, LabelsData
from pycal_dashboard.errors import (
    DashboardError,
    GitHubNotFound,
    GitHubTokenNeeded,
    GitHubTokenRefused,
    translate,
)
from pycal_dashboard.github.client import GitHubClient
from pycal_dashboard.github.data_version import DATA_VERSION
from pycal_dashboard.github.installation_token import InstallationToken
from pycal_dashboard.github.queries import (
    PULL_REQUEST_ITEMS,
    PULL_REQUESTS,
    REPOSITORY,
    issues_query,
)
from pycal_dashboard.models import GitHubUser, Issue, Repository
from pycal_dashboard.update_signals import repository_updated

from .installation_store import InstallationStore

log = logging.getLogger(__name__)
# the issues or pull requests of a page of GraphQL, each with its labels; down to the least
PER_PAGE = 50
LEAST_PER_PAGE = 10
# the open pull requests of a page of GraphQL; down to the least when GitHub gives up
PULL_REQUESTS_PER_PAGE = 20
MIN_PULL_REQUESTS_PER_PAGE = 5


class RepositoryUpdate:
    """One update of a repository, in the background (``UpdateJob``).

    With the GitHub App installed on it, the site reads with the token of the installation, also
    private repositories; else with the token of the setting ``GITHUB_TOKEN``, which sees public
    repositories. It reads with GraphQL, which needs a token.

    The issues and pull requests are read completely the first time and when the version of what
    the site keeps of GitHub is newer (:data:`DATA_VERSION`); else only those that changed since
    the last update.
    """

    def __init__(self, repository: Repository):
        """An update of a repository.

        Parameters:
            repository: The repository.
        """
        self.repository = repository
        self.people: dict[int, GitHubUser | None] = {}  # the authors recorded, by their id
        self.read_completely = False  # whether this update read all issues, see issues()
        self.changed = None  # when the last issue that this update read changed

    def client(self) -> GitHubClient:
        """The client that reads the repository, and its installation recorded.

        Returns:
            A client with the token of the installation, else with ``GITHUB_TOKEN``.

        Raises:
            GitHubTokenNeeded: Neither the GitHub App nor ``GITHUB_TOKEN`` can read it.
        """
        installation = InstallationToken.installation_of(self.repository.full_name)
        self.repository.installation = (
            InstallationStore.record(installation) if installation else None
        )
        if installation:
            return InstallationToken.client(installation["id"])
        if settings.GITHUB_TOKEN:
            return GitHubClient(settings.GITHUB_TOKEN, refused=GitHubTokenRefused)
        raise GitHubTokenNeeded(self.repository.full_name)

    def run(self) -> bool:
        """Read the repository and keep what GitHub says, or the error.

        Returns:
            True if it was updated, False if an error was kept.
        """
        repository = self.repository
        try:
            client = self.client()
            owner, name = repository.full_name.split("/", 1)
            data = client.graphql(REPOSITORY, owner=owner, name=name)["repository"]
            if data is None:
                raise GitHubNotFound(f"GraphQL: no repository {repository.full_name}")
            self.issues(client)
            for spec in DATA_SPECS:  # what the conditions need, which the app may read
                if spec.enabled(self.granted()):
                    spec.fetch(client, repository)
            self.pull_requests(client)
        except Exception as exception:  # every error is kept and shown on the project
            error: DashboardError = translate(exception)
            repository.error_code, repository.error_detail = error.code, str(error)[:500]
            repository.error_at = timezone.now()
            repository.save()
            return False
        if self.read_completely:  # all data of this version, also of the pull requests
            repository.data_version = DATA_VERSION
        repository.full_name = data.get("nameWithOwner") or repository.full_name  # renamed
        repository.github_id = data.get("databaseId") or repository.github_id
        repository.private = bool(data.get("isPrivate"))
        repository.description = data.get("description") or ""
        repository.open_pull_requests = int(data["pullRequests"]["totalCount"])
        repository.open_issues = int(data["issues"]["totalCount"])
        repository.error_code = repository.error_detail = ""
        repository.error_at = None
        repository.updated = timezone.now()
        repository.save()
        repository_updated.send(sender=RepositoryUpdate, repository=repository)
        return True

    def complete(self) -> bool:
        """Whether the issues are read completely, not only those changed since the last time."""
        repository = self.repository
        return repository.data_version < DATA_VERSION or repository.issues_changed is None

    def issues(self, client: GitHubClient) -> int:
        """Read the issues and pull requests, open and closed, and keep them.

        After a complete reading, those that GitHub no longer has, such as deleted or
        transferred ones, are removed; when the whole update works, the repository has the data
        of :data:`DATA_VERSION`. Otherwise only those changed since the last update are read:
        the issues with the filter ``since`` of GraphQL, the pull requests the last changed
        first, until one that changed before.

        Parameters:
            client: The client that reads the repository.

        Returns:
            How many were read.
        """
        repository = self.repository
        complete = self.complete()
        since = None if complete else repository.issues_changed
        owner, name = repository.full_name.split("/", 1)
        seen: set[int] = set()
        # without any issue yet, the next update reads what changed from the start of this one
        started = timezone.now()
        self.changed = repository.issues_changed
        variables = {"since": since.isoformat()} if since else {}
        for nodes in client.graphql_pages(
            issues_query(since is not None),
            ("repository", "issues"),
            PER_PAGE,
            LEAST_PER_PAGE,
            owner=owner,
            name=name,
            **variables,
        ):
            seen.update(self.keep_all(nodes))
        for nodes in client.graphql_pages(
            PULL_REQUEST_ITEMS,
            ("repository", "pullRequests"),
            PER_PAGE,
            LEAST_PER_PAGE,
            owner=owner,
            name=name,
        ):
            changed = [n for n in nodes if not since or parse_datetime(n["updatedAt"]) >= since]
            seen.update(self.keep_all(changed, pull_request=True))
            if len(changed) < len(nodes):  # the last changed first: the rest changed before
                break
        with transaction.atomic():
            if complete:
                repository.issues.exclude(number__in=seen).delete()
                self.read_completely = True  # the version follows when all of the update worked
            repository.issues_changed = self.changed or started
            repository.save(update_fields=["issues_changed"])
        return len(seen)

    def keep_all(self, nodes: list[dict], pull_request: bool = False) -> list[int]:
        """Keep a page of issues or pull requests, and when the last of them changed.

        Parameters:
            nodes: The issues or pull requests of GraphQL.
            pull_request: Whether they are pull requests.

        Returns:
            Their numbers.
        """
        numbers = []
        with transaction.atomic():
            for node in nodes:
                issue = self.keep(node, pull_request)
                numbers.append(issue.number)
                if issue.changed and (self.changed is None or issue.changed > self.changed):
                    self.changed = issue.changed
        return numbers

    def keep(self, node: dict, pull_request: bool = False) -> Issue:
        """Keep an issue or a pull request as GraphQL describes it.

        Parameters:
            node: An issue or a pull request of GraphQL (``ITEM`` of the queries).
            pull_request: Whether it is a pull request, with ``isDraft`` and ``mergedAt``.

        Returns:
            The issue, saved.
        """
        merged = node.get("mergedAt")
        closed = node.get("closedAt")
        issue, _created = Issue.objects.update_or_create(
            repository=self.repository,
            number=int(node["number"]),
            defaults={
                "github_id": node.get("databaseId"),
                "pull_request": pull_request,
                "title": str(node.get("title") or "")[:500],
                "author": self.author(node.get("author")),
                "description": str(node.get("body") or ""),
                "author_association": str(node.get("authorAssociation") or "")[:30],
                "draft": bool(node.get("isDraft")),
                "state": Issue.OPEN if node.get("state") == "OPEN" else Issue.CLOSED,
                "created": parse_datetime(node["createdAt"]),
                "closed": parse_datetime(closed) if closed else None,
                "merged": parse_datetime(merged) if merged else None,
                "changed": parse_datetime(node["updatedAt"]) if node.get("updatedAt") else None,
            },
        )
        LabelsData.keep(issue, (node.get("labels") or {}).get("nodes") or [])
        return issue

    def author(self, actor: dict | None) -> GitHubUser | None:
        """The GitHub user who created an issue, recorded once in an update.

        Parameters:
            actor: The ``author`` of GraphQL; None for a deleted account.

        Returns:
            The GitHub user, None if GitHub does not say.
        """
        data = GitHubUser.described(actor)
        github_id = data.get("id")
        if github_id not in self.people:
            self.people[github_id] = GitHubUser.record(data) if github_id else None
        return self.people[github_id]

    def granted(self) -> dict[str, str] | None:
        """The permissions that the owners of the installation of the repository accepted.

        Returns:
            The permissions; None without an installation that the site recorded them of.
        """
        installation = self.repository.installation
        return dict(installation.permissions) if installation and installation.permissions else None

    def pull_requests(self, client: GitHubClient) -> int:
        """Read the open pull requests with one query of GraphQL for what the conditions need.

        The fields are those of the data specs that the installation may read
        (``DataSpec.graphql``); a page costs about one point of GitHub. GitHub gives up on a
        query that takes too long, such as whether many pull requests can be merged: then the
        same page is asked again with half as many. GraphQL needs a token: the repositories with
        the GitHub App, or all with ``GITHUB_TOKEN`` (``Repository.details_readable``).

        Parameters:
            client: The client of the installation.

        Returns:
            How many pull requests were read.
        """
        repository = self.repository
        if not repository.details_readable:
            return 0
        specs = [spec for spec in DATA_SPECS if spec.enabled(self.granted()) and spec.graphql]
        if not specs:
            return 0
        query = PULL_REQUESTS.replace("FIELDS", " ".join(spec.graphql for spec in specs))
        owner, name = repository.full_name.split("/", 1)
        issues = {
            issue.number: issue
            for issue in Issue.objects.filter(
                repository=repository, pull_request=True, state=Issue.OPEN
            )
        }
        read = 0
        for nodes in client.graphql_pages(
            query,
            ("repository", "pullRequests"),
            PULL_REQUESTS_PER_PAGE,
            MIN_PULL_REQUESTS_PER_PAGE,
            owner=owner,
            name=name,
        ):
            for node in nodes:
                issue = issues.get(node["number"])
                if issue is None:  # opened after the issues were read: the next update
                    continue
                for spec in specs:
                    spec.keep_pull_request(issue, node)
                read += 1
        log.info("%s: %s pull requests, rate %s", repository.full_name, read, client.rate)
        return read
