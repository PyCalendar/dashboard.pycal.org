"""GitHub as a person sees it, with the token of their sign in: organizations and repositories."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pycal_dashboard.errors import (
    GitHubLoginExpired,
    GitHubNotFound,
    GitHubSignInExpired,
    GitHubTokenMissing,
)
from pycal_dashboard.import_guard import IMPORT_GUARD

from .client import GitHubClient
from .queries import ORGANIZATIONS, OWNER_REPOSITORIES, REPOSITORY, SEARCH

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser
    from django.contrib.auth.models import AnonymousUser


PER_PAGE = 100
PAGES = 5  # at most 500 repositories of an account are listed
SEARCH_RESULTS = 10


class PersonClient:
    """Reads GitHub with GraphQL and the token of a person: scopes ``user:email``, ``read:org``.

    The token sees the public repositories and the organizations of the person; private
    repositories are found through the GitHub App, see ``RepositoryLookup``.
    """

    def __init__(self, token: str, login: str):
        """A client for a person.

        Parameters:
            token: The OAuth token of the person.
            login: The GitHub name of the person.
        """
        self.client = GitHubClient(token)
        self.login = login

    def graphql(self, query: str, **variables: Any) -> dict:
        """A query with the token of the person, see ``GitHubClient.graphql``.

        Parameters:
            query: The query.
            **variables: Its variables.

        Returns:
            The data of the answer.

        Raises:
            GitHubSignInExpired: GitHub refused the token (401): the person signs in again.
        """
        try:
            return self.client.graphql(query, **variables)
        except GitHubLoginExpired as error:
            raise GitHubSignInExpired(str(error)) from error

    def all_pages(self, query: str, path: tuple[str, ...], **variables: Any) -> list[dict]:
        """The nodes of a list of GraphQL, page by page, at most :data:`PAGES` pages.

        Parameters:
            query: The query, with the variables ``after`` and ``first``.
            path: The keys from the data to the list.
            **variables: The other variables of the query.

        Returns:
            The nodes.

        Raises:
            GitHubSignInExpired: GitHub refused the token (401): the person signs in again.
        """
        found: list[dict] = []
        try:
            pages = self.client.graphql_pages(query, path, PER_PAGE, PER_PAGE, **variables)
            for _number, nodes in zip(range(PAGES), pages, strict=False):
                found.extend(nodes)
        except GitHubLoginExpired as error:
            raise GitHubSignInExpired(str(error)) from error
        return found

    @staticmethod
    def described(node: dict) -> dict:
        """A repository of GraphQL as the site records it (``RepositoryLookup.record``).

        Parameters:
            node: The repository: ``databaseId``, ``nameWithOwner``, ``name``, ``isPrivate`` and
                ``description``.

        Returns:
            ``id``, ``full_name``, ``name``, ``private`` and ``description``.
        """
        return {
            "id": node["databaseId"],
            "full_name": node["nameWithOwner"],
            "name": node["name"],
            "private": bool(node.get("isPrivate")),
            "description": node.get("description") or "",
        }

    @classmethod
    def of(cls, user: AbstractBaseUser | AnonymousUser, login: str) -> PersonClient:
        """The client of a person who signed in with GitHub.

        Parameters:
            user: The user.
            login: Their GitHub name.

        Returns:
            The client.

        Raises:
            GitHubTokenMissing: The site has no token of the person: they sign in again.
        """
        with IMPORT_GUARD:  # see import_guard.py
            from allauth.socialaccount.models import SocialToken

        token = (
            SocialToken.objects.filter(account__user=user, account__provider="github")
            .order_by("-id")
            .first()
        )
        if token is None or not token.token:
            raise GitHubTokenMissing(f"@{login}")
        return cls(token.token, login)

    def organizations(self) -> list[str]:
        """The organizations of the person, sorted.

        Returns:
            Their names on GitHub.
        """
        nodes = self.all_pages(ORGANIZATIONS, ("viewer", "organizations"))
        return sorted((node["login"] for node in nodes), key=str.lower)

    def repositories(self, owner: str) -> list[dict]:
        """The repositories of the person or of one of their organizations, sorted.

        Parameters:
            owner: The GitHub name of the person or of the organization.

        Returns:
            The repositories as GitHub describes them.
        """
        try:
            nodes = self.all_pages(
                OWNER_REPOSITORIES, ("repositoryOwner", "repositories"), owner=owner
            )
        except GitHubNotFound:  # GitHub has no account of that name
            return []
        found = [self.described(node) for node in nodes]
        return sorted(found, key=lambda repository: repository["full_name"].lower())

    @staticmethod
    def query(text: str) -> str:
        """The search of GitHub for repositories whose name starts like the text.

        Parameters:
            text: What the person typed, such as ``ical`` or ``collective/ical``.

        Returns:
            The query of the search.

        Examples:
            >>> PersonClient.query("ical")
            'ical in:name'
            >>> PersonClient.query("collective/ical")
            'ical user:collective in:name'
            >>> PersonClient.query("collective/")
            'user:collective'
        """
        owner, _slash, name = text.strip().partition("/")
        if not _slash:
            return f"{owner} in:name"
        return f"{name} user:{owner} in:name" if name else f"user:{owner}"

    def search(self, text: str) -> list[str]:
        """Repositories of all of GitHub whose name is like the text.

        Parameters:
            text: What the person typed.

        Returns:
            Their full names, the most popular first.
        """
        answer = self.graphql(
            SEARCH, words=self.query(text), type="REPOSITORY", first=SEARCH_RESULTS
        )
        nodes = answer["search"]["nodes"]
        return [node["nameWithOwner"] for node in nodes if node.get("nameWithOwner")]

    def users(self, text: str) -> list[str]:
        """Accounts of all of GitHub whose GitHub handle is like the text.

        Parameters:
            text: What the person typed, such as ``nicco``.

        Returns:
            Their GitHub handles, as GitHub orders them: the best match first.
        """
        answer = self.graphql(SEARCH, words=f"{text} in:login", type="USER", first=SEARCH_RESULTS)
        return [node["login"] for node in answer["search"]["nodes"] if node.get("login")]

    def repository(self, full_name: str) -> dict | None:
        """A repository as the person sees it.

        Parameters:
            full_name: Such as ``collective/icalendar``.

        Returns:
            The repository as :meth:`described` gives it, None if the person cannot see it.
        """
        owner, _slash, name = full_name.partition("/")
        try:
            node = self.graphql(REPOSITORY, owner=owner, name=name)["repository"]
        except GitHubNotFound:
            return None
        return self.described(node) if node else None
