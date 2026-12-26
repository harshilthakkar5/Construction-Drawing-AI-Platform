"""Per-document processing pipeline (FR-6..FR-9).

Streams one page at a time with PyMuPDF — memory stays flat regardless of
PDF size. Each page is uploaded and committed individually, so a failure at
page N preserves pages 1..N-1 and a retried job resumes where it left off.

Stages (each logged, errors logged with the failing stage/page):
  1/6 download   — fetch the original PDF from object storage
  2/6 extract    — per-page text/PNG/thumb (+ OCR fallback) + table
                   detection + chunking
  3/6 revisions  — supersede the replaced document (FR-4), if any
  4/6 numbering  — recompute combined page numbers (discipline detection
                   moved to the scrape-region job)
  5/6 embed      — embeddings into Qdrant (EMBEDDING_PROVIDER; reuse across revisions)
  6/6 finalize   — mark completed, invalidate caches
"""

import contextlib
import ctypes
import io
import logging
import math
import multiprocessing
import os
import pickle
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import fitz  # PyMuPDF
from PIL import Image

import cache
import chunker
import config
import db
import embeddings
import grid
import gridmarks
import logutil
import ocr
import page_ocr
import storage
import tables
import usage
import vlm

log = logutil.get("pipeline")

# Progress heartbeat for very large PDFs: log every N pages.
PROGRESS_EVERY = 25


class Progress:
    """What the Documents list shows while this document runs: the stage, and
    pages read so far. Stage changes are always written; page counts at most
    every PROGRESS_WRITE_SECONDS, since many threads report at once."""

    PROGRESS_WRITE_SECONDS = 2.0

    def __init__(self, document_id: str):
        self.document_id = document_id
        self._last = 0.0
        self._lock = threading.Lock()
        self.stage_name: str | None = None

    def stage(self, stage: str, done: int | None = None, total: int | None = None,
              ocr: int | None = None, throttle: bool = False) -> None:
        now = time.monotonic()
        with self._lock:
            if throttle and now - self._last < self.PROGRESS_WRITE_SECONDS:
                return
            self._last = now
            self.stage_name = stage
        data = {"stage": stage, "at": datetime.now(timezone.utc).isoformat()}
        for key, value in (("done", done), ("total", total), ("ocr", ocr)):
            if value is not None:
                data[key] = value
        db.set_document_progress(self.document_id, data)


def _page_png(page) -> bytes:
    """The viewer's page picture as a 256-colour PNG: a third the bytes of a
    full-colour one (1.39 → 0.45 MB a sheet on UT Law S) and a third the encode
    time, with the lines and text unchanged to the eye. Every byte crosses the
    worker's uplink when storage is in the cloud, and that upload set the pace
    of the whole quick pass."""
    zoom = fitz.Matrix(config.PAGE_RENDER_ZOOM, config.PAGE_RENDER_ZOOM)
    pix = page.get_pixmap(matrix=zoom, alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    out = io.BytesIO()
    img.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(out, "PNG")
    return out.getvalue()


def _thumbnail_jpg(page) -> bytes:
    """Render the thumbnail straight from the page at thumbnail scale.

    It used to be produced by decoding the full-resolution page PNG and
    resizing it — ~18 megapixels of zlib decompression and a LANCZOS resize per
    page, to end up with a 200px image. Rendering the small one directly is a
    fraction of that: MuPDF rasterizes at the requested scale rather than
    downsampling from a big bitmap.
    """
    scale = config.THUMB_WIDTH / page.rect.width
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
    with Image.open(io.BytesIO(pix.tobytes("png"))) as img:
        out = io.BytesIO()
        img.convert("RGB").save(out, format="JPEG", quality=70)
        return out.getvalue()


def _process_page(
    project_id: str,
    document_id: str,
    pdf,
    index: int,
    offset: int,
    spend: "DocumentSpend | None" = None,
    quick: bool = True,
    full: bool = True,
    ocr_failed: list | None = None,
    times: "StepTimes | None" = None,
) -> bool:
    """One page. The QUICK pass (picture, thumbnail, text layer) makes it
    viewable and lets the title block be read; the FULL pass (OCR, chunks, grid
    marks, vision) makes it searchable, and runs only for a discipline someone
    chose to process. Returns True when the page needed OCR; a page whose OCR
    failed is appended to `ocr_failed`."""
    page_number = index + 1
    times = times or StepTimes()
    with times.step("open page"):
        page = pdf.load_page(index)
        # A reviewer's markup is not the drawing: a stamp's words come back from
        # get_text, and every note and cloud is drawn into the page render that OCR,
        # the vision pass and the grid reader see. Removed on this in-memory copy
        # only; the stored original keeps them.
        grid.without_markup(page)
        # strip_nul: PostgreSQL rejects NUL (0x00) bytes, which PDF extraction
        # can produce with unusual font encodings.
        text = chunker.strip_nul(page.get_text("text")).strip()
    if quick:
        _quick_page(project_id, document_id, page, page_number, offset, text, times)
    if not full:
        return False

    # FR-7, widened: a page with no text layer, words drawn as shapes, or a
    # pasted schedule picture is read in tiles (page_ocr.py). The old path
    # sent the whole sheet as one image, which the detector shrinks to 960px.
    try:
        # Planned even with OCR off: a page that NEEDS OCR then comes back
        # unread (ran=False) and stays unmarked, so a later scan on a worker
        # with OCR on reads it. Skipping the plan marked it "nothing to read".
        ocr.take_google_wait()
        with times.step("OCR (our side)"):
            reading = page_ocr.read_page(page, "upload")
    except ocr.OcrError as exc:
        # A broken OCR engine must not fail the page. Not marked examined
        # (ran=False), so the next RFI scan reads it on a working engine.
        log.warning("page %d: OCR failed (%s); page kept without OCR text", page_number, exc)
        reading = page_ocr.PageOcr(reason="ocr failed")
        if ocr_failed is not None:
            ocr_failed.append(index)
    finally:
        waited = ocr.take_google_wait()
        times.add("Google Vision wait", waited)
        times.add("OCR (our side)", -waited)
    used_ocr = bool(reading.reason) and reading.ran
    if not text and reading.lines:
        # A page with no text layer: what OCR read becomes its text.
        text = chunker.strip_nul("\n".join(line.text for line in reading.lines))
        storage.put_bytes(
            storage.page_text_key(project_id, document_id, page_number),
            text.encode("utf-8"),
            "text/plain; charset=utf-8",
        )
        db.set_page_text(document_id, page_number, text)

    # Hybrid chunking: schedules lifted out whole, then the remaining blocks
    # grouped spatially and packed into token windows — each with its own bbox.
    # The page size drives both the clustering threshold and the bbox area cap,
    # so a D-size sheet and a letter-size page are treated proportionally.
    with times.step("tables"):
        found_tables = tables.find_page_tables(page, document_id)
    with times.step("chunking"):
        page_chunks = chunker.chunk_page(
            page.get_text("blocks"),
            page_width=page.rect.width,
            page_height=page.rect.height,
            tables=found_tables,
        )
    # OCR lines carry their own boxes, so they chunk like the text layer;
    # marked with their source so a finding resting on one can say so.
    page_chunks = page_chunks + page_ocr.to_chunks(reading, page)
    with times.step("grid marks"):
        page_chunks = page_chunks + _grid_marks(page, page_number)
    with times.step("vision pass"):
        description = _describe_page(page, project_id, page_number, spend)
    if description:
        # Whole-page bbox: the description is about the whole sheet, so
        # clicking its citation should land on the sheet rather than on some
        # arbitrary rectangle the description never confined itself to. Every
        # piece keeps that same rectangle — splitting the prose does not give
        # any piece of it a narrower claim on the drawing.
        rect = page.rect
        page_chunks = page_chunks + chunker.split_description(
            description,
            {"x": 0, "y": 0, "width": rect.width, "height": rect.height},
            # Stamped on every piece, so the configuration that produced this
            # description travels WITH it. Until this existed the only record
            # was a --label typed by hand off a worker log, and a wrong label
            # manufactures a measurement rather than merely lacking one.
            source_model=vlm.source_model(),
            source_settings=vlm.settings_snapshot(),
        )

    with times.step("saving"):
        db.replace_page_chunks(document_id, page_number, page_chunks)
        if reading.ran or reading.reason is None:
            # Examined: the scan need not read this page again. A page that needed
            # OCR on a worker without an engine is left unmarked for one that has it.
            db.set_page_ocr(document_id, page_number, reading.as_json(), page_ocr.OCR_VERSION)
        db.set_page_fully_processed(document_id, page_number)
    log.debug("page %d done: %d chars, %d chunks", page_number, len(text), len(page_chunks))
    return used_ocr


def _quick_page(project_id: str, document_id: str, page, page_number: int, offset: int,
                text: str, times: "StepTimes | None" = None) -> None:
    """Picture, thumbnail and text layer: enough to view the page and read its
    title block. No OCR and nothing a search can find."""
    times = times or StepTimes()
    with times.step("page picture"):
        png = _page_png(page)
        thumb = _thumbnail_jpg(page)
    with times.step("upload to storage"):
        storage.put_bytes(
            storage.page_image_key(project_id, document_id, page_number), png, "image/png"
        )
        storage.put_bytes(
            storage.page_thumb_key(project_id, document_id, page_number), thumb, "image/jpeg"
        )
        storage.put_bytes(
            storage.page_text_key(project_id, document_id, page_number),
            text.encode("utf-8"),
            "text/plain; charset=utf-8",
        )
    with times.step("saving"):
        db.upsert_page(
            document_id,
            page_number,
            offset + page_number,
            storage.page_image_key(project_id, document_id, page_number),
            text,
            pdf_width=page.rect.width,
            pdf_height=page.rect.height,
            rotation=page.rotation,
        )


class StepTimes:
    """Seconds stage 2 spent in each step, summed over the page threads, so the
    log says where a document's time went: a 158-page full pass took 30 s a page
    with nothing to say whether that was Google, the table finder or the machine."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.seconds: dict[str, float] = {}

    @contextlib.contextmanager
    def step(self, name: str):
        started = time.monotonic()
        try:
            yield
        finally:
            self.add(name, time.monotonic() - started)

    def add(self, name: str, seconds: float) -> None:
        with self._lock:
            self.seconds[name] = self.seconds.get(name, 0.0) + seconds

    def report(self, doc_tag: str, pages: int, wall: float, threads: int, kind: str = "threads") -> None:
        if not pages:
            return
        parts = [f"{name} {s / pages:.1f}s" for name, s in
                 sorted(self.seconds.items(), key=lambda kv: -kv[1]) if s / pages >= 0.05]
        log.info("[doc %s] stage 2/6 time a page: %s (%.1fs a page in all, %d %s at once)",
                 doc_tag, ", ".join(parts) or "nothing measured", wall * threads / pages, threads, kind)


class DocumentSpend:
    """What the vision pass cost ONE document, counted where it is spent.

    The per-page log line has always named the trade — "27 images where the
    whole-sheet pass sends 1" — and that is the wrong unit for the decision
    anyone actually makes, which is whether to queue a 400-page set. Nobody
    reads four hundred info lines and adds them up. A measured page took 235
    seconds and 152 images; the document total is the number that says what
    that becomes, and it belongs beside the chunk and page counts the job
    already reports.

    Thread-safe because pages are extracted by a pool and each one records its
    own spend. Owned per document rather than per process: `PROCESS_CONCURRENCY`
    documents run at once, and a module-level counter would silently bill one
    document for another's pages.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.crop_pages = 0
        self.sheet_pages = 0
        self.images = 0
        self.calls = 0
        self.refusals: dict[str, int] = {}

    def cropped(self, intersections: int, batch: int) -> None:
        calls = max(1, math.ceil(intersections / max(1, batch)))
        with self._lock:
            self.crop_pages += 1
            self.images += intersections
            self.calls += calls

    def whole_sheet(self) -> None:
        with self._lock:
            self.sheet_pages += 1
            self.images += 1
            self.calls += 1

    def refused_crops(self, reason: str) -> None:
        with self._lock:
            self.refusals[reason] = self.refusals.get(reason, 0) + 1

    def merge(self, counts: dict) -> None:
        """Add what a page process counted (`vars` of its own tally, minus the lock)."""
        with self._lock:
            for key in ("crop_pages", "sheet_pages", "images", "calls"):
                setattr(self, key, getattr(self, key) + counts[key])
            for reason, pages in counts["refusals"].items():
                self.refusals[reason] = self.refusals.get(reason, 0) + pages

    def described_pages(self) -> int:
        return self.crop_pages + self.sheet_pages

    def summary(self) -> dict:
        """The numbers the job result carries, or {} when nothing was described.

        Empty rather than zeros: a document with the vision pass OFF did not
        spend nothing on it, it did not run it, and a row of zeros in the job
        result reads like the former.
        """
        if not self.described_pages():
            return {}
        return {
            "vlmPages": self.described_pages(),
            "vlmCropPages": self.crop_pages,
            "vlmSheetPages": self.sheet_pages,
            "vlmImages": self.images,
            "vlmCalls": self.calls,
        }

    def report(self, doc_tag: str) -> None:
        if not self.described_pages():
            return
        per_page = self.images / self.described_pages()
        log.info(
            "%s vision pass cost: %d images in %d call(s) over %d page(s) — %.1f images per "
            "page (%d cropped, %d whole-sheet). The whole-sheet pass alone would have sent %d.",
            doc_tag,
            self.images,
            self.calls,
            self.described_pages(),
            per_page,
            self.crop_pages,
            self.sheet_pages,
            self.described_pages(),
        )
        for reason, pages in sorted(self.refusals.items(), key=lambda kv: -kv[1]):
            log.info("%s   %d page(s) got no crops — %s", doc_tag, pages, reason)


def _grid_marks(page, page_number: int) -> list:
    """Which mark is printed at which grid crossing, or nothing.

    Never fails a page: this is an ADDITION to what a page already stores, and
    a sheet whose grid or text confuses the reader is a sheet exactly as good
    as it was before the reader existed.
    """
    if not config.GRID_MARKS_ENABLED:
        return []
    try:
        return gridmarks.chunks_for(page)
    except Exception as exc:  # noqa: BLE001 — see docstring
        log.warning("page %d: grid marks skipped: %s", page_number, exc)
        return []


def _describe_page(
    page, project_id: str, page_number: int, spend: DocumentSpend | None = None
) -> str | None:
    """The vision pass, or None when it is off, unconfigured, or failed.

    Off by default. It costs one model call per page whether or not anyone
    asks a geometry question, so it is opt-in and its worth is measured
    (benchmarks/drawing_eval.mjs) rather than assumed.

    A failure here is never a failed page. The description is an ADDITION to
    what this pipeline already produced; losing it leaves the page exactly as
    good as it was before this existed, and a raise would throw away the text,
    the chunks and the images that did succeed.

    The sheet number is not passed: `pages.sheetNumber` is written by the
    separate scrape-region job, which has not run when this does. The prompt
    reads slightly better with it, and nothing depends on it — moving this to
    its own job after the scrape is a Phase 2 question, not a correctness one.
    """
    if not config.VLM_ENABLED:
        return None
    try:
        if not vlm.available():
            log.warning("VLM_ENABLED but %s has no key — skipping", vlm.provider())
            return None
        spend = spend or DocumentSpend()
        if vlm.CROP_MODE == "intersections":
            # Phase C REPLACES the sheet pass rather than joining it: two
            # accounts of the same intersection in one corpus have nothing to
            # say which retrieval should surface. Every way the crop pass
            # declines — no grid, too many intersections, nothing readable —
            # returns None and lands here, because the answer to all of them is
            # the pass this was meant to improve on.
            # The gating rule is asked HERE rather than only inside the crop
            # pass, so the caller knows what was decided and can count it. A
            # rule nobody can count is a rule nobody can check: "how many pages
            # of this set were cropped?" had no answer short of grepping a log.
            decision = vlm.crop_decision(page)
            if decision.crop:
                described = vlm.describe_crops(page, project_id=project_id, decision=decision)
                if described:
                    spend.cropped(decision.intersections, vlm.CROP_BATCH)
                    return described
                spend.refused_crops("the crop reply carried nothing usable")
            else:
                spend.refused_crops(decision.reason)
        described = vlm.describe_page(vlm.render(page), project_id=project_id)
        if described:
            spend.whole_sheet()
        return described
    except Exception as exc:
        log.warning("page %d: vision pass failed: %s", page_number, exc)
        return None


def _extract_pages(
    project_id: str,
    document_id: str,
    pdf_path: str,
    indices: list[int],
    offset: int,
    page_count: int,
    doc_tag: str,
    spend: "DocumentSpend",
    progress: "Progress | None" = None,
    modes: "dict[int, tuple[bool, bool, str | None]] | None" = None,
) -> tuple[int, int]:
    """Stage 2 across several pages at once. Returns (processed, ocr_count).

    `spend` is this DOCUMENT's vision tally, filled from the pool threads and
    read once at finalize. It is a parameter rather than a module global
    because PROCESS_CONCURRENCY documents run at once and a shared counter
    would bill one document for another's pages.

    A page is independent work — render, encode, upload, write its own rows —
    so the only reason it was serial is that the loop was. On a 400-page set
    that left the CPU idle during every upload and the network idle during
    every render.

    Each thread opens its OWN fitz.Document on the already-downloaded file:
    PyMuPDF is not thread-safe across a shared Document, and a lock around
    page loads would serialize the expensive part again. Opening is cheap
    (MuPDF parses lazily) and the file is local by this point.

    Failure semantics are unchanged: pages commit individually, so a crash
    still leaves earlier pages saved and a retry resumes. The first exception
    is re-raised after the pool drains, rather than being swallowed.
    """
    if not indices:
        return 0, 0

    workers = max(1, min(config.PAGE_CONCURRENCY, len(indices)))
    local = threading.local()
    counters = {"processed": 0, "ocr": 0}
    lock = threading.Lock()
    # Every Document a pool thread opens, so they can all be closed at the end.
    # Windows will not delete a file that is still open, so leaking these made
    # TemporaryDirectory cleanup raise WinError 32 — which then REPLACED
    # whatever the real outcome was, failing jobs whose pages had all been
    # extracted and committed. On Linux the same leak is silent, which is why
    # it survived: an unlinked open file is legal there.
    opened: list = []
    failed: list[int] = []  # pages whose OCR failed (list.append is thread-safe)
    times = StepTimes()
    started = time.monotonic()

    def handle(index: int) -> tuple[bool, bool]:
        pdf = getattr(local, "pdf", None)
        if pdf is None:
            pdf = local.pdf = fitz.open(pdf_path)
            with lock:
                opened.append(pdf)
        return _page_task(project_id, document_id, pdf, index, offset, mode_of(index), spend, times)

    def mode_of(index: int) -> tuple[bool, bool, str | None]:
        return (modes or {}).get(index, (True, True, None))

    def finished(index: int, used_ocr: bool, ocr_failed: bool) -> None:
        if ocr_failed:
            failed.append(index)
        with lock:
            counters["processed"] += 1
            if used_ocr:
                counters["ocr"] += 1
            done = counters["processed"]
            ocr_done = counters["ocr"]
        if progress is not None:
            # This run's pages: a full pass of 13 Fire Protection sheets reads "1 of 13",
            # not "102 of 114" with the pages that needed nothing counted as done.
            progress.stage("extract", done, len(indices), ocr_done, throttle=True)
        if done % PROGRESS_EVERY == 0:
            log.info(
                "[doc %s] stage 2/6 extract: %d/%d pages (%d OCR, x%d)",
                doc_tag,
                done,
                len(indices),  # this run's pages, not the document's: a full pass may do 45 of 114
                counters["ocr"],
                workers,
            )

    processes = workers > 1 and _page_processes(modes, indices)
    log.info("[doc %s] stage 2/6 extract: %d %s", doc_tag, workers, "processes" if processes else "threads")
    if processes:
        pool = ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context(_POOL_CONTEXT),
                                   initializer=_page_process_start, initargs=(pdf_path,))
    else:
        pool = ThreadPoolExecutor(max_workers=workers)
    try:
        with pool:
            if processes:
                futures = {pool.submit(_page_in_process, project_id, document_id, i, offset, mode_of(i)): i
                           for i in indices}
            else:
                futures = {pool.submit(handle, i): i for i in indices}
            try:
                for future in as_completed(futures):
                    result = future.result()  # re-raises the page's own error
                    if processes:
                        used_ocr, ocr_failed, seconds, counts = result
                        for name, s in seconds.items():
                            times.add(name, s)
                        spend.merge(counts)
                    else:
                        used_ocr, ocr_failed = result
                    finished(futures[future], used_ocr, ocr_failed)
            except Exception:
                # Stop handing out new pages; those already running finish and
                # commit, so nothing half-written is left behind.
                for pending in futures:
                    pending.cancel()
                log.exception(
                    "[doc %s] stage 2/6 extract FAILED (%d/%d pages saved; a retry resumes)",
                    doc_tag,
                    counters["processed"],
                    page_count,
                )
                raise
        times.report(doc_tag, counters["processed"], time.monotonic() - started, workers,
                     "processes" if processes else "threads")
        if failed:
            _retry_failed_ocr(project_id, document_id, pdf_path, sorted(failed), offset, spend, modes,
                              counters, opened, doc_tag)
    finally:
        # After the pool has drained, so no thread is mid-page. On the failure
        # path too: the caller is about to remove the temp directory either way,
        # and a leaked handle there turns a real error into a confusing
        # PermissionError about a temp file.
        for pdf in opened:
            try:
                pdf.close()
            except Exception:  # noqa: BLE001 - closing must never mask the real error
                pass
    return counters["processed"], counters["ocr"]


def _page_task(project_id, document_id, pdf, index, offset, mode, spend, times) -> tuple[bool, bool]:
    """One page of stage 2: (needed OCR, OCR failed)."""
    quick, full, discipline = mode
    failed: list[int] = []
    # The vision pass is billed to the discipline it was run for.
    with usage.tagged(None, process_stage(discipline)):
        used_ocr = _process_page(project_id, document_id, pdf, index, offset, spend, quick, full, failed, times)
    return used_ocr, bool(failed)


# "spawn": a forked copy of a worker would inherit its threads' held locks (logging, the
# database pool) and its event loop. Tests set "fork" so their stubs reach the children.
_POOL_CONTEXT = "spawn"
_child_pdf = None


def _page_processes(modes, indices) -> bool:
    """Whether pages may run in separate processes: not when a full pass reads pages
    with a local OCR engine, which every process would load again (models, memory)."""
    if not config.PAGE_PROCESSES:
        return False
    full = any((modes or {}).get(i, (True, True, None))[1] for i in indices)
    local_ocr = config.OCR_ENABLED and not ocr.google_ready("upload") and ocr._local("upload") != "off"
    return not (full and local_ocr)


def _page_process_start(pdf_path: str) -> None:
    global _child_pdf
    import pdftext

    pdftext.install()  # a spawned process does not run worker.py
    _child_pdf = fitz.open(pdf_path)  # closed when the process ends with the pool
    # The parent already said these once; six processes said each again, plus a line per Google call.
    ocr._google_noted.update({("upload", "ready"), ("upload", "missing")})
    logging.getLogger("db").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _page_in_process(project_id, document_id, index, offset, mode) -> tuple:
    """`_page_task` in a page process; its timings and vision tally go back to the parent."""
    spend, times = DocumentSpend(), StepTimes()
    try:
        used_ocr, ocr_failed = _page_task(project_id, document_id, _child_pdf, index, offset, mode, spend, times)
    except Exception as exc:
        try:
            pickle.dumps(exc)
        except Exception:  # a MuPDF error cannot leave the process; the parent would see only "cannot pickle"
            raise RuntimeError(f"{type(exc).__name__}: {exc}") from None
        raise
    finally:
        # A page leaves MuPDF's cache and freed-but-kept memory behind: a page process
        # grew to ~400 MB over six sheets, and stays at ~120 MB with both handed back.
        fitz.TOOLS.store_shrink(100)
        with contextlib.suppress(Exception):  # glibc only; elsewhere the memory just stays
            ctypes.CDLL(None).malloc_trim(0)
    return used_ocr, ocr_failed, times.seconds, {k: v for k, v in vars(spend).items() if k != "_lock"}


def _retry_failed_ocr(project_id, document_id, pdf_path, indices, offset, spend, modes,
                      counters, opened, doc_tag) -> None:
    """One more try for each page whose OCR failed, once the rest of the
    document is done: an outage longer than Google's own retries otherwise left
    the page without OCR text for good, since nothing reads it again. A page
    that fails again means the outage is still on, so the rest are not tried."""
    log.info("[doc %s] stage 2/6 extract: trying OCR again on %d page(s): %s", doc_tag, len(indices),
             ", ".join(str(i + 1) for i in indices))
    pdf = fitz.open(pdf_path)
    opened.append(pdf)
    for n, index in enumerate(indices):
        again: list[int] = []
        discipline = (modes or {}).get(index, (True, True, None))[2]
        # shortcut: redoes the whole full pass, so a page with VLM_ENABLED is described
        # (and billed) twice; split OCR out of _process_page if that ever matters.
        with usage.tagged(None, process_stage(discipline)):
            used_ocr = _process_page(project_id, document_id, pdf, index, offset, spend, False, True, again)
        if again:
            left = indices[n:]
            log.warning("[doc %s] stage 2/6 extract: OCR failed again; %d page(s) kept without OCR text: %s",
                        doc_tag, len(left), ", ".join(str(i + 1) for i in left))
            return
        counters["ocr"] += used_ocr
        log.info("[doc %s] page %d: OCR read on the second try", doc_tag, index + 1)


def process_document(project_id: str, document_id: str, spaces_key: str) -> dict:
    """Entry point. Refuses to run if this document is already being processed.

    BullMQ hands a job to another slot when its lock lapses, and these jobs run
    for minutes — long enough that it happened in practice. The second delivery
    would otherwise re-download the PDF and re-upload every page alongside the
    first, on the link that is already the bottleneck.
    """
    with db.document_lock(document_id) as acquired:
        if not acquired:
            log.warning(
                "[doc %s] already being processed by another job — discarding this "
                "delivery rather than duplicating the work",
                document_id[:8],
            )
            return {"skipped": "already processing"}
        return _process_document(project_id, document_id, spaces_key)


def process_stage(discipline: str | None) -> str:
    """The usage-ledger stage of a processing call: whose cost it is."""
    return f"process:{discipline or db.UNSORTED}"


def _page_modes(project_id: str, document_id: str, page_count: int) -> dict[int, tuple[bool, bool, str | None]]:
    """page index -> (quick, full, discipline) for every page that still needs work.

    Quick: the page has no picture yet. Full: its discipline was chosen for
    processing (or the project processes everything) and it has not had it.
    A page seen for the first time has no discipline yet — the title block is
    read after this job — so it gets the full pass only when the project
    processes everything or "unsorted" pages were chosen.
    """
    states = db.page_states(document_id)
    choice = db.processing_choice(project_id)
    modes = {}
    for index in range(page_count):
        state = states.get(index + 1)
        discipline, fully = state or (None, False)
        quick, full = state is None, db.is_due(discipline, fully, choice)
        if quick or full:
            modes[index] = (quick, full, discipline)
    return modes


def _process_document(project_id: str, document_id: str, spaces_key: str) -> dict:
    started = time.monotonic()
    doc_tag = document_id[:8]
    # This document's vision tally, filled from the page pool and read at
    # finalize. Per document rather than per process: several documents run at
    # once and a shared counter would bill one for another's pages.
    spend = DocumentSpend()
    log.info("[doc %s] processing started (project %s)", doc_tag, project_id[:8])

    # The document (or its whole project) may have been deleted while this job
    # sat in the queue. There is nothing to process and never will be, so drop
    # the job instead of raising — raising would burn all 5 retries writing
    # foreign-key violations into the log.
    if not db.document_exists(document_id):
        log.warning(
            "[doc %s] document no longer exists (deleted while queued) — discarding job",
            doc_tag,
        )
        return {"skipped": "document deleted"}

    db.set_document_status(document_id, "processing")
    progress = Progress(document_id)
    progress.stage("download")
    # A retry re-reads the whole document, so it gets a fresh table-detection
    # budget rather than inheriting a give-up from the attempt that failed.
    tables.reset_budget(document_id)

    processed = ocr_count = 0
    page_count = db.document_page_count(document_id)
    if page_count and not _page_modes(project_id, document_id, page_count):
        # Every page is viewable and every chosen page is processed: nothing to
        # read, so do not download the PDF. Numbering and embedding still run
        # (a reindex queues this to fill in missing vectors).
        log.info("[doc %s] stage 1-2/6: no page needs work — skipping the download", doc_tag)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            log.info("[doc %s] stage 1/6 download: %s", doc_tag, spaces_key)
            try:
                pdf_path = storage.local_pdf(document_id, spaces_key)
            except Exception:
                log.exception("[doc %s] stage 1/6 download FAILED for %s", doc_tag, spaces_key)
                raise
            log.info(
                "[doc %s] stage 1/6 download done (%.1f MB)",
                doc_tag,
                os.path.getsize(pdf_path) / 1e6,
            )

            pdf = fitz.open(pdf_path)
            try:
                page_count = pdf.page_count
                db.set_document_pages(document_id, page_count)
            finally:
                pdf.close()
            offset = db.combined_offset(project_id, document_id)
            # A second round picks up a discipline someone chose while this ran.
            for _ in range(3):
                modes = _page_modes(project_id, document_id, page_count)
                if not modes:
                    break
                quick = sum(1 for q, _f, _d in modes.values() if q)
                full = sum(1 for _q, f, _d in modes.values() if f)
                log.info(
                    "[doc %s] stage 2/6 extract: %d pages — %d quick pass (view only), "
                    "%d full pass (OCR + search)",
                    doc_tag,
                    page_count,
                    quick,
                    full,
                )
                progress.stage("extract", 0, len(modes))
                done, ocr = _extract_pages(
                    project_id, document_id, pdf_path, sorted(modes), offset, page_count,
                    doc_tag, spend, progress, modes,
                )
                processed += done
                ocr_count += ocr
    skipped = (page_count or 0) - processed
    log.info(
        "[doc %s] stage 2/6 extract done: %d processed, %d resumed-skip, %d OCR",
        doc_tag,
        processed,
        skipped,
        ocr_count,
    )

    # FR-4 revision handling: every page of the new revision is committed, so
    # the old revision can be retired BEFORE numbering/portions are rebuilt —
    # it leaves the combined set, retrieval (Qdrant points deleted), and the
    # page-summary pool, while its rows stay for version history. Idempotent
    # for job retries.
    revision = db.document_revision_info(document_id)
    previous_id = revision["previous_version_id"]
    # Discipline-first: a quick-pass upload is not searchable yet. Retiring the old
    # revision now would empty chat and search for those sheets (and delete the
    # vectors reuse copies from) until the title-block read sorts the new pages.
    # The run queued after that read retires it (disciplineProcessing.queueDueProcessing).
    waiting = previous_id is not None and db.waiting_for_sort(project_id, document_id)
    if waiting:
        log.info(
            "[doc %s] stage 3/6 revisions: keeping previous revision %s live until this one's "
            "title blocks are read and its chosen disciplines processed",
            doc_tag,
            previous_id[:8],
        )
    retired = None if waiting else previous_id
    if retired is not None:
        progress.stage("revisions")
        log.info(
            "[doc %s] stage 3/6 revisions: superseding previous revision %s (rev %d → %d)",
            doc_tag,
            previous_id[:8],
            revision["revision"] - 1,
            revision["revision"],
        )
        db.supersede_document(previous_id)
        db.delete_document_page_summaries(project_id, previous_id)
        # NOTE: the old revision's Qdrant points are deleted AFTER embedding,
        # below — vector reuse copies from them first.
    elif previous_id is None:
        log.info("[doc %s] stage 3/6 revisions: first revision, nothing to supersede", doc_tag)

    # Numbering only. Discipline detection belongs to the scrape-region job,
    # which applies the project's title-block box (workers/src/scrape.py) —
    # the worker queues it for this document once processing finishes.
    #
    # This renumbers EVERY page in the project, so two documents of the same
    # project finishing together would interleave and corrupt the manifest.
    # Documents of different projects never contend for this lock.
    progress.stage("numbering")
    log.info("[doc %s] stage 4/6 numbering: recomputing combined page numbers", doc_tag)
    try:
        with db.project_lock(project_id):
            db.recompute_combined_numbering(project_id)
    except Exception:
        log.exception("[doc %s] stage 4/6 numbering FAILED", doc_tag)
        raise
    log.info("[doc %s] stage 4/6 numbering done", doc_tag)

    # Embed this document's new chunks (reusing the previous revision's
    # vectors for unchanged text), then refresh payloads for the rest of the
    # project (portion/discipline/combined page may have shifted).
    # Embedding is the step that costs money. A document (or its project)
    # deleted while its pages were read has nothing left to search, so stop
    # here rather than paying to embed it and logging a foreign-key warning
    # for every usage row of a project that no longer exists.
    if not db.document_exists(document_id):
        log.warning("[doc %s] deleted while processing — stopping before embedding", doc_tag)
        return {"skipped": "document deleted"}
    to_embed = db.chunks_to_embed(document_id)
    embedded_ids: list[str] = []
    progress.stage("embed")
    if not config.EMBEDDINGS_ENABLED:
        # EMBEDDINGS_ENABLED=false: skip the provider and Qdrant entirely. Chunks keep a
        # NULL embeddingId and are picked up by a later run once re-enabled, so
        # summaries can be tested without spending the embedding rate limit.
        log.warning(
            "[doc %s] stage 5/6 embed SKIPPED (EMBEDDINGS_ENABLED=false) — "
            "%d chunks left unindexed; chat retrieval will find nothing until re-enabled",
            doc_tag,
            len(to_embed),
        )
    else:
        log.info("[doc %s] stage 5/6 embed: %d chunks to index", doc_tag, len(to_embed))
        try:
            # One call per discipline, so each one's embedding cost is its own.
            by_discipline: dict[str, list[dict]] = {}
            for chunk in to_embed:
                by_discipline.setdefault(process_stage(chunk.get("page_discipline")), []).append(chunk)
            for stage, chunks in by_discipline.items():
                with usage.tagged(None, stage):
                    embedded_ids += embeddings.embed_document_chunks(
                        chunks, previous_document_id=previous_id
                    )
            if retired is not None:
                embeddings.delete_document_points(retired)
            if embedded_ids:
                db.set_embedding_ids(embedded_ids)
                others = [
                    c
                    for c in db.embedded_chunk_payloads(project_id)
                    if c["chunk_id"] not in set(embedded_ids)
                ]
                embeddings.refresh_payloads(others)
        except Exception:
            log.exception("[doc %s] stage 5/6 embed FAILED", doc_tag)
            raise
        log.info(
            "[doc %s] stage 5/6 embed done: %d/%d chunks in Qdrant",
            doc_tag,
            len(embedded_ids),
            len(to_embed),
        )

    try:
        import rfi_sources

        with db.connect() as conn:
            rfi_sources.exclude_if_rfi(conn, document_id)
    except Exception as exc:  # never fail an ingest over this
        log.warning("[doc %s] could not check whether this is an RFI form: %s", doc_tag, exc)
    progress.stage("finalize", 1, 1)
    db.set_document_problem(document_id, None, "completed")
    cache.invalidate_summaries(project_id)
    result = {
        "chunks": len(to_embed),
        "embedded": len(embedded_ids),
        "pages": page_count,
        "processed": processed,
        "resumedSkip": skipped,
        "ocrPages": ocr_count,
        "supersededPrevious": retired is not None,
        "embeddingsEnabled": config.EMBEDDINGS_ENABLED,
        **spend.summary(),
    }
    # Before the finalize line, because the cost is a fact about the run and
    # the finalize line is a fact about the job. A page said "27 images where
    # the whole-sheet pass sends 1" four hundred times and nobody added it up.
    spend.report(f"[doc {doc_tag}]")
    log.info(
        "[doc %s] stage 6/6 finalize: completed in %.1fs — %s",
        doc_tag,
        time.monotonic() - started,
        result,
    )
    return result
