"""The queue of the updates of projects: add one, take the next, run it."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import timedelta
from typing import TYPE_CHECKING

from django.conf import settings
from django.db import OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from pycal_dashboard.github.data_version import DATA_VERSION
from pycal_dashboard.models import Project, Repository, UpdateJob

from .project_status import FRESH
from .repository_update import RepositoryUpdate
from .update_worker import UpdateWorker

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser
    from django.contrib.auth.models import AnonymousUser


# a job that runs longer was stopped, such as with its process: it is taken again
STUCK = timedelta(minutes=10)
# a repository whose update ended this recently is not updated again because it is stale
RETRY = timedelta(hours=1)
# how often a write is tried while another writes to SQLite, with this pause between
ATTEMPTS = 5
PAUSE = 0.2

log = logging.getLogger(__name__)


def retrying(write: Callable):
    """Run a write to the database again while the database is busy, such as SQLite.

    Parameters:
        write: The write.

    Returns:
        What it returns.

    Raises:
        OperationalError: The database stayed busy.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return write()
        except OperationalError:
            if attempt == ATTEMPTS:
                raise
            time.sleep(PAUSE * attempt)
    return None  # never reached


class UpdateQueue:
    """Updates of projects, which the worker runs one after another in the background."""

    @staticmethod
    def add(
        project: Project,
        user: AbstractBaseUser | AnonymousUser | None = None,
        changed: bool = False,
        start: bool = True,
    ) -> UpdateJob:
        """Queue an update of a project, unless one waits or runs, and start the worker.

        Parameters:
            project: The project.
            user: Who asked for it, None for the site.
            changed: The repositories of the project changed: an update that runs already read
                them before, so only a waiting one reads the new ones too.
            start: Start the worker thread of this process; False for a command that ends
                before the job, whose job ``manage.py update_projects`` runs.

        Returns:
            The job that waits or runs.
        """
        waiting = (UpdateJob.QUEUED,) if changed else UpdateJob.ACTIVE
        job = UpdateJob.objects.filter(project=project, status__in=waiting).first()
        if job is None:
            job = UpdateJob.objects.create(
                project=project, requested_by=user, total=project.repositories.count()
            )
        if start:
            UpdateWorker.start()
        return job

    @staticmethod
    def add_repository(repository: Repository, start: bool = True) -> UpdateJob:
        """Queue an update of one repository, unless one waits, and start the worker.

        Activity on GitHub, which a webhook tells of, updates the repository it is about: only
        what changed since its last update.

        Parameters:
            repository: The repository.
            start: Start the worker thread of this process, see :meth:`add`.

        Returns:
            The job that waits.
        """
        job = UpdateJob.objects.filter(repository=repository, status=UpdateJob.QUEUED).first()
        if job is None:
            job = UpdateJob.objects.create(repository=repository, total=1)
        if start:
            UpdateWorker.start()
        return job

    @classmethod
    def stale(cls, project: Project | None = None, start: bool = True) -> int:
        """Queue the updates of the repositories whose data may be out of date.

        A repository of a project that was not read in the last day (``FRESH``) is read again:
        also what no webhook tells of. So is one whose last update failed, such as when GitHub
        limited the requests, and, with ``GITHUB_TOKEN``, one without the GitHub App whose pull
        requests were never read in detail (GraphQL needs a token). One whose update ended in the
        last hour waits, so that GitHub is not asked again at every view of its page.

        Parameters:
            project: Only its repositories; None for those of every project.
            start: Start the worker thread of this process, see :meth:`add`.

        Returns:
            How many repositories wait for an update.
        """
        now = timezone.now()
        found = Repository.objects.filter(projects__isnull=False)
        if project is not None:
            found = found.filter(projects=project)
        out_of_date = Q(updated__isnull=True) | Q(updated__lt=now - FRESH) | ~Q(error_code="")
        if settings.GITHUB_TOKEN:  # read in detail for the first time with the token
            out_of_date |= Q(installation__isnull=True, reviews_changed__isnull=True)
        found = found.filter(out_of_date).exclude(updates__finished__gt=now - RETRY)
        repositories = list(found.distinct())
        for repository in repositories:
            cls.add_repository(repository, start=start)
        return len(repositories)

    @classmethod
    def outdated(cls) -> int:
        """Queue the updates of the projects whose repositories have older data from GitHub.

        A repository read with an older version of what the site keeps of GitHub, or never read
        completely, has ``data_version`` below :data:`DATA_VERSION`; ``manage.py prepare`` calls
        this after the migration.

        Returns:
            How many projects wait for an update.
        """
        projects = Project.objects.filter(repositories__data_version__lt=DATA_VERSION).distinct()
        for project in projects:
            cls.add(project, start=False)
        return len(projects)

    @staticmethod
    def claim() -> UpdateJob | None:
        """Take the oldest job that waits, or one that got stuck, and mark it as running.

        Only one worker gets a job, also if several look at the same time.

        Returns:
            The job, None if none waits.
        """
        stuck = timezone.now() - STUCK
        for job in UpdateJob.objects.filter(status=UpdateJob.QUEUED).order_by("created")[:1]:
            taken = UpdateJob.objects.filter(pk=job.pk, status=UpdateJob.QUEUED)
            if taken.update(status=UpdateJob.RUNNING, started=timezone.now()):
                job.refresh_from_db()
                return job
        for job in UpdateJob.objects.filter(status=UpdateJob.RUNNING, started__lt=stuck)[:1]:
            taken = UpdateJob.objects.filter(pk=job.pk, started=job.started)
            if taken.update(started=timezone.now(), done=0, errors=0):
                job.refresh_from_db()
                return job
        return None

    @classmethod
    def run(cls, job: UpdateJob) -> UpdateJob:
        """Read every repository of the project of a job, or its repository, and count them.

        Parameters:
            job: The claimed job.

        Returns:
            The job, done.
        """
        if job.repository_id:
            repositories = [job.repository]
        else:
            repositories = list(job.project.repositories.all())
        job.total = len(repositories)
        retrying(lambda: job.save(update_fields=["total"]))
        for repository in repositories:
            if UpdateWorker.stopping():  # the job is taken again later
                return job
            if not retrying(RepositoryUpdate(repository).run):
                job.errors += 1
            job.done += 1
            retrying(lambda: job.save(update_fields=["done", "errors"]))
        retrying(lambda: cls.finish(job, UpdateJob.DONE))
        return job

    @staticmethod
    def finish(job: UpdateJob, status: str) -> None:
        """End a job; a done one marks its project as updated.

        Parameters:
            job: The job.
            status: ``done`` or ``failed``.
        """
        with transaction.atomic():
            job.status = status
            job.finished = timezone.now()
            job.save(update_fields=["status", "finished"])
            # the time of the last update of the projects follows the repositories: receivers.py

    @classmethod
    def work(cls) -> int:
        """Run the jobs until none waits.

        Returns:
            How many jobs ran.
        """
        count = 0
        while not UpdateWorker.stopping() and (job := retrying(cls.claim)) is not None:
            try:
                cls.run(job)
            except Exception:  # the job ends as failed; the next ones run
                log.exception("The update of %s failed", job.project)
                retrying(lambda: cls.finish(job, UpdateJob.FAILED))  # noqa: B023
            count += 1
        return count
