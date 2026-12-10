"""BullMQ consumer entrypoint.

Hosts four consumers:
- process-document (produced by apps/api): page-streaming pipeline. On
  completion it enqueues a scrape-region job for the new document when the
  project has a title-block region — and NOTHING else. Summaries are never
  generated automatically; see docs/region-based-classification.md.
- scrape-region: apply the project's region box to its pages, read the sheet
  numbers, rebuild the portions.
- summarize-portion: FR-10/12 for ONE discipline, because a user pressed its
  button.
- summarize-project: the project rollup, also user-triggered.

Retry policy for process-document is set by the producer
(apps/api/src/queues.ts); raising here triggers the retry. FR-9 status flow:
'processing' on start, 'completed' on success, 'failed' on failure.
"""

import asyncio
import signal
from datetime import datetime, timezone

from bullmq import Queue, Worker

import config
import pdftext
import db
import doc_errors
import logutil
import processing
import rfi_package
import rfi_review
import rfi_scan
import scrape
import summarize
import telemetry
import sys
from contracts import (
    PROCESS_DOCUMENT_QUEUE,
    RFI_PACKAGE_QUEUE,
    RFI_FULL_SCAN_QUEUE,
    RFI_REVIEW_QUEUE,
    RFI_SCAN_QUEUE,
    SCRAPE_REGION_QUEUE,
    SUMMARIZE_PORTION_QUEUE,
    SUMMARIZE_PROJECT_QUEUE,
    ProcessDocumentJob,
    RfiPackageJob,
    RfiFullScanJob,
    RfiReviewJob,
    RfiScanJob,
    ScrapeRegionJob,
    SummarizePortionJob,
    SummarizeProjectJob,
)

log = logutil.get("worker")

scrape_queue: Queue | None = None


async def process_document(job, job_token: str):
    payload = ProcessDocumentJob.from_payload(job.data)
    log.info(
        "process-document job %s attempt %d: project=%s document=%s",
        job.id,
        job.attemptsMade + 1,
        payload.project_id,
        payload.document_id,
    )
    try:
        # The pipeline is synchronous (CPU/IO via PyMuPDF, boto3, psycopg);
        # run it off the event loop so the queue connection stays alive.
        with telemetry.observe_job(PROCESS_DOCUMENT_QUEUE):
            result = await asyncio.to_thread(
                processing.process_document,
                payload.project_id,
                payload.document_id,
                payload.spaces_key,
            )
        log.info("process-document job %s done: %s", job.id, result)

        # Categorize the new document's pages with the project's existing box.
        # No summary job is queued here — summaries are user-approved.
        region = await asyncio.to_thread(db.get_sheet_region, payload.project_id)
        if region is None:
            log.info(
                "project %s has no title-block region — pages left unclassified until "
                "one is defined",
                payload.project_id[:8],
            )
        elif scrape_queue is not None:
            await scrape_queue.add(
                "scrape",
                {
                    "projectId": payload.project_id,
                    "regionVersion": region["version"],
                    "documentId": payload.document_id,
                },
            )
            log.info(
                "queued scrape-region for document %s (region v%d)",
                payload.document_id[:8],
                region["version"],
            )
        return result
    except Exception as exc:
        kind, detail = doc_errors.classify(exc)
        attempt = job.attemptsMade + 1
        attempts = int((job.opts or {}).get("attempts") or 1)
        if kind in doc_errors.PERMANENT:
            job.discarded = True  # BullMQ: fail now, no further attempts
        retrying = attempt < attempts and not job.discarded
        log.exception(
            "process-document job %s FAILED (attempt %d/%d) for document %s%s",
            job.id,
            attempt,
            attempts,
            payload.document_id,
            " — BullMQ will retry with backoff" if retrying else "",
        )
        problem = {
            "kind": kind,
            "detail": detail,
            "attempt": attempt,
            "attempts": attempts,
            "retrying": retrying,
            "at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            # Skip if the document was deleted — status writes would fail too.
            # While a retry is coming the document is still in progress, so it
            # stays "processing" and the UI says it will try again by itself.
            if db.document_exists(payload.document_id):
                db.set_document_problem(
                    payload.document_id, problem, "processing" if retrying else "failed"
                )
        except Exception:
            log.exception("could not mark document %s as failed", payload.document_id)
        raise


async def scrape_region(job, job_token: str):
    # The same queue carries the "preview" dry run: scrape a candidate box on a
    # few sample pages so the user can check it before paying for a full run.
    if job.name == "preview":
        log.info("region preview job %s: project=%s", job.id, job.data.get("projectId"))
        with telemetry.observe_job(SCRAPE_REGION_QUEUE):
            return await asyncio.to_thread(
                scrape.preview,
                job.data["projectId"],
                job.data["box"],
                int(job.data.get("sampleSize") or 5),
            )

    payload = ScrapeRegionJob.from_payload(job.data)
    log.info(
        "scrape-region job %s: project=%s region=v%d document=%s",
        job.id,
        payload.project_id,
        payload.region_version,
        payload.document_id or "(all)",
    )
    try:
        with telemetry.observe_job(SCRAPE_REGION_QUEUE):
            result = await asyncio.to_thread(
                scrape.run,
                payload.project_id,
                payload.region_version,
                payload.document_id,
            )
        log.info("scrape-region job %s done: %s", job.id, result)
        return result
    except Exception:
        log.exception("scrape-region job %s FAILED for project %s", job.id, payload.project_id)
        raise


async def summarize_portion(job, job_token: str):
    payload = SummarizePortionJob.from_payload(job.data)
    log.info(
        "summarize-portion job %s: project=%s portion=%s",
        job.id,
        payload.project_id,
        payload.portion_id,
    )
    try:
        with telemetry.observe_job(SUMMARIZE_PORTION_QUEUE):
            result = await asyncio.to_thread(
                summarize.run_portion,
                payload.project_id,
                payload.portion_id,
                detail=payload.detail,
            )
        log.info("summarize-portion job %s done: %s", job.id, result)
        return result
    except Exception:
        log.exception(
            "summarize-portion job %s FAILED for portion %s", job.id, payload.portion_id
        )
        raise


async def summarize_project(job, job_token: str):
    payload = SummarizeProjectJob.from_payload(job.data)
    # Job name picks the path: "rebuild" is the admin full re-run (every
    # discipline plus the rollup); the default only rolls up the portion
    # summaries a user already asked for.
    full_rebuild = job.name == "rebuild"
    log.info(
        "summarize-project job %s (%s): project=%s",
        job.id,
        "full rebuild" if full_rebuild else "rollup",
        payload.project_id,
    )
    try:
        with telemetry.observe_job(SUMMARIZE_PROJECT_QUEUE):
            result = await asyncio.to_thread(
                summarize.run if full_rebuild else summarize.run_project,
                payload.project_id,
                detail=payload.detail,
            )
        log.info("summarize-project job %s done: %s", job.id, result)
        return result
    except Exception:
        log.exception("summarize-project job %s FAILED for project %s", job.id, payload.project_id)
        raise


async def rfi_scan_job(job, job_token: str):
    payload = RfiScanJob.from_payload(job.data)
    log.info("rfi-scan job %s: project=%s scan=%s", job.id, payload.project_id, payload.scan_id)
    try:
        with telemetry.observe_job(RFI_SCAN_QUEUE):
            result = await asyncio.to_thread(rfi_scan.run, payload.project_id, payload.scan_id)
        log.info("rfi-scan job %s done: %s", job.id, result)
        return result
    except Exception:
        log.exception("rfi-scan job %s FAILED for project %s", job.id, payload.project_id)
        raise


async def rfi_review_job(job, job_token: str):
    payload = RfiReviewJob.from_payload(job.data)
    log.info("rfi-review job %s: run=%s", job.id, payload.run_id)
    try:
        with telemetry.observe_job(RFI_REVIEW_QUEUE):
            result = await asyncio.to_thread(rfi_review.run, payload.run_id)
        log.info("rfi-review job %s done: %s", job.id, {k: v for k, v in result.items() if k != "usage"})
        return result
    except Exception:
        log.exception("rfi-review job %s FAILED for run %s", job.id, payload.run_id)
        raise


async def rfi_package_job(job, job_token: str):
    payload = RfiPackageJob.from_payload(job.data)
    log.info("rfi-package job %s: package=%s", job.id, payload.package_id)
    try:
        with telemetry.observe_job(RFI_PACKAGE_QUEUE):
            result = await asyncio.to_thread(rfi_package.run, payload.package_id)
        log.info("rfi-package job %s done: %s", job.id, result)
        return result
    except Exception:
        log.exception("rfi-package job %s FAILED for package %s", job.id, payload.package_id)
        raise


async def rfi_full_scan_job(job, job_token: str):
    import fullscan

    payload = RfiFullScanJob.from_payload(job.data)
    log.info("rfi-full-scan job %s: scan=%s mode=%s", job.id, payload.scan_id, payload.mode)
    try:
        with telemetry.observe_job(RFI_FULL_SCAN_QUEUE):
            result = await asyncio.to_thread(fullscan.handle, payload.scan_id, payload.mode)
        log.info("rfi-full-scan job %s done: %s", job.id, {k: v for k, v in result.items() if k != "usage"})
        return result
    except Exception:
        log.exception("rfi-full-scan job %s FAILED for scan %s", job.id, payload.scan_id)
        raise


async def main() -> None:
    global scrape_queue
    logutil.setup()
    telemetry.start()
    scrape_queue = Queue(SCRAPE_REGION_QUEUE, {"connection": config.REDIS_URL})

    # Per-queue concurrency: ten people uploading at once should not queue
    # behind each other. The handlers hand their synchronous body to
    # asyncio.to_thread, so these really do run in parallel — PyMuPDF releases
    # the GIL while rendering and everything else is network I/O. See
    # config.py for what caps each number.
    queues = {
        PROCESS_DOCUMENT_QUEUE: (process_document, config.PROCESS_CONCURRENCY),
        SCRAPE_REGION_QUEUE: (scrape_region, config.SCRAPE_CONCURRENCY),
        SUMMARIZE_PORTION_QUEUE: (summarize_portion, config.SUMMARIZE_PORTION_CONCURRENCY),
        SUMMARIZE_PROJECT_QUEUE: (summarize_project, config.SUMMARIZE_PROJECT_CONCURRENCY),
        RFI_SCAN_QUEUE: (rfi_scan_job, config.RFI_SCAN_CONCURRENCY),
        RFI_REVIEW_QUEUE: (rfi_review_job, config.RFI_REVIEW_CONCURRENCY),
        RFI_PACKAGE_QUEUE: (rfi_package_job, config.RFI_PACKAGE_CONCURRENCY),
        RFI_FULL_SCAN_QUEUE: (rfi_full_scan_job, config.RFI_FULL_SCAN_CONCURRENCY),
    }
    workers = [
        Worker(
            name,
            handler,
            {
                "connection": config.REDIS_URL,
                "concurrency": concurrency,
                # Without this the library's 30s default expires mid-document
                # and BullMQ re-delivers the job as stalled while it is still
                # running. See config.WORKER_LOCK_DURATION_MS.
                "lockDuration": config.WORKER_LOCK_DURATION_MS,
            },
        )
        for name, (handler, concurrency) in queues.items()
    ]
    log.info(
        "consuming %s via %s",
        ", ".join(f"{name} (x{concurrency})" for name, (_, concurrency) in queues.items()),
        config.REDIS_URL,
    )

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    # for sig in (signal.SIGINT, signal.SIGTERM):
    #     loop.add_signal_handler(sig, stop.set)

    # await stop.wait()

    if sys.platform == "win32":
        signal.signal(signal.SIGINT, lambda s, f: stop.set())
        # SIGTERM isn't generally supported on Windows consoles
    else:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)

    await stop.wait()
    log.info("shutting down…")
    for worker in workers:
        await worker.close()
    await scrape_queue.close()


if __name__ == "__main__":
    pdftext.install()  # symbol-font text read as letters (page processes install it too)
    asyncio.run(main())
