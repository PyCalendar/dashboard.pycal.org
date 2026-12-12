"""The setting GITHUB_TOKEN: repositories without the GitHub App are read with it.

Without a token GitHub allows 60 requests an hour for all of them together and no GraphQL; with
it, the site also reads the data of their pull requests, as with the app.
"""

import pytest

from pycal_dashboard.models import Repository
from pycal_dashboard.services.repository_update import RepositoryUpdate

pytestmark = pytest.mark.django_db
REPO = "PyCalendar/icalendar-searcher"


@pytest.fixture
def repository(github):
    github.add_repository(REPO)  # public, no GitHub App
    github.add_issue(REPO, "Ready", pull_request=True)
    github.add_issue(REPO, "A bug")
    return Repository.objects.create(full_name=REPO)


def tokens(github) -> set[str]:
    """The headers Authorization of the requests that read the repository.

    Without the token of the app itself (a JWT), which asks whether the app is installed on it.
    """
    return {
        r.headers.get("Authorization", "")
        for r in github.requests
        if ("/repos/" in r.url.path or r.url.path.endswith("/graphql"))
        and not r.headers.get("Authorization", "").startswith("Bearer ey")
    }


def test_without_the_setting_public_repositories_are_read_without_a_token(
    github, repository, settings
):
    settings.GITHUB_TOKEN = ""
    assert RepositoryUpdate(repository).run()
    assert tokens(github) == {""}
    assert not repository.details_readable
    assert github.graphql_queries == [] and github.graphql_reviews_queries == []


def test_with_the_setting_the_repositories_without_the_app_are_read_with_it(
    github, repository, settings
):
    settings.GITHUB_TOKEN = "site-token"
    assert RepositoryUpdate(repository).run()
    assert tokens(github) == {"Bearer site-token"}
    assert repository.issues.count() == 2
    # GraphQL needs a token: the checks, reviews and conflicts of the pull requests, too
    assert repository.details_readable
    assert github.graphql_queries and github.graphql_reviews_queries


def test_the_github_app_goes_first(github, settings):
    settings.GITHUB_TOKEN = "site-token"
    github.add_repository("collective/icalendar", installation=11)
    repository = Repository.objects.create(full_name="collective/icalendar")
    assert RepositoryUpdate(repository).run()
    assert "Bearer site-token" not in tokens(github)
    assert "Bearer installation-11" in tokens(github)


def test_a_refused_token_has_its_own_error(github, repository, settings):
    settings.GITHUB_TOKEN = "expired-token"
    github.refused_tokens.add("expired-token")
    assert not RepositoryUpdate(repository).run()
    repository.refresh_from_db()
    assert repository.error_code == "GitHubTokenRefused"
    assert "401 Bad credentials" in repository.error_detail
    assert "expired-token" not in repository.error_detail  # never shown
