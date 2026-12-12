The dashboard reads all data of GitHub with its GraphQL API: the repositories, their issues, pull requests and
labels, and the lists and searches of repositories and people. It uses the REST API only for what GraphQL does
not have, the GitHub App and its installations, and to write labels and comments. GraphQL needs a token: a
repository without the GitHub App is read with the setting ``GITHUB_TOKEN``, and without it shows the new error
:class:`~pycal_dashboard.errors.github.GitHubTokenNeeded`. The authors of issues and pull requests show their
GitHub name. All repositories are read again once after the update.
