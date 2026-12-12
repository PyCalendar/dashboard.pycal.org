=================
JSON of the pages
=================

Every public page has its information as JSON at the address of the page with
``.json`` instead of the last ``/``. The start page has ``/index.json``.

.. list-table::
   :header-rows: 1

   * - Page
     - JSON
   * - ``/``
     - ``/index.json``: ``site``, ``version`` and ``commit`` of the site,
       ``github_app`` (whether the GitHub App is registered), ``sign_in``
       (whether people can sign in), ``organizations``, ``documentation``,
       ``pages``, the JSON of the other pages, and ``agents``, the guideline
       for agents
   * - ``/about/``
     - ``/about.json``: ``build`` (version, commit, time of the build) and
       ``github_app`` (its permissions, events and organizations)
   * - ``/licenses/``
     - ``/licenses.json``: ``license`` of the project, the ``licenses`` in
       ``LICENSES/``, the code from other projects (``reused``) and the Python
       ``packages``
   * - ``/projects/``
     - ``/projects.json``: the public ``projects``, each with its ``name``,
       ``slug``, ``description``, ``url`` and public ``repositories``
   * - ``/projects/<slug>/pull-requests/``
     - ``/projects/<slug>/pull-requests.json``: the pull requests of a public
       project, the newest first, with ``page`` and ``per_page`` (10, 25, 50 or
       100, at most 100) and the columns of conditions ``col`` as on the page,
       see :ref:`condition-columns`: each with its
       ``repository``, ``number``, ``title``, ``url``, ``author``, ``status``,
       times and ``conditions``, whether each column applies (``null`` while
       not known)
   * - ``/projects/<slug>/pull-requests/filters/``
     - ``/projects/<slug>/pull-requests/filters.json``: the saved filters of a public project:
       each with its ``name``, ``description``, ``columns`` (those joined by
       AND start with its number, such as ``and1~status~applies~open``, see
       :ref:`and-conditions`, and the NOT of a condition with ``not~``), ``count`` of pull requests and the address of its
       ``pull_requests``
   * - ``/projects/<slug>/pull/<number>/``
     - ``/projects/<slug>/pull/<number>.json``: a pull request of a public
       project, with its ``repository``, ``number``, ``title``, ``url``,
       ``author``, ``status`` and times, ``step``, the id of the step it is in
       (``null`` in none), and the ``steps`` of the project, see
       :ref:`pull-request-page`: each with its ``id``, ``name``, ``number``,
       whether it is ``complete``, how many quality checks are ``done`` of the
       ``total``, and its ``tasks``, each with its ``condition`` (of
       conditions joined by AND, their columns joined with ``&``; by OR, with
       ``|``),
       ``sentence``, ``state`` (``todo``, ``done``, ``skipped`` or
       ``unknown``), whether it is ``skipped`` (not why, see :ref:`skips`),
       ``summary`` and ``evidence``, the links that show why its condition
       holds or not, each with ``text`` and ``url``. When several repositories have a pull request of the
       number, it lists them as ``pull_requests``: ``?repository=owner/name``
       chooses one
   * - ``/projects/<slug>/``
     - ``/projects/<slug>.json``: a public
       project with its ``open_issues``,
       ``open_pull_requests``, when it was ``updated``, and its
       ``repositories`` with their numbers. The ``app`` of each repository is
       the installation of the GitHub App on it (``null`` without one): whether
       it is ``installed`` (neither removed nor suspended), its ``account``, the
       ``permissions`` and ``events`` that its owners accepted, as GitHub last
       told, and the ``missing_permissions`` and ``missing_events`` of those
       that ``app_requires``: the ``permissions`` and ``events`` that
       dashboard.pycal.org needs, see :doc:`/reference/permissions`

The JSON holds what a visitor who is not signed in sees, also when the request
carries the cookie of a session. Pages for signed-in people, such as
``/account/``, have no JSON. Private projects have none.

Read it from other sites
========================

Every answer has the headers of CORS, ``Access-Control-Allow-Origin: *``, so
JavaScript on any site can read it:

.. code-block:: javascript

   const site = "https://dashboard.pycal.org";
   const start = await (await fetch(`${site}/index.json`)).json();
   console.log(start.github_app ? "The GitHub App is registered" : "No GitHub App yet");

Or with ``curl``:

.. code-block:: shell

   curl https://dashboard.pycal.org/index.json

Failures
========

A failure is JSON with ``error``, ``status`` and ``detail``:

``NotFound`` (404)
   The page has no JSON, such as ``/account.json``, or does not exist.
``MethodNotAllowed`` (405)
   The JSON can only be read: ``GET``, ``HEAD`` and ``OPTIONS``.

An error of the site in a page is JSON with ``error``, ``title``, ``detail`` and
``documentation``, the link to its description in :doc:`errors`.

.. _agents:

Agents and robots
=================

``/llms.txt`` is the guideline for agents, in Markdown as `llms.txt
<https://llmstxt.org/>`_ proposes: the JSON of every public page, what it
holds, and how to navigate from ``/projects.json`` to the projects and their
pull requests. ``/robots.txt`` lets robots read the public pages and their JSON
and keeps them out of the pages of people, the setup and the admin, and out of
the addresses that only show the same pages again: a pull request with a chosen
step (``?step=``), the table with columns (``?col=``), the badges and the
review of the message. Without them, a crawler would read every pull request
with every step. It points agents to ``/llms.txt``.

Both are made from ``pycal_dashboard/json_api.py``: a new page with JSON goes
there, and ``tests/test_agents.py`` checks that every page with JSON is in it,
that each of its addresses answers, and that this page documents it.
