from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Condition, Event, Thread

logger = logging.getLogger(__name__)


class InProcessAssessmentQueue:
    """Bounded in-process queue for local dev and per-pod volatile deployments."""

    mode = "in_process"

    def __init__(self, app, enabled: bool, *, max_workers: int = 2) -> None:
        self._app = app
        self._enabled = enabled
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, int(max_workers)),
            thread_name_prefix="cpf-fcv-inprocess",
        )

    def enqueue(self, assessment_id: str) -> None:
        if not self._enabled:
            return
        from .routes import run_assessment

        future = self._executor.submit(run_assessment, self._app, assessment_id)
        future.add_done_callback(_log_unhandled_failure)


def _log_unhandled_failure(future) -> None:
    error = future.exception()
    if error is not None:
        logger.error("assessment_inprocess_unhandled error_type=%s", type(error).__name__)


class PersistentAssessmentWorker:
    """Single-instance worker pool with durable claim and restart recovery.

    Up to ``concurrency`` reviews run at once; later submissions wait in the
    store's FIFO queue. Store methods open one SQLite connection per call and
    claim atomically (BEGIN IMMEDIATE under a process lock), so threads never
    share a connection or claim the same review.
    """

    mode = "persistent_worker"

    def __init__(
        self,
        app,
        store,
        *,
        poll_seconds: float = 1.0,
        concurrency: int = 2,
        stale_after_seconds: int = 1200,
    ) -> None:
        self._app = app
        self._store = store
        self._poll_seconds = poll_seconds
        self._stale_after_seconds = max(0, int(stale_after_seconds))
        self._condition = Condition()
        self._stop = Event()
        self._threads = [
            Thread(
                target=self._run,
                name=f"cpf-fcv-review-worker-{index + 1}",
                daemon=True,
            )
            for index in range(max(1, concurrency))
        ]

    def start(self) -> None:
        self._store.requeue_stale(self._stale_after_seconds)
        for thread in self._threads:
            thread.start()

    def enqueue(self, assessment_id: str) -> None:
        self._store.update(assessment_id, status="queued")
        with self._condition:
            self._condition.notify_all()

    @property
    def worker_state(self) -> str:
        return "alive" if any(t.is_alive() for t in self._threads) else "stopped"

    def stop(self) -> None:
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        for thread in self._threads:
            if thread.is_alive():
                thread.join(timeout=max(1.0, self._poll_seconds * 2))

    def _log_failure(self, event: str, assessment_id: str, error: Exception) -> None:
        """Record the shape of a failure only.

        Exception text can quote an uploaded document or model output, which this
        project does not log, so this mirrors the sanitized reporting in
        routes.run_assessment rather than using logger.exception.
        """
        causes = []
        cause = error.__cause__
        while cause is not None and len(causes) < 3:
            causes.append(type(cause).__name__)
            cause = cause.__cause__
        logger.error(
            "%s assessment_id=%s error_type=%s cause_chain=%s",
            event,
            assessment_id,
            type(error).__name__,
            ">".join(causes) or "none",
        )

    def _fail_closed(self, assessment_id: str) -> None:
        """Last-resort terminal state when run_assessment could not record its own.

        Without this the review stays `running` with no terminal event and the
        browser waits on a stream that never resolves.
        """
        from .routes import _partial_research_keys

        try:
            # A late completion/emit failure can leave a saved result behind.
            # Clear it before publishing the terminal failure, as run_assessment does.
            state = self._store.get(assessment_id)
            self._store.remove_keys(
                assessment_id,
                "result",
                "evidence_by_id",
                "validation_issues",
                *_partial_research_keys(state.payload),
            )
            self._store.update(
                assessment_id, status="failed", failure_code="review_failed"
            )
            self._store.emit(assessment_id, "run_failed", {"error": "review_failed"})
        except Exception as error:
            self._log_failure("assessment_worker_fail_closed_failed", assessment_id, error)

    def _run(self) -> None:
        from .routes import run_assessment

        while not self._stop.is_set():
            # Nothing else in the process runs reviews, so no failure here may be
            # allowed to end this loop: losing it strands every later review.
            try:
                assessment_id = self._store.claim_next()
            except Exception as error:
                self._log_failure("assessment_worker_claim_failed", "none", error)
                with self._condition:
                    self._condition.wait(timeout=self._poll_seconds)
                continue
            if assessment_id is None:
                with self._condition:
                    self._condition.wait(timeout=self._poll_seconds)
                continue
            try:
                run_assessment(self._app, assessment_id)
            except Exception as error:
                self._log_failure("assessment_worker_run_failed", assessment_id, error)
                self._fail_closed(assessment_id)
