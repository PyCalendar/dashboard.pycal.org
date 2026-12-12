"""The setting GITHUB_TOKEN: repositories without the GitHub App are read with it.

The site reads GitHub with GraphQL, which needs a token: without the app and the setting, such a
repository is not read; with the setting, it is read as with the app.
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


def test_without_the_setting_repositories_without_the_app_are_not_read(
    github, repository, settings
):
    settings.GITHUB_TOKEN = ""
    assert not RepositoryUpdate(repository).run()
    assert tokens(github) == set() and github.graphql_names == []
    assert not repository.details_readable
    repository.refresh_from_db()
    assert repository.error_code == "GitHubTokenNeeded"
    assert repository.error_detail == REPO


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


@pytest.fixture
def in_project(repository, bob):
    """The repository in a project, read just now without errors and never in detail."""
    from django.utils import timezone

    from pycal_dashboard.services.project_editor import ProjectEditor

    ProjectEditor.create(bob, "pycal").repositories.add(repository)
    repository.updated = timezone.now()
    repository.save()
    return repository


def stale() -> int:
    from pycal_dashboard.services.update_queue import UpdateQueue

    return UpdateQueue.stale(start=False)


def test_a_repository_whose_update_failed_is_read_again_within_the_hour(in_project, settings):
    """Such as after GitHub limited the requests: not only after a day."""
    settings.GITHUB_TOKEN = ""
    assert stale() == 0  # read just now
    in_project.error_code = "GitHubRateLimited"
    in_project.save()
    assert stale() == 1


def test_with_the_token_the_repositories_are_read_in_detail_at_once(in_project, settings):
    """The hourly routine and the start of the worker read them, without waiting a day."""
    settings.GITHUB_TOKEN = ""
    assert stale() == 0
    settings.GITHUB_TOKEN = "site-token"
    assert stale() == 1
    assert RepositoryUpdate(in_project).run()  # with the reviews of GraphQL now
    assert stale() == 0
