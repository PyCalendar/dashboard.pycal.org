"""Settings → Customization: which tabs of the top row a project shows; Settings always."""

import re

import pytest
import yaml

from pycal_dashboard.models import Project
from pycal_dashboard.services.project_backup import ProjectBackup
from pycal_dashboard.services.project_editor import ProjectEditor

pytestmark = pytest.mark.django_db
PAGE = "/projects/icalendar/settings/customization/"


@pytest.fixture
def project(bob):
    return ProjectEditor.create(bob, "iCalendar", slug="icalendar")


def top_tabs(page: str) -> list[str]:
    row = page.split('<ul class="tabs">')[1].split("</ul>")[0]
    return re.findall(r">([^<>]+)</a></li>", row)


def test_the_settings_have_the_tab_customization(client, project, bob):
    client.force_login(bob)
    page = client.get(PAGE).content.decode()
    row = page.split("data-settings-tabs>")[1].split("</ul>")[0]
    assert re.findall(r">([^<>]+)</a></li>", row)[:2] == ["Display", "Customization"]
    assert 'aria-current="page">Customization<' in row


def test_every_tab_of_the_top_row_but_settings_has_a_switch(client, project, bob):
    """A new tab of the top row goes into Project.TABS and onto the page."""
    client.force_login(bob)
    page = client.get(PAGE).content.decode()
    form = page.split("data-show-tabs>")[1].split("</form>")[0]
    assert "Show tabs:" in form
    switches = re.findall(r'name="tab" value="([^"]+)" checked', form)
    assert switches == list(Project.TABS) == ["overview", "pull-requests"]
    assert 'value="settings"' not in form
    # every tab of the top row is listed, but Settings
    assert top_tabs(page) == ["Overview", "Pull requests", "Settings"]


def test_hidden_tabs_leave_the_top_row(client, project, bob):
    client.force_login(bob)
    answer = client.post(PAGE, {"tab": ["pull-requests"]})
    assert answer.status_code == 302 and answer["Location"] == PAGE
    project.refresh_from_db()
    assert project.hidden_tabs == ["overview"]
    page = client.get("/projects/icalendar/pull-requests/").content.decode()
    assert top_tabs(page) == ["Pull requests", "Settings"]
    assert "Overview" not in top_tabs(client.get(PAGE).content.decode())
    client.post(PAGE, {})  # all off: Settings stays
    assert top_tabs(client.get(PAGE).content.decode()) == ["Settings"]
    switches = client.get(PAGE).content.decode().split("data-show-tabs>")[1]
    assert "checked" not in switches.split("</form>")[0]


def test_a_hidden_tab_opens_at_its_address_and_shows_while_open(client, project, bob):
    project.hidden_tabs = ["overview", "pull-requests"]
    project.save()
    page = client.get("/projects/icalendar/").content.decode()
    assert top_tabs(page) == ["Overview"]  # current, for visitors without Settings
    page = client.get("/projects/icalendar/pull-requests/steps/").content.decode()
    assert top_tabs(page) == ["Pull requests"]


def test_without_the_overview_the_project_leads_to_the_first_tab_shown(client, project):
    project.hidden_tabs = ["overview"]
    project.save()
    answer = client.get("/projects/icalendar/")
    assert answer.status_code == 302  # not permanent: the tabs may show again
    assert answer["Location"] == "/projects/icalendar/pull-requests/"
    assert client.get("/projects/icalendar/pull-requests/").status_code == 200


def test_without_the_overview_the_json_of_the_project_stays(client, project):
    project.hidden_tabs = ["overview"]
    project.save()
    answer = client.get("/projects/icalendar.json")
    assert answer.status_code == 200 and answer.json()["name"] == "iCalendar"


def test_without_any_tab_writers_are_led_to_the_settings(client, project, bob):
    project.hidden_tabs = ["overview", "pull-requests"]
    project.save()
    client.force_login(bob)
    answer = client.get("/projects/icalendar/")
    assert answer.status_code == 302 and answer["Location"] == "/projects/icalendar/settings/"


def test_the_overview_shown_is_the_page_of_the_project(client, project):
    assert client.get("/projects/icalendar/").status_code == 200


def test_unknown_tabs_are_ignored(client, project, bob):
    client.force_login(bob)
    client.post(PAGE, {"tab": ["settings", "nonsense", "overview"]})
    project.refresh_from_db()
    assert project.hidden_tabs == ["pull-requests"]


def test_the_backup_keeps_the_hidden_tabs(project, bob):
    from pycal_dashboard.services.restore_plan import RestorePlan

    project.hidden_tabs = ["overview"]
    project.save()
    data = ProjectBackup(project).data()
    assert data["project"]["hidden_tabs"] == ["overview"]
    project.hidden_tabs = []
    project.save()
    plan = RestorePlan(project, ProjectBackup.read(yaml.safe_dump(data)))
    assert "hidden_tabs" in [change.key for change in plan.changes]
    plan.apply({"hidden_tabs"}, bob)
    project.refresh_from_db()
    assert project.hidden_tabs == ["overview"]


@pytest.mark.parametrize(
    ("language", "title", "legend"),
    [
        ("en", "Customization", "Show tabs:"),
        ("de", "Anpassung", "Tabs anzeigen:"),
        ("es", "Personalización", "Mostrar pestañas:"),
    ],
)
def test_the_customization_is_translated(client, project, bob, language, title, legend):
    client.force_login(bob)
    page = client.get(PAGE, HTTP_ACCEPT_LANGUAGE=language).content.decode()
    assert f"<h2>{title}</h2>" in page and f"<legend>{legend}</legend>" in page
