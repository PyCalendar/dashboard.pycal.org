"""The privacy policy: which data of people the site keeps, and who gets which of it.

The page *Privacy* (``/about/privacy/``) shows these lists. They must say the truth at every
version: ``tests/test_privacy.py`` fails when a model or a field is added without being listed
in :data:`MODELS`, and when a page loads anything from another site than those of
:data:`EXTERNAL_HOSTS`.
"""

from django.conf import settings
from django.utils.functional import lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext


def bots_why() -> str:
    """Why the protection against bots keeps its log, and for how many days.

    Returns:
        The text, translated, with ``%(site_name)s`` left for the page to fill in.
    """
    days = settings.DJANGO_WAF_LOG_RETENTION_DAYS
    return ngettext(
        "To keep %(site_name)s fast for people when programs read it; deleted after %(days)d day.",
        "To keep %(site_name)s fast for people when programs read it; deleted after %(days)d days.",
        days,
    ) % {"days": days, "site_name": "%(site_name)s"}


# The data that the site keeps of people: what, whose, who sees it, and why.
DATA = {
    "account": {
        "what": _(
            "Your account on GitHub as GitHub describes it when you sign in: your GitHub handle "
            "and id, your GitHub name, your avatar and the other public details of your profile; "
            "your verified email addresses; the time you signed in."
        ),
        "whose": _("People who sign in"),
        "seen_by": _("You and the people who run %(site_name)s"),
        "why": _("To know who you are, and to send you the emails you choose."),
    },
    "token": {
        "what": _(
            "The token that GitHub gives %(site_name)s when you sign in, with the scopes "
            "user:email "
            "and read:org."
        ),
        "whose": _("People who sign in"),
        "seen_by": _("Nobody: %(site_name)s uses it for you"),
        "why": _(
            "To list your organizations and the repositories you may add to a project, and to "
            "check that you may read a private repository."
        ),
    },
    "preferences": {
        "what": _("Your language, your colors and the emails you want."),
        "whose": _("People who sign in"),
        "seen_by": _("You and the people who run %(site_name)s"),
        "why": _("To show %(site_name)s as you like on every device."),
    },
    "projects": {
        "what": _(
            "The projects you create, the role of each collaborator with their GitHub handle, "
            "who skipped a step or a quality check for a pull request, when, and why, and the "
            "GitHub handles of "
            "the authors whose pull requests get the message of PR Sync, which writers add or "
            "the authors themselves on the page of signing up."
        ),
        "whose": _("Collaborators of projects"),
        "seen_by": _(
            "Everybody sees public projects; only the collaborators see the private projects, "
            "and only those who may change a project see who its collaborators are. Everybody "
            "who sees a pull request sees who skipped a step or a quality check for it; only "
            "those who may change "
            "the project see why, and the backups that they download hold the roles and the "
            "reasons, too."
        ),
        "why": _("To show the projects and to decide who may change them."),
    },
    "github": {
        "what": _(
            "The issues and pull requests of the repositories of the projects: their title, "
            "description and times, who created and who closed them, and the reviews of the pull "
            "requests: who gave them, when, and whether they approved; of these people their "
            "GitHub handle, id, GitHub name and the address of their avatar. %(site_name)s counts "
            "with them how many pull requests a person opened and reviewed in a project, and "
            "shows them on the page of the person in the project and, for all projects that a "
            "visitor sees, on the page of the person."
        ),
        "whose": _("People on GitHub, also those who never use %(site_name)s"),
        "seen_by": _(
            "Everybody, for public repositories, as on GitHub; for private repositories, only "
            "the collaborators of their private projects."
        ),
        "why": _("To show the work of the community together."),
    },
    "installations": {
        "what": _(
            "The installations of the GitHub App: the account, its permissions, and the GitHub "
            "ids of the people who installed or changed it."
        ),
        "whose": _("People who install the GitHub App"),
        "seen_by": _(
            "The people who run %(site_name)s; the account and the permissions of the "
            "installation on a repository: everybody who sees a project with it"
        ),
        "why": _("To email them when the app needs more permissions."),
    },
    "notifications": {
        "what": _(
            "Your notifications, such as an installation of the GitHub App that needs more "
            "permissions, and when you read them."
        ),
        "whose": _("People who sign in"),
        "seen_by": _("You and the people who run %(site_name)s"),
        "why": _("To tell you what to do, until it is done."),
    },
    "log": {
        "what": _(
            "The log of %(site_name)s and the webhooks GitHub sent: what happened, when, and the "
            "GitHub handle of who caused it."
        ),
        "whose": _("People who sign in or act on the repositories"),
        "seen_by": _("The people who run %(site_name)s"),
        "why": _("To find and solve errors."),
    },
    "bots": {
        "what": _(
            "The protection against bots: the address, the browser, the page and the time of "
            "requests that it refused or asked to solve a puzzle, and of a sample of the others; "
            "per address, how often it asked and refused; the rules against addresses and "
            "browsers; the puzzles it gave. The counters of visitors who are not signed in keep "
            "the addresses only as hashes, for at most an hour."
        ),
        "whose": _("Everybody who visits %(site_name)s without signing in"),
        "seen_by": _("The people who run %(site_name)s"),
        "why": lazy(bots_why, str)(),
    },
    "requests": {
        "what": _(
            "Every request in the log of the server: the address it came from, the time, the "
            "page and the browser."
        ),
        "whose": _("Everybody who visits %(site_name)s"),
        "seen_by": _("The people who run %(site_name)s and its server"),
        "why": _("To keep %(site_name)s running and safe."),
    },
}

# Every model of the site and of the packages it keeps data in, with the entry of DATA that
# describes it and all its fields; None for models without data of people, with their fields
# too, so that a new field is looked at. tests/test_privacy.py compares them to the models.
MODELS = {
    "pycal_dashboard.Profile": ("account", {"id", "user", "github_name", "github_id"}),
    "pycal_dashboard.GitHubUser": (
        "github",
        {"id", "github_id", "login", "name", "avatar_url", "type", "user"},
    ),
    "pycal_dashboard.Preferences": (
        "preferences",
        {"id", "user", "language", "theme", "email_permissions"},
    ),
    "pycal_dashboard.Project": (
        "projects",
        {
            "id",
            "slug",
            "name",
            "description",
            "public",
            "step_labels",
            "hidden_tabs",
            "created_by",
            "created",
            "updated",
        },
    ),
    "pycal_dashboard.ProjectMember": ("projects", {"id", "project", "user", "role", "added"}),
    "pycal_dashboard.ProjectSlug": (None, {"id", "slug", "project", "since", "until"}),
    "pycal_dashboard.ProjectSnapshot": (
        "projects",
        {"id", "project", "text", "created", "created_by"},
    ),
    "pycal_dashboard.PullRequestStep": (
        None,
        {
            "id",
            "project",
            "filter",
            "name",
            "summary",
            "conditions",
            "position",
            "hidden",
            "color",
            "actions",
            "skip_authors",
            "created",
            "updated",
        },
    ),
    "pycal_dashboard.PullRequestPlace": (
        None,
        {"id", "project", "issue", "step", "chosen", "labeled", "updated"},
    ),
    "pycal_dashboard.StepLabel": (
        None,
        {"id", "step", "repository", "node_id", "name", "color", "updated"},
    ),
    "pycal_dashboard.StepSkip": ("projects", {"id", "step", "issue", "user", "reason", "created"}),
    "pycal_dashboard.CheckSkip": (
        "projects",
        {"id", "step", "issue", "condition", "user", "reason", "created"},
    ),
    "pycal_dashboard.PullRequestMessage": (
        "projects",
        {
            "id",
            "project",
            "template",
            "draft",
            "listed",
            "to_listed",
            "authors",
            "to_authors",
            "signup_text",
            "to_new",
            "new_since",
            "to_open",
            "to_closed",
            "updated",
            "updated_by",
        },
    ),
    "pycal_dashboard.PullRequestComment": (
        None,
        {"id", "project", "issue", "github_id", "digest", "updated"},
    ),
    "pycal_dashboard.PullRequestFilter": (
        "projects",
        {"id", "project", "name", "description", "columns", "created_by", "created", "updated"},
    ),
    "pycal_dashboard.Issue": (
        "github",
        {
            "id",
            "repository",
            "number",
            "github_id",
            "pull_request",
            "title",
            "author",
            "description",
            "author_association",
            "draft",
            "state",
            "created",
            "closed",
            "merged",
            "changed",
            "closed_by",
        },
    ),
    "pycal_dashboard.SiteSettings": (None, {"id", "image_hosts", "updated"}),
    "pycal_dashboard.Review": (
        "github",
        {"id", "github_id", "issue", "author", "state", "submitted"},
    ),
    "pycal_dashboard.Label": (
        None,
        {"id", "repository", "node_id", "name", "description", "color"},
    ),
    "pycal_dashboard.PullRequestState": (
        None,
        {
            "id",
            "issue",
            "head_sha",
            "head_ref",
            "base_ref",
            "mergeable",
            "mergeable_state",
            "auto_merge",
            "checks",
            "checks_complete",
            "updated",
            "checks_updated",
        },
    ),
    "pycal_dashboard.Repository": (
        None,
        {
            "id",
            "full_name",
            "github_id",
            "private",
            "description",
            "installation",
            "open_issues",
            "open_pull_requests",
            "updated",
            "error_code",
            "error_detail",
            "error_at",
            "data_version",
            "issues_changed",
            "reviews_changed",
            "created",
        },
    ),
    "pycal_dashboard.Installation": (
        "installations",
        {
            "id",
            "github_id",
            "account_login",
            "account_type",
            "permissions",
            "events",
            "admin_github_ids",
            "permissions_notified",
            "suspended",
            "removed",
            "created",
            "updated",
        },
    ),
    "pycal_dashboard.UpdateJob": (
        "projects",
        {
            "id",
            "project",
            "repository",
            "requested_by",
            "status",
            "done",
            "total",
            "errors",
            "created",
            "started",
            "finished",
        },
    ),
    "pycal_dashboard.LogTrigger": (
        "log",
        {"id", "kind", "summary", "created", "actor_login", "repository", "delivery"},
    ),
    "pycal_dashboard.LogAction": ("log", {"id", "trigger", "kind", "text", "created"}),
    "pycal_dashboard.WebhookDelivery": (
        "log",
        {
            "id",
            "delivery",
            "event",
            "action",
            "repository",
            "received",
            "outcome",
            "error",
            "detail",
            "payload",
            "handled",
        },
    ),
    "pycal_dashboard.Notification": (
        "notifications",
        {"id", "user", "kind", "key", "params", "url", "created", "updated", "read", "resolved"},
    ),
    "auth.User": (
        "account",
        {
            "id",
            "password",
            "last_login",
            "is_superuser",
            "username",
            "first_name",
            "last_name",
            "email",
            "is_staff",
            "is_active",
            "date_joined",
        },
    ),
    "socialaccount.SocialAccount": (
        "account",
        {"id", "user", "provider", "uid", "last_login", "date_joined", "extra_data"},
    ),
    "socialaccount.SocialToken": (
        "token",
        {"id", "app", "account", "token", "token_secret", "expires_at"},
    ),
    "account.EmailAddress": ("account", {"id", "user", "email", "verified", "primary"}),
    # the protection against bots (django-waf)
    "django_waf.RequestLog": (
        "bots",
        {
            "anomaly_score",
            "country_code",
            "created_at",
            "fingerprint_verdict",
            "http_fingerprint",
            "id",
            "ip_address",
            "matched_rule_id",
            "matched_rule_type",
            "method",
            "path",
            "referer",
            "response_code",
            "source",
            "source_event_id",
            "timestamp",
            "updated_at",
            "user_agent",
            "verdict",
        },
    ),
    "django_waf.IPReputation": (
        "bots",
        {
            "blocked_requests",
            "challenge_failures",
            "challenge_passes",
            "challenged_requests",
            "created_at",
            "distinct_ua_count",
            "id",
            "ip_address",
            "last_seen_at",
            "threat_score",
            "total_requests",
            "updated_at",
            "window_end",
            "window_start",
        },
    ),
    "django_waf.ChallengeToken": (
        "bots",
        {
            "created_at",
            "difficulty",
            "expires_at",
            "id",
            "ip_address",
            "issued_at",
            "nonce",
            "solved_at",
            "status",
            "token",
            "updated_at",
        },
    ),
    "django_waf.BlockRule": (
        "bots",
        {
            "action",
            "confidence",
            "created_at",
            "detectors",
            "expires_at",
            "feed_first_seen",
            "feed_reporters",
            "hit_count",
            "id",
            "is_active",
            "last_hit_at",
            "match_type",
            "name",
            "notes",
            "pattern",
            "priority",
            "review_status",
            "reviewed_at",
            "rule_type",
            "source",
            "updated_at",
        },
    ),
    "django_waf.AllowRule": (
        "bots",
        {
            "confidence",
            "created_at",
            "expires_at",
            "feed_first_seen",
            "feed_reporters",
            "id",
            "is_active",
            "match_type",
            "name",
            "notes",
            "pattern",
            "rdns_pattern",
            "rule_type",
            "source",
            "updated_at",
            "verify_rdns",
        },
    ),
}

# Who else gets data of people, and which.
PARTIES = [
    {
        "name": _("GitHub"),
        "gets": _(
            "When you sign in, GitHub tells %(site_name)s who you are; %(site_name)s asks GitHub "
            "for "
            "repositories, issues and pull requests with your token or that of the GitHub App, "
            "and, while you type a GitHub handle, for the accounts whose GitHub handle is like "
            "what you typed, with your token. "
            "The GitHub App adds and removes labels on pull requests that enter or complete a "
            "step of a project, and writes the message of a project as a comment on its pull "
            "requests, as the writers of the project set them. "
            "Your browser loads the avatars of people from GitHub "
            "(avatars.githubusercontent.com), which sees the address of your browser, but not "
            "the page: %(site_name)s sends no referrer. Links to GitHub lead there."
        ),
        "policy": "https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement",
    },
    {
        "name": _("The mail server of %(site_name)s"),
        "gets": _(
            "Your email address and the text of each email %(site_name)s sends you, such as the "
            "notice that an installation needs more permissions."
        ),
        "policy": "",
    },
    {
        "name": _("The server and the people who run %(site_name)s"),
        "gets": _(
            "Everything %(site_name)s keeps: they run the server and see the Django admin, the log "
            "and the webhooks GitHub sent."
        ),
        "policy": "",
    },
]

# The hosts of other sites that the pages load anything from, such as images. Nothing else
# comes from other sites: no fonts, scripts or styles. tests/test_privacy.py checks it.
EXTERNAL_HOSTS = {"avatars.githubusercontent.com"}

# The cookies of the site; it has no others, also none of other sites.
COOKIES = [
    (
        "sessionid",
        _("Keeps you signed in, and the reason of a skip that you typed until you signed in."),
    ),
    ("csrftoken", _("Protects the forms against other sites.")),
    ("django_language", _("The language you chose.")),
    ("theme", _("The colors you chose.")),
    (
        "waf_pass",
        _(
            "Says that your browser solved the puzzle against bots, for your address, so that it "
            "is not asked again for a while."
        ),
    ),
]
