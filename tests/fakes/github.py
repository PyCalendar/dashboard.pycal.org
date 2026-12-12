"""A fake GitHub: the tests never use the network.

The site registers its GitHub App (the conversion of the manifest), reads the app itself
(``GET /app``) and its installations with the REST API, and reads all other data with GraphQL:
with the token of a person, of an installation or of the setting ``GITHUB_TOKEN``. The fake
answers no REST request that reads data, so that a test fails when the site makes one. The fake logs every request, so tests can check that the site
writes nothing to GitHub.
"""

import json
import re

import httpx


class FakeGitHub:
    """The state of the fake GitHub and the handler of httpx."""

    # what the site may send without changing anything on GitHub
    NOT_WRITING = (r"/app-manifests/[^/]+/conversions", r"/app/installations/\d+/access_tokens")
    PERSON_TOKEN = "person-token"  # the token of the OAuth app of the person who signed in

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.refused_tokens: set[str] = set()  # answered with 401, such as an expired token
        self.manifest_codes: dict[str, dict] = {}
        self.fail_with: int | None = None
        self.fail_message = "failure of the fake"
        self.fail_html = ""  # with fail_with: a page of HTML instead of JSON, as of a proxy
        self.graphql_max_first = 100  # GitHub gives up (502) on pages of more pull requests
        self.unreachable = False
        # the app as GET /app describes it; the tests change its permissions and events
        from pycal_dashboard.github.permissions import EVENTS, REQUIRED

        self.installations: list[dict] = []  # GET /app/installations
        self.app = {
            "slug": "dashboard-test",
            "owner": {"login": "PyCalendar", "type": "Organization"},
            "permissions": dict(REQUIRED),
            "events": list(EVENTS),
        }

        # the repositories: full name -> id, private, description, open_issues_count (issues and
        # pull requests), pulls (open), installation (id or None), collaborators (login: role)
        self.repositories: dict[str, dict] = {}
        self.organizations: list[str] = []  # GET /user/orgs of the person
        self.person_login = "bob"
        self.issue_requests: list[dict] = []  # the variables of each query of the issues
        self.graphql_names: list[str] = []  # the names of all queries of GraphQL, in order
        self.graphql_queries: list[dict] = []  # the queries of the open pull requests
        self.graphql_reviews_queries: list[dict] = []  # those of the reviews of all
        self.comments: dict[int, dict] = {}  # the comments the app wrote, by their id

    def add_repository(
        self,
        full_name: str,
        *,
        private: bool = False,
        issues: int = 0,
        pulls: int = 0,
        installation: int | None = None,
        collaborators: dict | None = None,
        description: str = "",
    ) -> dict:
        """A repository of the fake GitHub.

        Parameters:
            full_name: owner/name.
            private: Whether it is private.
            issues: Its open issues, without the pull requests.
            pulls: Its open pull requests.
            installation: The id of the installation of the GitHub App on it, None for none.
            collaborators: Who may read it, by login, such as ``{"bob": "write"}``.
            description: Its description.
        """
        repository = {
            "id": 5000 + len(self.repositories),
            "full_name": full_name,
            "name": full_name.split("/")[1],
            "owner": {"login": full_name.split("/")[0]},
            "private": private,
            "description": description,
            "open_issues_count": issues + pulls,
            "pulls": pulls,
            "installation": installation,
            "collaborators": collaborators or {},
        }
        repository["issues"] = []  # the issues and pull requests, see add_issue
        repository["labels"] = []  # the labels: id, name, description, color, see add_label
        repository["checks"] = {}  # by commit: (check runs, combined status), see set_checks
        self.repositories[full_name.lower()] = repository
        for _ in range(issues):
            self.add_issue(full_name, "An issue")
        for _ in range(pulls):
            self.add_issue(full_name, "A pull request", pull_request=True)
        if installation is not None and not any(
            i["id"] == installation for i in self.installations
        ):
            self.installations.append(
                {
                    "id": installation,
                    "account": {"login": full_name.split("/")[0], "type": "Organization"},
                    "permissions": dict(self.app["permissions"]),
                    "events": list(self.app["events"]),
                }
            )
        return repository

    OCTOCAT = {
        "id": 583231,
        "login": "octocat",
        "avatar_url": "https://avatars.githubusercontent.com/u/583231?v=4",
        "type": "User",
    }

    def add_issue(
        self,
        full_name: str,
        title: str,
        *,
        pull_request: bool = False,
        state: str = "open",
        merged: bool = False,
        user: dict | None = None,
        body: str = "",
        updated: str = "2026-11-01T10:00:00Z",
        labels: tuple[str, ...] = (),
        mergeable_state: str = "clean",
        auto_merge: bool = False,
        closed_by: dict | None = None,
        association: str = "CONTRIBUTOR",
        draft: bool = False,
    ) -> dict:
        """An issue or a pull request of a repository of the fake GitHub.

        Parameters:
            full_name: The repository.
            title: Its title.
            pull_request: Whether it is a pull request.
            state: ``open`` or ``closed``.
            merged: Whether the closed pull request was merged.
            user: Who created it, as GitHub describes accounts; octocat by default.
            body: Its description.
            updated: When it changed last, as GitHub writes times.
            labels: The names of its labels, which the repository gets if it lacks them.
            mergeable_state: Of a pull request: clean, dirty, behind, unknown ...
            auto_merge: Whether a pull request has auto-merge enabled.
            closed_by: Who closed it, as GitHub describes accounts; its author by default.
            association: How its author is associated with the repository, such as MEMBER.
            draft: Whether a pull request is a draft.

        Returns:
            The issue as GitHub lists it.
        """
        repository = self.repositories[full_name.lower()]
        number = len(repository["issues"]) + 1
        issue = {
            "id": 90000 + 1000 * repository["id"] + number,
            "number": number,
            "title": title,
            "user": dict(user or self.OCTOCAT),
            "body": body or None,
            "state": state,
            "created_at": f"2026-10-{min(number, 28):02d}T09:00:00Z",
            "updated_at": updated,
            "closed_at": "2026-11-01T09:00:00Z" if state == "closed" else None,
            "labels": [self.add_label(full_name, name) for name in labels],
            "author_association": association,
            "reviews": [],  # what GraphQL answers, see add_review()
            "closed_by": dict(closed_by or user or self.OCTOCAT) if state == "closed" else None,
        }
        if pull_request:
            issue["draft"] = draft
            issue["pull_request"] = {
                "url": f"https://api.github.com/repos/{full_name}/pulls/{number}",
                "merged_at": "2026-11-01T09:00:00Z" if merged else None,
            }
            issue["pull"] = {  # what GET /pulls/<number> adds
                "head": {"sha": f"sha{number:037d}", "ref": f"branch-{number}"},
                "base": {"ref": "main"},
                "mergeable": None if mergeable_state == "unknown" else mergeable_state != "dirty",
                "mergeable_state": mergeable_state,
                "auto_merge": {"merge_method": "squash"} if auto_merge else None,
            }
        repository["issues"].append(issue)
        # GitHub counts the open pull requests among the open issues
        repository["open_issues_count"] = sum(i["state"] == "open" for i in repository["issues"])
        repository["pulls"] = sum(
            i["state"] == "open" and "pull_request" in i for i in repository["issues"]
        )
        return issue

    def add_label(self, full_name: str, name: str, description: str = "", color: str = "ededed"):
        """A label of a repository, unless it has one of the name; returns it."""
        labels = self.repositories[full_name.lower()]["labels"]
        for label in labels:
            if label["name"] == name:
                return label
        repository_id = self.repositories[full_name.lower()]["id"]
        label = {
            "id": 7000 + len(labels),
            "node_id": f"LA_{repository_id}_{len(labels)}",
            "name": name,
            "description": description,
            "color": color,
        }
        labels.append(label)
        return label

    def touch(self, issue: dict) -> None:
        """A change of an issue, such as of its labels: the next update reads it again."""
        self.touches = getattr(self, "touches", 0) + 1
        issue["updated_at"] = f"2026-11-03T{min(self.touches, 23):02d}:{self.touches % 60:02d}:00Z"

    def label_issue(self, full_name: str, number: int, name: str, actor: str = "octocat"):
        """A person adds a label to an issue or pull request on GitHub, with its event."""
        issue = self.repositories[full_name.lower()]["issues"][number - 1]
        label = self.add_label(full_name, name)
        if label not in issue["labels"]:
            issue["labels"].append(label)
        issue.setdefault("events", []).append(
            {"event": "labeled", "label": {"name": name}, "actor": {"login": actor}}
        )
        self.touch(issue)

    def unlabel_issue(self, full_name: str, number: int, name: str):
        """A person removes a label from an issue or pull request on GitHub."""
        issue = self.repositories[full_name.lower()]["issues"][number - 1]
        issue["labels"] = [label for label in issue["labels"] if label["name"] != name]
        issue.setdefault("events", []).append({"event": "unlabeled", "label": {"name": name}})
        self.touch(issue)

    def edit_label(self, full_name: str, name: str, new_name: str = "", color: str = ""):
        """A person renames or recolors a label of a repository on GitHub."""
        for label in self.repositories[full_name.lower()]["labels"]:
            if label["name"] == name:
                label["name"] = new_name or label["name"]
                label["color"] = color or label["color"]
                return label
        raise KeyError(name)

    def set_checks(self, full_name: str, number: int, rollup: str | None):
        """The state of the checks of the last commit of a pull request, as GraphQL sums them
        up: SUCCESS, FAILURE, ERROR, PENDING, EXPECTED, or None without checks."""
        repository = self.repositories[full_name.lower()]
        sha = repository["issues"][number - 1]["pull"]["head"]["sha"]
        repository["checks"][sha] = rollup

    def add_review(
        self, full_name: str, number: int, user: dict | None = None, state: str = "APPROVED"
    ) -> dict:
        """A review of a pull request, as GraphQL describes it; it changes the pull request.

        Parameters:
            full_name: The repository.
            number: The pull request.
            user: Who gave it, as GitHub describes accounts; octocat by default.
            state: APPROVED, CHANGES_REQUESTED, COMMENTED or DISMISSED.

        Returns:
            The review.
        """
        issue = self.repositories[full_name.lower()]["issues"][number - 1]
        self.review_count = getattr(self, "review_count", 0) + 1
        review = {
            "databaseId": 50000 + self.review_count,
            "state": state,
            "submittedAt": "2026-11-02T09:00:00Z",
            "author": self.actor(user or self.OCTOCAT),
        }
        issue["reviews"].append(review)
        issue["updated_at"] = f"2026-11-02T{min(self.review_count, 59):02d}:00:00Z"
        return review

    def add_account(self, login: str, github_id: int) -> dict:
        """An account of GitHub that nothing of the repositories names, for the search.

        Parameters:
            login: Its GitHub handle.
            github_id: Its id.

        Returns:
            The account as GitHub describes it.
        """
        account = {"id": github_id, "login": login, "avatar_url": "", "type": "User"}
        self.accounts = [*getattr(self, "accounts", []), account]
        return account

    def known_accounts(self) -> list[tuple[str, dict]]:
        """The accounts of the fake by their GitHub handle in lower case, sorted.

        Returns:
            The authors of the issues and the reviews, and those of :meth:`add_account`.
        """
        found = {self.OCTOCAT["login"]: self.OCTOCAT}
        for repository in self.repositories.values():
            for issue in repository["issues"]:
                found.setdefault(issue["user"]["login"].lower(), issue["user"])
                for review in issue["reviews"]:
                    author = review["author"]
                    if author:
                        found.setdefault(
                            author["login"].lower(),
                            {"id": author["databaseId"], "login": author["login"], "type": "User"},
                        )
        for account in getattr(self, "accounts", []):
            found.setdefault(account["login"].lower(), account)
        return sorted(found.items())

    @staticmethod
    def actor(user: dict | None) -> dict | None:
        """An account of the REST API as GraphQL describes it."""
        if user is None:
            return None
        kind = user.get("type", "User")
        login = user["login"].removesuffix("[bot]") if kind == "Bot" else user["login"]
        return {
            "__typename": kind,
            "login": login,
            "avatarUrl": user.get("avatar_url", ""),
            "databaseId": user["id"],
            "name": user.get("name") if kind == "User" else None,
        }

    def reviews_page(self, repository: dict, variables: dict) -> httpx.Response:
        """All pull requests, the last changed first, with their reviews and who closed them."""
        pulls = sorted(
            (i for i in repository["issues"] if "pull" in i),
            key=lambda issue: issue["updated_at"],
            reverse=True,
        )
        start = int(variables.get("after") or 0)
        size = variables.get("first", 50)
        nodes = [
            {
                "number": issue["number"],
                "updatedAt": issue["updated_at"],
                "reviews": {"nodes": list(issue["reviews"])},
                "timelineItems": {
                    "nodes": [{"actor": self.actor(issue["closed_by"])}]
                    if issue["state"] == "closed"
                    else []
                },
            }
            for issue in pulls[start : start + size]
        ]
        more = start + size < len(pulls)
        data = {
            "rateLimit": {"cost": 1, "remaining": 4999, "resetAt": "2026-11-19T13:00:00Z"},
            "repository": {
                "pullRequests": {
                    "pageInfo": {
                        "hasNextPage": more,
                        "endCursor": str(start + size) if more else None,
                    },
                    "nodes": nodes,
                }
            },
        }
        return httpx.Response(200, json={"data": data})

    MERGEABLE = {True: "MERGEABLE", False: "CONFLICTING", None: "UNKNOWN"}

    RATE = {"cost": 1, "remaining": 4999, "resetAt": "2026-11-19T13:00:00Z"}
    READERS = ("admin", "maintain", "write", "triage", "read")

    def graphql(self, request: httpx.Request) -> httpx.Response:
        """A query of GraphQL, as GitHub answers it; each query of the site has its name.

        The fake does not parse the query: it answers every field the site may ask for.
        """
        if not self.token_of(request):
            return httpx.Response(
                401, json={"message": "This endpoint requires you to be authenticated."}
            )
        body = json.loads(request.content)
        found = re.match(r"\s*query (\w+)", body["query"])
        name = found[1] if found else ""
        self.graphql_names.append(name)
        if name == "Reviews":
            self.graphql_reviews_queries.append(body)
        if name == "PullRequests":
            self.graphql_queries.append(body)
        variables = body["variables"]
        if name == "Issues":
            self.issue_requests.append(dict(variables))
        slow = name in ("PullRequests", "Reviews")  # merging and reviews take GitHub long
        if slow and variables.get("first", 50) > self.graphql_max_first:
            return httpx.Response(
                502, text="<html><head><title>502 Bad Gateway</title></head></html>"
            )
        person = self.token_of(request) == self.PERSON_TOKEN
        if name == "Organizations":
            nodes = [{"login": o} for o in self.organizations] if person else []
            return self.data({"viewer": {"organizations": self.page(nodes, variables)}})
        if name == "OwnerRepositories":
            nodes = [self.listed(r) for r in self.repositories_of(variables["owner"])]
            owner = {"repositories": self.page(nodes, variables)}
            return self.data({"repositoryOwner": owner})
        if name == "Search":
            return self.data({"search": {"nodes": self.search(variables)}})
        repository = self.repositories.get(f"{variables['owner']}/{variables['name']}".lower())
        if repository is None or not self.sees(request, repository):
            error = {"type": "NOT_FOUND", "message": "Could not resolve to a Repository"}
            return httpx.Response(200, json={"data": {"repository": None}, "errors": [error]})
        answer = {
            "Repository": self.repository_node,
            "Issues": self.issues_page,
            "PullRequestItems": self.pull_request_items,
            "Labels": self.labels_page,
            "Labeled": self.labeled,
            "Collaborator": self.collaborator,
            "Reviews": self.reviews_page,
            "PullRequests": self.pull_requests_page,
        }[name](repository, variables)
        if isinstance(answer, httpx.Response):
            return answer
        return self.data({"repository": answer})

    def data(self, data: dict) -> httpx.Response:
        """The answer of GraphQL with its data and what the query cost."""
        return httpx.Response(200, json={"data": {"rateLimit": self.RATE, **data}})

    @staticmethod
    def page(nodes: list, variables: dict) -> dict:
        """A page of a list of GraphQL: ``after`` is the index of its first node."""
        start = int(variables.get("after") or 0)
        size = variables.get("first", 50)
        more = start + size < len(nodes)
        return {
            "pageInfo": {"hasNextPage": more, "endCursor": str(start + size) if more else None},
            "nodes": nodes[start : start + size],
        }

    @staticmethod
    def listed(repository: dict) -> dict:
        """A repository of GraphQL with the fields of the lists of a person."""
        return {
            "databaseId": repository["id"],
            "nameWithOwner": repository["full_name"],
            "name": repository["name"],
            "isPrivate": repository["private"],
            "description": repository["description"] or None,
        }

    def repository_node(self, repository: dict, variables: dict) -> dict:
        open_ = [i for i in repository["issues"] if i["state"] == "open"]
        pulls = sum("pull_request" in i for i in open_)
        return {
            **self.listed(repository),
            "issues": {"totalCount": len(open_) - pulls},
            "pullRequests": {"totalCount": pulls},
        }

    @staticmethod
    def label_node(label: dict) -> dict:
        return {k: label[k] for k in ("name", "description", "color")} | {"id": label["node_id"]}

    def item(self, issue: dict) -> dict:
        """An issue or a pull request as GraphQL describes it (``ITEM`` of the queries)."""
        merged = (issue.get("pull_request") or {}).get("merged_at")
        node = {
            "databaseId": issue["id"],
            "number": issue["number"],
            "title": issue["title"],
            "body": issue["body"] or "",
            "authorAssociation": issue["author_association"],
            "state": "MERGED" if merged else issue["state"].upper(),
            "createdAt": issue["created_at"],
            "closedAt": issue["closed_at"],
            "updatedAt": issue["updated_at"],
            "author": self.actor(issue["user"]) if issue["user"].get("id") else None,
            "labels": {"nodes": [self.label_node(label) for label in issue["labels"]]},
        }
        if "pull_request" in issue:
            node |= {"isDraft": issue.get("draft", False), "mergedAt": merged}
        return node

    def issues_page(self, repository: dict, variables: dict) -> dict:
        """The issues without the pull requests, the oldest change first, with ``since``."""
        items = sorted(
            (i for i in repository["issues"] if "pull_request" not in i),
            key=lambda i: (i["updated_at"], i["number"]),
        )
        if variables.get("since"):
            since = variables["since"].replace("+00:00", "Z")
            items = [i for i in items if i["updated_at"] >= since]
        return {"issues": self.page([self.item(i) for i in items], variables)}

    def pull_request_items(self, repository: dict, variables: dict) -> dict:
        """The pull requests, the last change first."""
        items = sorted(
            (i for i in repository["issues"] if "pull_request" in i),
            key=lambda i: (i["updated_at"], i["number"]),
            reverse=True,
        )
        return {"pullRequests": self.page([self.item(i) for i in items], variables)}

    def labels_page(self, repository: dict, variables: dict) -> dict:
        nodes = [self.label_node(label) for label in repository["labels"]]
        return {"labels": self.page(nodes, variables)}

    def labeled(self, repository: dict, variables: dict) -> dict:
        """The labels added to an issue or a pull request, the oldest first."""
        issue = repository["issues"][variables["number"] - 1]
        nodes = [
            {"label": event["label"]}
            for event in issue.get("events", [])
            if event["event"] == "labeled"
        ]
        return {"issueOrPullRequest": {"timelineItems": {"nodes": nodes[-100:]}}}

    def collaborator(self, repository: dict, variables: dict) -> dict:
        role = repository["collaborators"].get(variables["login"], "none")
        edges = [{"permission": role.upper()}] if role in self.READERS else []
        return {"collaborators": {"edges": edges}}

    def search(self, variables: dict) -> list[dict]:
        """The search of repositories or of accounts."""
        words = variables["words"].split()
        if variables["type"] == "USER":  # the accounts of the fake: of issues, reviews, ...
            text = words[0].lower()
            return [
                {"login": account["login"]}
                for login, account in self.known_accounts()
                if text in login
            ][: variables["first"]]
        text = next((w for w in words if ":" not in w), "").lower()
        user = next((w[5:] for w in words if w.startswith("user:")), "").lower()
        return [
            {"nameWithOwner": r["full_name"]}
            for r in self.repositories.values()
            if not r["private"]
            and text in r["name"].lower()
            and (not user or r["owner"]["login"].lower() == user)
        ][: variables["first"]]

    def pull_requests_page(self, repository: dict, variables: dict) -> dict:
        """The open pull requests with what the conditions need."""
        pulls = [i for i in repository["issues"] if "pull" in i and i["state"] == "open"]
        start = int(variables.get("after") or 0)
        size = variables.get("first", 50)
        page = pulls[start : start + size]
        nodes = []
        for issue in page:
            pull = issue["pull"]
            rollup = repository["checks"].get(pull["head"]["sha"])
            nodes.append(
                {
                    "number": issue["number"],
                    "headRefName": pull["head"]["ref"],
                    "headRefOid": pull["head"]["sha"],
                    "baseRefName": pull["base"]["ref"],
                    "mergeable": self.MERGEABLE[pull["mergeable"]],
                    "mergeStateStatus": pull["mergeable_state"].upper(),
                    "autoMergeRequest": {"enabledAt": "2026-11-01T09:00:00Z"}
                    if pull["auto_merge"]
                    else None,
                    "commits": {
                        "nodes": [
                            {"commit": {"statusCheckRollup": {"state": rollup} if rollup else None}}
                        ]
                    },
                }
            )
        more = start + size < len(pulls)
        info = {"hasNextPage": more, "endCursor": str(start + size) if more else None}
        return {"pullRequests": {"pageInfo": info, "nodes": nodes}}

    @staticmethod
    def public(repository: dict) -> dict:
        return {
            k: v
            for k, v in repository.items()
            if k not in ("pulls", "installation", "collaborators", "issues", "labels", "checks")
        }

    def token_of(self, request: httpx.Request) -> str:
        return request.headers.get("Authorization", "").removeprefix("Bearer ").strip()

    def sees(self, request: httpx.Request, repository: dict) -> bool:
        """Whether the token of a request sees a repository: private ones need an installation."""
        if not repository["private"]:
            return True
        return self.token_of(request) == f"installation-{repository['installation']}"

    def repositories_of(self, owner: str) -> list[dict]:
        return [
            self.public(r)
            for r in self.repositories.values()
            if r["owner"]["login"].lower() == owner.lower() and not r["private"]
        ]

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def writes(self) -> list[httpx.Request]:
        """The requests that would change something on GitHub, such as labels or comments."""
        return [
            r
            for r in self.requests
            if r.method not in ("GET", "HEAD")
            and not any(re.fullmatch(p, r.url.path) for p in self.NOT_WRITING)
            and not (r.url.path == "/graphql" and b"mutation" not in r.content)  # a query reads
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.unreachable:
            raise httpx.ConnectError("no network", request=request)
        if self.fail_with and self.fail_html:
            return httpx.Response(
                self.fail_with,
                text=self.fail_html,
                headers={"content-type": "text/html", "x-github-request-id": "C0DE:1234:5678"},
            )
        if self.fail_with:
            return httpx.Response(self.fail_with, json={"message": self.fail_message})
        if self.token_of(request) in self.refused_tokens:
            return httpx.Response(401, json={"message": "Bad credentials"})
        if request.method == "GET" and request.url.path == "/app/installations":
            return httpx.Response(200, json=self.installations)
        if request.method == "GET" and request.url.path == "/app":
            if not request.headers.get("Authorization", "").startswith("Bearer ey"):
                return httpx.Response(
                    401, json={"message": "A JSON web token could not be decoded"}
                )
            return httpx.Response(200, json=self.app)
        if request.method == "POST" and request.url.path == "/graphql":
            return self.graphql(request)
        answer = self.handle_repositories(request)
        if answer is not None:
            return answer
        match = re.fullmatch(r"/app-manifests/(?P<code>[^/]+)/conversions", request.url.path)
        if request.method == "POST" and match and match["code"] in self.manifest_codes:
            return httpx.Response(201, json=self.manifest_codes.pop(match["code"]))
        return httpx.Response(404, json={"message": "Not Found"})

    def handle_repositories(self, request: httpx.Request) -> httpx.Response | None:
        """The requests about repositories, organizations and installation tokens."""
        path = request.url.path
        token = self.token_of(request)
        match = re.fullmatch(r"/app/installations/(\d+)/access_tokens", path)
        if request.method == "POST" and match:
            if not token.startswith("ey"):
                return httpx.Response(401, json={"message": "A JSON web token is needed"})
            return httpx.Response(201, json={"token": f"installation-{match[1]}"})
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/issues/(\d+)/labels", path)
        if request.method == "POST" and match and token.startswith("installation-"):
            repository = self.repositories[match[1].lower()]
            issue = repository["issues"][int(match[2]) - 1]
            for name in json.loads(request.content)["labels"]:  # a new one is created
                label = self.add_label(match[1], name)
                if label not in issue["labels"]:
                    issue["labels"].append(label)
                issue.setdefault("events", []).append(
                    {"event": "labeled", "label": {"name": name}, "actor": {"login": "app[bot]"}}
                )
            self.touch(issue)
            return httpx.Response(200, json=issue["labels"])
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/issues/(\d+)/comments", path)
        if request.method == "POST" and match and token.startswith("installation-"):
            self.comment_count = getattr(self, "comment_count", 0) + 1
            comment = {
                "id": 70000 + self.comment_count,
                "issue": f"{match[1]}#{match[2]}",
                "body": json.loads(request.content)["body"],
            }
            self.comments[comment["id"]] = comment
            return httpx.Response(201, json=comment)
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/issues/comments/(\d+)", path)
        if request.method == "PATCH" and match and token.startswith("installation-"):
            comment = self.comments.get(int(match[2]))
            if comment is None:  # deleted on GitHub
                return httpx.Response(404, json={"message": "Not Found"})
            comment["body"] = json.loads(request.content)["body"]
            return httpx.Response(200, json=comment)
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/issues/(\d+)/labels/([^/]+)", path)
        if request.method == "DELETE" and match and token.startswith("installation-"):
            from urllib.parse import unquote

            issue = self.repositories[match[1].lower()]["issues"][int(match[2]) - 1]
            name = unquote(match[3])
            if not any(label["name"] == name for label in issue["labels"]):
                return httpx.Response(404, json={"message": "Label does not exist"})
            issue["labels"] = [label for label in issue["labels"] if label["name"] != name]
            issue.setdefault("events", []).append({"event": "unlabeled", "label": {"name": name}})
            self.touch(issue)
            return httpx.Response(200, json=issue["labels"])
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/labels", path)
        if request.method == "POST" and match and token.startswith("installation-"):
            fields = json.loads(request.content)
            labels = self.repositories[match[1].lower()]["labels"]
            if any(label["name"].lower() == fields["name"].lower() for label in labels):
                return httpx.Response(422, json={"message": "Validation Failed"})
            label = self.add_label(match[1], fields["name"], fields.get("description", ""))
            label["color"] = fields.get("color", label["color"])
            return httpx.Response(201, json=label)
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/labels/([^/]+)", path)
        if request.method == "DELETE" and match and token.startswith("installation-"):
            from urllib.parse import unquote

            repository = self.repositories[match[1].lower()]
            name = unquote(match[2])
            if not any(label["name"] == name for label in repository["labels"]):
                return httpx.Response(404, json={"message": "Not Found"})
            repository["labels"] = [it for it in repository["labels"] if it["name"] != name]
            for issue in repository["issues"]:  # GitHub removes it from the issues, too
                if any(label["name"] == name for label in issue["labels"]):
                    issue["labels"] = [it for it in issue["labels"] if it["name"] != name]
                    self.touch(issue)
            return httpx.Response(204)
        if request.method == "PATCH" and match and token.startswith("installation-"):
            from urllib.parse import unquote

            fields = json.loads(request.content)
            labels = self.repositories[match[1].lower()]["labels"]
            new = fields.get("new_name", "").lower()
            if new and any(
                label["name"].lower() == new and label["name"] != unquote(match[2])
                for label in labels
            ):
                return httpx.Response(422, json={"message": "Validation Failed"})  # taken
            for label in labels:
                if label["name"] == unquote(match[2]):
                    label["name"] = fields.get("new_name", label["name"])
                    for key in ("color", "description"):
                        label[key] = fields.get(key, label[key])
                    return httpx.Response(200, json=label)
            return httpx.Response(404, json={"message": "Not Found"})
        if request.method != "GET":
            return None
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)(/.*)?", path)
        if not match:
            return None
        repository = self.repositories.get(match[1].lower())
        rest = match[2] or ""
        if repository is None:
            return httpx.Response(404, json={"message": "Not Found"})
        if rest == "/installation":
            if not token.startswith("ey") or repository["installation"] is None:
                return httpx.Response(404, json={"message": "Not Found"})
            installation = next(
                i for i in self.installations if i["id"] == repository["installation"]
            )
            return httpx.Response(200, json=installation)
        return None
