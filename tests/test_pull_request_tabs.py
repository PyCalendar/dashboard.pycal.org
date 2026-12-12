"""The second row of tabs of the pull requests: List, Filters, Steps and Synchronization.

Filters, Steps and PR Sync were tabs of the project before: their addresses lie below the pull
requests now, and those from before lead there, also their JSON.
"""

import re

import pytest

from pycal_dashboard.models import Repository
from pycal_dashboard.services.project_editor import ProjectEditor

TABS = {
    "pull-requests/": "List",
    "pull-requests/filters/": "Filters",
    "pull-requests/steps/": "Steps",
    "pull-requests/sync/": "Synchronization",
}


@pytest.fixture
def project(bob, github):
    github.add_repository("collective/icalendar")
    project = ProjectEditor.create(bob, "iCalendar", slug="icalendar")
    project.public = True
    project.save()
    project.repositories.add(Repository.objects.create(full_name="collective/icalendar"))
    return project


def rows(page: str) -> tuple[list[str], list[str], str]:
    """The names of the tabs of the project and of the pull requests, and the current one."""
    top = page.split('<ul class="tabs">')[1].split("</ul>")[0]
    second = page.split("data-pull-requests-tabs>")[1].split("</ul>")[0]

    def names(tabs):
        return re.findall(r">([^<>]+)</a></li>", tabs)

    current = re.search(r'aria-current="page">([^<]+)<', second).group(1)
    assert 'aria-current="page">Pull requests<' in top
    return names(top), names(second), current


@pytest.mark.parametrize(("address", "name"), TABS.items())
def test_each_tab_of_the_pull_requests_has_the_second_row(client, project, address, name):
    page = client.get(f"/projects/icalendar/{address}").content.decode()
    top, second, current = rows(page)
    assert top == ["Overview", "Pull requests"]  # Settings only for writers
    assert second == ["List", "Filters", "Steps", "Synchronization"]
    assert current == name


def test_the_pages_of_the_tabs_lie_below_their_tab(client, project, bob):
    """Such as the labels of PR Sync, below Synchronization, with its own row of tabs."""
    client.force_login(bob)
    page = client.get("/projects/icalendar/pull-requests/sync/labels/").content.decode()
    assert rows(page)[2] == "Synchronization" and "data-sync-tabs" in page
    page = client.get("/projects/icalendar/pull-requests/steps/check/").content.decode()
    assert rows(page)[2] == "Steps"


def test_the_overview_and_the_settings_have_no_second_row_of_the_pull_requests(
    client, project, bob
):
    client.force_login(bob)
    for address in ("", "settings/"):
        assert (
            "data-pull-requests-tabs"
            not in client.get(f"/projects/icalendar/{address}").content.decode()
        )


@pytest.mark.parametrize(
    ("before", "now"),
    [
        ("filters/", "pull-requests/filters/"),
        (
            "filters/save/?col=status~applies~open",
            "pull-requests/filters/save/?col=status~applies~open",
        ),
        ("steps/?step_id=7", "pull-requests/steps/?step_id=7"),
        ("message/", "pull-requests/sync/"),
        ("message/edit/", "pull-requests/sync/edit/"),
        ("message/scope/new/user/", "pull-requests/sync/scope/new/user/"),
        ("sync/labels/", "pull-requests/sync/labels/"),
    ],
)
def test_the_addresses_from_before_lead_to_the_tabs(client, project, before, now):
    """Such as the descriptions of step labels on GitHub until the next update changes them."""
    answer = client.get(f"/projects/icalendar/{before}")
    assert answer.status_code == 301
    assert answer["Location"] == f"/projects/icalendar/{now}"


def test_the_json_of_the_filters_from_before_leads_to_the_json_now(client, project):
    answer = client.get("/projects/icalendar/filters.json")
    assert answer.status_code == 301
    assert answer["Location"] == "/projects/icalendar/pull-requests/filters.json"
    assert client.get(answer["Location"]).json()["filters"] == []


def test_the_labels_of_the_steps_link_to_the_step_without_a_redirect(project):
    """The description of a label of a step on GitHub, which the next update changes."""
    from pycal_dashboard.models import PullRequestStep
    from pycal_dashboard.step_label_names import description

    step = PullRequestStep(project=project, pk=7)
    assert description(step).endswith("/projects/icalendar/pull-requests/steps/?step_id=7")


@pytest.mark.parametrize(
    ("language", "scope"), [("en", "Scope"), ("de", "Umfang"), ("es", "Alcance")]
)
def test_the_tab_scope_of_the_synchronization_is_translated(client, project, bob, language, scope):
    client.force_login(bob)
    page = client.get(
        "/projects/icalendar/pull-requests/sync/", HTTP_ACCEPT_LANGUAGE=language
    ).content.decode()
    tabs = page.split("data-sync-tabs>")[1].split("</ul>")[0]
    assert f">{scope}</a>" in tabs
