"""The site reads all data of GitHub with GraphQL, never with the REST API.

The REST API serves only what GraphQL does not have: the GitHub App itself, its installations and
their tokens, and the writes, such as of labels and comments. The fake GitHub of the tests answers
no REST request that reads data, so a test that reaches one fails; this test finds them in the
code, too.
"""

import ast
import re
from pathlib import Path

import pytest

from pycal_dashboard.github import queries

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "pycal_dashboard"
# what reads the GitHub App, its installations and their tokens: GraphQL does not have them
REST_READERS = {
    "pycal_dashboard/github/app_check.py",
    "pycal_dashboard/github/installation_token.py",
    "pycal_dashboard/management/commands/check_installations.py",
}


def rest_reads(source: str) -> list[int]:
    """The lines of the requests ``GET`` of the REST API in a module.

    Parameters:
        source: The code of a module.

    Returns:
        The line numbers of the calls ``request("GET", ...)``.

    Examples:
        >>> rest_reads('client.request("GET", "/repos/o/r")\\nclient.request("POST", "/x")\\n')
        [1]
    """
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "request"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value in ("GET", "HEAD")
    ]


def test_only_the_github_app_is_read_with_the_rest_api():
    found = {
        f"{path.relative_to(ROOT)}:{line}"
        for path in PACKAGE.rglob("*.py")
        for line in rest_reads(path.read_text())
        if str(path.relative_to(ROOT)) not in REST_READERS
    }
    assert not found, "read with GraphQL (pycal_dashboard/github/queries.py), see AGENTS.md"


def test_the_readers_of_the_rest_api_exist():
    for name in REST_READERS:
        assert rest_reads((ROOT / name).read_text()), f"{name} no longer reads with REST"


QUERIES = [
    (name, value)
    for name, value in vars(queries).items()
    if name.isupper() and isinstance(value, str) and re.match(r"\s*query\b", value)
]


@pytest.mark.parametrize(("constant", "query"), QUERIES, ids=[name for name, _ in QUERIES])
def test_every_query_has_its_name(constant, query):
    """The fake GitHub answers a query by its name; GitHub logs it with it."""
    assert re.match(r"\s*query [A-Z]\w*\(", query), f"{constant}: query <Name>(...)"


@pytest.mark.parametrize(("constant", "query"), QUERIES, ids=[name for name, _ in QUERIES])
def test_every_query_says_what_it_cost(constant, query):
    assert "rateLimit { cost remaining resetAt }" in query, constant


def test_the_names_of_the_queries_are_unique():
    names = [re.match(r"\s*query (\w+)", query)[1] for _, query in QUERIES]
    assert len(names) == len(set(names))
