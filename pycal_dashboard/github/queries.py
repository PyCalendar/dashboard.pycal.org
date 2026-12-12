"""The queries of GraphQL that the site asks GitHub: it reads all data of GitHub with them.

The REST API serves only what GraphQL does not have: the GitHub App, its installations and
their tokens (``AppCheck``, ``InstallationToken``), and the writes, such as of labels.
``tests/quality/test_graphql.py`` checks that nothing else reads with REST. Each query has a
name, by which the fake GitHub of the tests answers it.

``PULL_REQUESTS`` reads the open pull requests of a repository, ``first`` a page; ``FIELDS`` is
replaced by the fragments of the data specs of the conditions (``DataSpec.graphql``), so that
one query reads all they need: merging, auto-merge and the checks of the last commit.
"""

PULL_REQUESTS = """
query PullRequests($owner: String!, $name: String!, $after: String, $first: Int!) {
  rateLimit { cost remaining resetAt }
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: $first, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { number FIELDS }
    }
  }
}
"""

# a person on GitHub, as the site keeps them (GitHubUser): users and bots have a databaseId,
# users their GitHub name
ACTOR = "__typename login avatarUrl ... on User { databaseId name } ... on Bot { databaseId }"

# ``REVIEWS`` reads all pull requests of a repository, the last changed first, with their
# reviews and who closed them: ReviewsData stops at those it read before.
REVIEWS = """
query Reviews($owner: String!, $name: String!, $after: String, $first: Int!) {
  rateLimit { cost remaining resetAt }
  repository(owner: $owner, name: $name) {
    pullRequests(first: $first, after: $after, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number
        updatedAt
        reviews(first: 100) { nodes { databaseId state submittedAt author { ACTOR } } }
        timelineItems(itemTypes: [CLOSED_EVENT], last: 1) {
          nodes { ... on ClosedEvent { actor { ACTOR } } }
        }
      }
    }
  }
}
""".replace("ACTOR", ACTOR)

RATE = "rateLimit { cost remaining resetAt }"

# a repository as the site keeps it (Repository), with its open issues and pull requests
REPOSITORY = """
query Repository($owner: String!, $name: String!) {
  RATE
  repository(owner: $owner, name: $name) {
    databaseId nameWithOwner name isPrivate description
    issues(states: OPEN) { totalCount }
    pullRequests(states: OPEN) { totalCount }
  }
}
""".replace("RATE", RATE)

# a label as the site keeps it (Label): GitHub finds it by its id also after a rename
LABEL = "id name description color"

# an issue or a pull request as the site keeps it (Issue)
ITEM = """
databaseId number title body authorAssociation state createdAt closedAt updatedAt
author { ACTOR }
labels(first: 100) { nodes { LABEL } }
""".replace("ACTOR", ACTOR).replace("LABEL", LABEL)

# the issues of a repository, open and closed, the oldest change first; ``issues_query`` gives
# it with or without the time since which they changed
ISSUES = """
query Issues($owner: String!, $name: String!, $after: String, $first: Int! SINCE) {
  RATE
  repository(owner: $owner, name: $name) {
    issues(first: $first, after: $after, orderBy: {field: UPDATED_AT, direction: ASC} FILTER) {
      pageInfo { hasNextPage endCursor }
      nodes { ITEM }
    }
  }
}
""".replace("RATE", RATE).replace("ITEM", ITEM)

# the pull requests of a repository, open and closed, the last change first
PULL_REQUEST_ITEMS = """
query PullRequestItems($owner: String!, $name: String!, $after: String, $first: Int!) {
  RATE
  repository(owner: $owner, name: $name) {
    pullRequests(first: $first, after: $after, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { ITEM isDraft mergedAt }
    }
  }
}
""".replace("RATE", RATE).replace("ITEM", ITEM)

# all labels of a repository, also those that nothing carries
LABELS = """
query Labels($owner: String!, $name: String!, $after: String, $first: Int!) {
  RATE
  repository(owner: $owner, name: $name) {
    labels(first: $first, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { LABEL }
    }
  }
}
""".replace("RATE", RATE).replace("LABEL", LABEL)

# the last labels added to an issue or a pull request, the oldest first
LABELED = """
query Labeled($owner: String!, $name: String!, $number: Int!) {
  RATE
  repository(owner: $owner, name: $name) {
    issueOrPullRequest(number: $number) {
      ... on Issue { timelineItems(itemTypes: [LABELED_EVENT], last: 100) { NODES } }
      ... on PullRequest { timelineItems(itemTypes: [LABELED_EVENT], last: 100) { NODES } }
    }
  }
}
""".replace("RATE", RATE).replace("NODES", "nodes { ... on LabeledEvent { label { name } } }")

# whether a person may read a repository, asked with the token of its installation
COLLABORATOR = """
query Collaborator($owner: String!, $name: String!, $login: String!) {
  RATE
  repository(owner: $owner, name: $name) {
    collaborators(login: $login, first: 1) { edges { permission } }
  }
}
""".replace("RATE", RATE)

# the repository fields of the lists of a person (PersonClient)
LISTED = "databaseId nameWithOwner name isPrivate description"

# the organizations of the person who signed in
ORGANIZATIONS = """
query Organizations($after: String, $first: Int!) {
  RATE
  viewer { organizations(first: $first, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { login }
  } }
}
""".replace("RATE", RATE)

# the repositories that a person or an organization owns
OWNER_REPOSITORIES = """
query OwnerRepositories($owner: String!, $after: String, $first: Int!) {
  RATE
  repositoryOwner(login: $owner) {
    repositories(first: $first, after: $after, ownerAffiliations: [OWNER]) {
      pageInfo { hasNextPage endCursor }
      nodes { LISTED }
    }
  }
}
""".replace("RATE", RATE).replace("LISTED", LISTED)

# the search of GitHub for repositories or for accounts
SEARCH = """
query Search($words: String!, $type: SearchType!, $first: Int!) {
  RATE
  search(query: $words, type: $type, first: $first) {
    nodes {
      ... on Repository { nameWithOwner }
      ... on User { login }
      ... on Organization { login }
    }
  }
}
""".replace("RATE", RATE)


def issues_query(since: bool) -> str:
    """The query of the issues of a repository.

    Parameters:
        since: Whether it reads only the issues changed since the variable ``since``.

    Returns:
        The query :data:`ISSUES`.
    """
    if since:
        return ISSUES.replace("SINCE", ", $since: DateTime!").replace(
            "FILTER", ", filterBy: {since: $since}"
        )
    return ISSUES.replace(" SINCE", "").replace(" FILTER", "")
