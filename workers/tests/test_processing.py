"""Per-page parallel extraction.

A page is independent work, so the pages of one document are processed by a
thread pool. What must NOT change is the failure contract the pipeline rests
on: every page commits on its own, a crash leaves the finished ones saved, and
a retry resumes. These exercise that with the storage/database calls faked, so
the concurrency itself is what is under test.
"""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import os  # noqa: E402
import pathlib  # noqa: E402
import db  # noqa: E402
import time  # noqa: E402
import tables  # noqa: E402
import fitz  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture
def pdf_path(tmp_path):
    """A small multi-page PDF with real text, written to disk — the extractor
    reopens the file per thread, so it has to be a genuine file."""
    doc = fitz.open()
    for n in range(12):
        page = doc.new_page(width=612, height=792)
        page.insert_text((72, 200), f"SHEET A-{n + 101}", fontsize=18)
    path = tmp_path / "set.pdf"
    doc.save(path)
    doc.close()
    return str(path)


@pytest.fixture
def processing(monkeypatch):
    """processing with storage and the database stubbed out."""
    import processing as module

    monkeypatch.setattr(module.storage, "put_bytes", lambda *a, **k: None)
    monkeypatch.setattr(module.storage, "page_image_key", lambda *a: "img")
    monkeypatch.setattr(module.storage, "page_thumb_key", lambda *a: "thumb")
    monkeypatch.setattr(module.storage, "page_text_key", lambda *a: "text")
    monkeypatch.setattr(module.db, "upsert_page", lambda *a, **k: None)
    monkeypatch.setattr(module.db, "replace_page_chunks", lambda *a, **k: None)
    monkeypatch.setattr(module.db, "set_page_ocr", lambda *a, **k: None)
    monkeypatch.setattr(module.db, "set_page_fully_processed", lambda *a, **k: None)
    monkeypatch.setattr(module.db, "set_page_text", lambda *a, **k: None)
    # These count pages through closures, which only threads share; TestPageProcesses runs the processes.
    monkeypatch.setattr(module.config, "PAGE_PROCESSES", False)
    return module


class TestParallelExtraction:
    def test_every_page_is_processed_exactly_once(self, processing, pdf_path, monkeypatch):
        seen: list[int] = []
        lock = threading.Lock()
        original = processing._process_page

        def record(project_id, document_id, pdf, index, offset, spend=None, *_modes):
            with lock:
                seen.append(index)
            return original(project_id, document_id, pdf, index, offset)

        monkeypatch.setattr(processing, "_process_page", record)
        processed, ocr = processing._extract_pages(
            "p", "d", pdf_path, list(range(12)), 0, 12, "test", processing.DocumentSpend()
        )
        assert processed == 12
        assert ocr == 0
        assert sorted(seen) == list(range(12))

    def test_pages_really_do_overlap(self, processing, pdf_path, monkeypatch):
        """The point of the change: more than one page in flight at a time."""
        monkeypatch.setattr(processing.config, "PAGE_CONCURRENCY", 4)
        inside = 0
        peak = 0
        lock = threading.Lock()
        start = threading.Event()

        def slow(project_id, document_id, pdf, index, offset, spend=None, *_modes):
            nonlocal inside, peak
            with lock:
                inside += 1
                peak = max(peak, inside)
            # Hold long enough that serial execution could not overlap.
            start.wait(0.05)
            with lock:
                inside -= 1
            return False

        monkeypatch.setattr(processing, "_process_page", slow)
        processing._extract_pages(
            "p", "d", pdf_path, list(range(12)), 0, 12, "test", processing.DocumentSpend()
        )
        assert peak > 1, "pages were still processed one at a time"

    def test_one_thread_still_works(self, processing, pdf_path, monkeypatch):
        """PAGE_CONCURRENCY=1 must behave exactly like the old serial loop."""
        monkeypatch.setattr(processing.config, "PAGE_CONCURRENCY", 1)
        processed, _ = processing._extract_pages(
            "p", "d", pdf_path, list(range(5)), 0, 5, "test", processing.DocumentSpend()
        )
        assert processed == 5

    def test_nothing_to_do_is_not_an_error(self, processing, pdf_path):
        assert processing._extract_pages(
            "p", "d", pdf_path, [], 0, 0, "test", processing.DocumentSpend()
        ) == (0, 0)

    def test_resume_only_processes_the_pages_it_was_given(self, processing, pdf_path):
        """Resuming after a crash hands in the remaining indices only."""
        processed, _ = processing._extract_pages(
            "p", "d", pdf_path, [7, 8, 9, 10, 11], 0, 12, "test", processing.DocumentSpend()
        )
        assert processed == 5


class TestPageProcesses:
    """Pages in separate processes, so their CPU work runs side by side rather than
    taking turns on Python's one lock. "fork" so the stubs above reach the children."""

    @pytest.fixture
    def procs(self, processing, monkeypatch):
        monkeypatch.setattr(processing.config, "PAGE_PROCESSES", True)
        monkeypatch.setattr(processing, "_POOL_CONTEXT", "fork")
        monkeypatch.setattr(processing, "_page_processes", lambda modes, indices: True)
        return processing

    def test_every_page_runs_and_its_timings_come_back(self, procs, pdf_path):
        processed, ocr = procs._extract_pages("p", "d", pdf_path, list(range(6)), 0, 6, "test",
                                              procs.DocumentSpend(), modes={i: (True, False, None) for i in range(6)})
        assert (processed, ocr) == (6, 0)

    def test_a_failing_page_raises_in_the_parent(self, procs, pdf_path, monkeypatch):
        def explode(project_id, document_id, pdf, index, *rest):
            raise RuntimeError(f"page {index + 1} is corrupt")

        monkeypatch.setattr(procs, "_process_page", explode)
        with pytest.raises(RuntimeError, match="corrupt"):
            procs._extract_pages("p", "d", pdf_path, list(range(4)), 0, 4, "test", procs.DocumentSpend())

    def test_an_error_that_cannot_leave_the_process_still_says_what_happened(self, procs, pdf_path, monkeypatch):
        def explode(project_id, document_id, pdf, index, *rest):
            exc = RuntimeError("could not parse color space")
            exc.handle = threading.Lock()  # like a MuPDF error: cannot be pickled
            raise exc

        monkeypatch.setattr(procs, "_process_page", explode)
        with pytest.raises(RuntimeError, match="color space"):
            procs._extract_pages("p", "d", pdf_path, [0], 0, 1, "test", procs.DocumentSpend())

    def test_a_vision_tally_from_a_process_adds_up(self, processing):
        spend = processing.DocumentSpend()
        spend.merge({"crop_pages": 1, "sheet_pages": 0, "images": 27, "calls": 5, "refusals": {"no grid": 2}})
        spend.merge({"crop_pages": 0, "sheet_pages": 1, "images": 1, "calls": 1, "refusals": {"no grid": 1}})
        assert spend.summary()["vlmImages"] == 28 and spend.refusals == {"no grid": 3}

    def test_a_local_ocr_engine_keeps_a_full_pass_on_threads(self, processing, monkeypatch):
        """Each process would load the OCR models again: the memory that took a laptop down."""
        monkeypatch.setattr(processing.config, "PAGE_PROCESSES", True)
        monkeypatch.setattr(processing.config, "OCR_ENABLED", True)
        monkeypatch.setattr(processing.ocr, "google_ready", lambda stage: False)
        monkeypatch.setattr(processing.ocr, "_local", lambda stage: "rapid")
        full, quick = {0: (False, True, None)}, {0: (True, False, None)}
        assert not processing._page_processes(full, [0])
        assert processing._page_processes(quick, [0])
        monkeypatch.setattr(processing.ocr, "google_ready", lambda stage: True)
        assert processing._page_processes(full, [0])


class TestOcrRetryAtTheEnd:
    """A page whose OCR failed is tried once more after the rest of the document;
    before, nothing ever read it again and it stayed without OCR text."""

    def _read(self, processing, monkeypatch, fails):
        calls, marked = [], []

        def read_page(page, stage):
            n = page.number + 1
            calls.append(n)
            if fails(n, calls.count(n)):
                raise processing.ocr.OcrError("Google Vision could not be reached (ConnectError), 3 times")
            return processing.page_ocr.PageOcr(reason=None)

        monkeypatch.setattr(processing.page_ocr, "read_page", read_page)
        monkeypatch.setattr(processing.db, "set_page_ocr", lambda doc, n, *a: marked.append(n))
        return calls, marked

    def test_a_page_that_failed_is_read_on_the_second_try(self, processing, pdf_path, monkeypatch):
        calls, marked = self._read(processing, monkeypatch, lambda n, tries: n == 4 and tries == 1)
        processing._extract_pages("p", "d", pdf_path, list(range(6)), 0, 6, "test", processing.DocumentSpend())
        assert calls.count(4) == 2
        assert sorted(marked) == [1, 2, 3, 4, 5, 6]

    def test_a_second_failure_stops_the_retries(self, processing, pdf_path, monkeypatch):
        """Still failing means the outage is still on: page 6 is not tried again,
        and neither page is marked read, so a later scan can read it."""
        calls, marked = self._read(processing, monkeypatch, lambda n, tries: n in (4, 6))
        processed, _ = processing._extract_pages(
            "p", "d", pdf_path, list(range(6)), 0, 6, "test", processing.DocumentSpend()
        )
        assert processed == 6
        assert calls.count(4) == 2 and calls.count(6) == 1
        assert sorted(marked) == [1, 2, 3, 5]


class TestFailureContract:
    def test_a_failing_page_raises_so_bullmq_retries(
        self, processing, pdf_path, monkeypatch
    ):
        def explode(project_id, document_id, pdf, index, offset, spend=None, *_modes):
            if index == 3:
                raise RuntimeError("page 4 is corrupt")
            return False

        monkeypatch.setattr(processing, "_process_page", explode)
        with pytest.raises(RuntimeError, match="corrupt"):
            processing._extract_pages(
            "p", "d", pdf_path, list(range(12)), 0, 12, "test", processing.DocumentSpend()
        )

    def test_pages_that_succeeded_before_a_failure_are_kept(
        self, processing, pdf_path, monkeypatch
    ):
        """Partial results survive — the whole reason pages commit individually."""
        monkeypatch.setattr(processing.config, "PAGE_CONCURRENCY", 2)
        committed: list[int] = []
        lock = threading.Lock()

        def half_broken(project_id, document_id, pdf, index, offset, spend=None, *_modes):
            if index == 9:
                raise RuntimeError("boom")
            with lock:
                committed.append(index)
            return False

        monkeypatch.setattr(processing, "_process_page", half_broken)
        with pytest.raises(RuntimeError):
            processing._extract_pages(
            "p", "d", pdf_path, list(range(12)), 0, 12, "test", processing.DocumentSpend()
        )
        assert committed, "no page was committed before the failure"
        assert 9 not in committed


class TestThumbnail:
    def test_rendered_from_the_page_not_the_full_size_png(self, processing, pdf_path):
        """Regression guard: the thumbnail takes a page, not PNG bytes. Passing
        the big PNG back in was ~18 MP of decode per page."""
        doc = fitz.open(pdf_path)
        jpeg = processing._thumbnail_jpg(doc[0])
        doc.close()
        assert jpeg.startswith(b"\xff\xd8"), "not a JPEG"

    def test_thumbnail_is_the_configured_width(self, processing, pdf_path):
        from PIL import Image
        import io

        doc = fitz.open(pdf_path)
        jpeg = processing._thumbnail_jpg(doc[0])
        doc.close()
        with Image.open(io.BytesIO(jpeg)) as img:
            # MuPDF rounds to whole pixels when scaling.
            assert abs(img.width - processing.config.THUMB_WIDTH) <= 2

    def test_page_picture_is_a_256_colour_png_at_the_render_zoom(self, processing, pdf_path):
        from PIL import Image
        import io

        doc = fitz.open(pdf_path)
        png = processing._page_png(doc[0])
        width = doc[0].rect.width * processing.config.PAGE_RENDER_ZOOM
        doc.close()
        with Image.open(io.BytesIO(png)) as img:
            assert img.format == "PNG" and img.mode == "P"
            assert abs(img.width - width) <= 2


class TestTableDetectionBudget:
    """Detection cost is unbounded on drawing-heavy sheets — measured at 32s a
    page on a real structural set, against 0.1-0.8s on ordinary ones, which made
    ingest 4.8x slower. The budget caps the damage at ONE slow page per
    document rather than every page."""

    class _Page:
        """A page whose find_tables takes however long the test says."""

        def __init__(self, seconds: float, number: int = 0):
            self.seconds = seconds
            self.number = number

        def find_tables(self):
            time.sleep(self.seconds)
            return type("Found", (), {"tables": []})()

        def get_cdrawings(self):
            return []

    def setup_method(self):
        tables.reset_budget("doc")

    def test_a_fast_page_does_not_trip_it(self, monkeypatch):
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 0.5)
        tables.find_page_tables(self._Page(0.0), "doc")
        assert "doc" not in tables._gave_up

    def test_one_slow_page_stops_detection_for_the_whole_document(self, monkeypatch):
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 0.05)
        tables.find_page_tables(self._Page(0.12), "doc")
        assert "doc" in tables._gave_up

    def test_later_pages_return_immediately_without_scanning(self, monkeypatch):
        """The point: the remaining 86 pages must not each pay the 32 seconds."""
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 0.05)
        tables.find_page_tables(self._Page(0.12), "doc")

        scanned = {"count": 0}

        class _Counting(self._Page):
            def find_tables(self_inner):
                scanned["count"] += 1
                return super().find_tables()

        started = time.perf_counter()
        assert tables.find_page_tables(_Counting(5.0), "doc") == []
        assert scanned["count"] == 0
        assert time.perf_counter() - started < 0.5

    def test_documents_do_not_infect_each_other(self, monkeypatch):
        """Two documents extract concurrently; a drawing set giving up must not
        disable schedules on an architectural set in the next job."""
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 0.05)
        tables.find_page_tables(self._Page(0.12), "slow-doc")
        assert "slow-doc" in tables._gave_up
        assert "other-doc" not in tables._gave_up
        tables.reset_budget("slow-doc")

    def test_a_retry_gets_a_clean_budget(self, monkeypatch):
        """process_document calls reset_budget on every attempt: a retry
        re-reads the document and must not inherit the give-up."""
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 0.05)
        tables.find_page_tables(self._Page(0.12), "doc")
        tables.reset_budget("doc")
        assert "doc" not in tables._gave_up

    def test_disabled_entirely_never_scans(self, monkeypatch):
        monkeypatch.setattr(tables.config, "TABLE_EXTRACTION_ENABLED", False)
        assert tables.find_page_tables(self._Page(9.0), "doc") == []


class TestTableDetectionSerialization:
    """find_tables() is pure Python (pymupdf/table.py), so it holds the GIL for
    its whole run. Concurrent scans bought no parallelism and cost twice: the
    budget could not engage before every thread was already inside a scan, and
    the uploads that should have overlapped were starved of the GIL."""

    def setup_method(self):
        tables.reset_budget("doc")

    class _SlowPage:
        def __init__(self, seconds, live, peak, lock, number=0):
            self.seconds, self.live, self.peak, self.lock = seconds, live, peak, lock
            self.number = number

        def find_tables(self):
            with self.lock:
                self.live[0] += 1
                self.peak[0] = max(self.peak[0], self.live[0])
            time.sleep(self.seconds)
            with self.lock:
                self.live[0] -= 1
            return type("Found", (), {"tables": []})()

        def get_cdrawings(self):
            return []

    def test_only_one_page_is_ever_scanned_at_a_time(self, monkeypatch):
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 30)
        live, peak, lock = [0], [0], threading.Lock()
        pages = [self._SlowPage(0.15, live, peak, lock, n) for n in range(6)]

        threads = [
            threading.Thread(target=tables.find_page_tables, args=(page, "doc"))
            for page in pages
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert peak[0] == 1, f"{peak[0]} concurrent scans — the GIL fight is back"

    def test_a_page_arriving_mid_scan_skips_rather_than_queues(self, monkeypatch):
        """It must not block: the whole point is that the thread goes back to
        its uploads instead of waiting on GIL-bound Python."""
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 30)
        live, peak, lock = [0], [0], threading.Lock()
        blocker = self._SlowPage(0.4, live, peak, lock)

        thread = threading.Thread(target=tables.find_page_tables, args=(blocker, "doc"))
        thread.start()
        time.sleep(0.05)  # let it get inside the scan

        started = time.perf_counter()
        assert tables.find_page_tables(self._SlowPage(0.4, live, peak, lock), "doc") == []
        assert time.perf_counter() - started < 0.2, "it queued instead of skipping"
        thread.join()

    def test_the_lock_is_released_when_detection_raises(self, monkeypatch):
        """A raising page must not wedge detection shut for the whole process."""
        monkeypatch.setattr(tables.config, "TABLE_DETECTION_BUDGET_SECONDS", 30)

        class _Boom:
            number = 0

            def find_tables(self):
                raise RuntimeError("malformed content stream")

        assert tables.find_page_tables(_Boom(), "doc") == []
        assert not tables._probe_lock.locked()

        live, peak, lock = [0], [0], threading.Lock()
        assert tables.find_page_tables(self._SlowPage(0.0, live, peak, lock), "doc") == []
        assert peak[0] == 1, "the next page was never scanned — the lock leaked"


class TestPageHandlesAreClosed:
    """Each pool thread opens its own fitz.Document (PyMuPDF is not thread-safe
    across a shared one) and nothing used to close them. Windows will not delete
    an open file, so TemporaryDirectory cleanup raised WinError 32 — which then
    REPLACED the real outcome, failing jobs whose pages had all been extracted
    and committed. On Linux the leak is silent: unlinking an open file is legal.
    """

    def _track(self, processing, monkeypatch, fail_on=None):
        """Record every Document the extractor opens. Patched AFTER the fixture
        has written its PDF — processing.fitz is the shared module, so this
        would otherwise intercept the test's own fitz.open() too."""
        opened = []
        real_open = processing.fitz.open

        def tracking_open(*args, **kwargs):
            doc = real_open(*args, **kwargs)
            opened.append(doc)
            return doc

        monkeypatch.setattr(processing.fitz, "open", tracking_open)

        def fake_page(project_id, document_id, pdf, index, offset, spend=None, *_modes):
            if fail_on is not None and index == fail_on:
                raise RuntimeError("page exploded")
            return False

        monkeypatch.setattr(processing, "_process_page", fake_page)
        return opened

    def test_every_thread_handle_is_closed_on_success(
        self, processing, pdf_path, monkeypatch
    ):
        opened = self._track(processing, monkeypatch)
        processing._extract_pages(
            "p", "d", pdf_path, list(range(12)), 0, 12, "d", processing.DocumentSpend()
        )
        assert opened, "the test never observed a Document being opened"
        assert all(d.is_closed for d in opened)

    def test_they_are_closed_when_a_page_fails_too(
        self, processing, pdf_path, monkeypatch
    ):
        """The failure path is where it mattered: the caller is about to remove
        the temp directory, and a leaked handle turns the real error into a
        confusing PermissionError about a temp file."""
        opened = self._track(processing, monkeypatch, fail_on=3)
        with pytest.raises(RuntimeError):
            processing._extract_pages(
            "p", "d", pdf_path, list(range(12)), 0, 12, "d", processing.DocumentSpend()
        )
        assert opened
        assert all(d.is_closed for d in opened)

    def test_the_temp_directory_can_be_removed_afterwards(
        self, processing, pdf_path, monkeypatch, tmp_path
    ):
        """The actual symptom, asserted directly: on Windows rmtree raises
        PermissionError while any handle to the file is still open."""
        import shutil

        workdir = tmp_path / "work"
        workdir.mkdir()
        target = workdir / "original.pdf"
        target.write_bytes(pathlib.Path(pdf_path).read_bytes())

        monkeypatch.setattr(processing, "_process_page", lambda *a, **k: False)
        processing._extract_pages(
            "p", "d", str(target), list(range(12)), 0, 12, "d", processing.DocumentSpend()
        )

        shutil.rmtree(workdir)  # raises if anything still holds original.pdf
        assert not workdir.exists()


class TestDuplicateDeliveryIsRefused:
    """BullMQ re-delivers a job whose lock lapsed, and these run for minutes. A
    real run had one 148-page document processed twice at once, interleaving
    page counters and doubling uploads on the slowest link in the system."""

    def test_a_second_delivery_walks_away(self, processing, monkeypatch):
        from contextlib import contextmanager

        @contextmanager
        def busy(_document_id):
            yield False  # someone else holds it

        monkeypatch.setattr(processing.db, "document_lock", busy)
        ran = {"count": 0}
        monkeypatch.setattr(
            processing, "_process_document", lambda *a: ran.__setitem__("count", 1)
        )

        result = processing.process_document("p", "d", "key")
        assert result == {"skipped": "already processing"}
        assert ran["count"] == 0, "it duplicated the work anyway"

    def test_the_first_delivery_runs_normally(self, processing, monkeypatch):
        from contextlib import contextmanager

        @contextmanager
        def free(_document_id):
            yield True

        monkeypatch.setattr(processing.db, "document_lock", free)
        monkeypatch.setattr(processing, "_process_document", lambda *a: {"pages": 7})
        assert processing.process_document("p", "d", "key") == {"pages": 7}


def test_document_and_project_locks_never_collide():
    """Same id, two different locks: a document lock must not accidentally
    serialize the whole project it belongs to."""
    same_id = "a52ef361-8194-42bc-bb4f-454c431bc886"
    assert db._lock_key(same_id) != db._lock_key(f"document:{same_id}")


# --- which vision pass runs, and what happens when it declines --------------


class TestTheVisionPassRoutes:
    """`VLM_CROP` picks the pass; every refusal lands on the same fallback.

    The crop pass REPLACES the sheet pass rather than joining it — two accounts
    of the same intersection in one corpus have nothing to say which retrieval
    should surface, and running both would move two variables at once in the
    only experiment that can say whether cropping works. So the contract is
    narrow: crops when asked, whole sheet when the crops decline, and never
    both.
    """

    @staticmethod
    def _page():
        doc = fitz.open()
        return doc, doc.new_page(width=42 * 72, height=30 * 72)

    @pytest.fixture
    def wired(self, monkeypatch):
        import config
        import processing
        import vlm

        called = []
        monkeypatch.setattr(config, "VLM_ENABLED", True)
        monkeypatch.setattr(processing.config, "VLM_ENABLED", True)
        monkeypatch.setattr(vlm, "available", lambda: True)
        monkeypatch.setattr(vlm, "render", lambda page: b"png")

        def sheet_pass(png, **kwargs):
            called.append("sheet")
            return "whole sheet"

        monkeypatch.setattr(vlm, "describe_page", sheet_pass)
        # The gating rule is a collaborator of the routing now, so the default
        # here is "this page can be cropped" and a test that wants the refusal
        # path overrides it. Left unstubbed, every one of these synthetic blank
        # pages has no grid and the routing would never reach the crop pass —
        # which is the gate working, and would make these tests pass for the
        # wrong reason.
        monkeypatch.setattr(
            vlm, "crop_decision", lambda page: vlm.CropDecision(True, "stubbed", 4)
        )
        return processing, vlm, called

    def test_off_runs_the_whole_sheet_pass(self, wired, monkeypatch):
        processing, vlm, called = wired
        monkeypatch.setattr(vlm, "CROP_MODE", "off")
        monkeypatch.setattr(
            vlm, "describe_crops", lambda *a, **k: pytest.fail("must not be called")
        )
        doc, page = self._page()
        assert processing._describe_page(page, "p", 1) == "whole sheet"
        assert called == ["sheet"]
        doc.close()

    def test_a_gated_out_page_goes_to_the_whole_sheet_pass(self, wired, monkeypatch):
        """The gating rule's contract, from the caller's side. Every refusal —
        no grid, no vector text, more intersections than the cap — lands on the
        pass the crop mode was meant to improve on, because a page still
        deserves the description it would have had before this existed."""
        processing, vlm, called = wired
        monkeypatch.setattr(vlm, "CROP_MODE", "intersections")
        monkeypatch.setattr(
            vlm, "crop_decision", lambda page: vlm.CropDecision(False, "no orthogonal grid", 0)
        )
        monkeypatch.setattr(
            vlm, "describe_crops", lambda *a, **k: pytest.fail("gated out, must not be called")
        )
        doc, page = self._page()
        spend = processing.DocumentSpend()
        assert processing._describe_page(page, "p", 1, spend) == "whole sheet"
        assert called == ["sheet"]
        assert spend.refusals == {"no orthogonal grid": 1}
        assert spend.crop_pages == 0 and spend.sheet_pages == 1
        doc.close()

    def test_the_document_tally_counts_what_each_page_cost(self, wired, monkeypatch):
        processing, vlm, called = wired
        monkeypatch.setattr(vlm, "CROP_MODE", "intersections")
        monkeypatch.setattr(vlm, "CROP_BATCH", 6)
        monkeypatch.setattr(
            vlm, "crop_decision", lambda page: vlm.CropDecision(True, "ok", 24)
        )
        monkeypatch.setattr(vlm, "describe_crops", lambda *a, **k: "At 4/B: footing F1.")
        doc, page = self._page()
        spend = processing.DocumentSpend()
        processing._describe_page(page, "p", 1, spend)
        # 24 intersections is 24 IMAGES however few requests carry them: on
        # Gemini each image part is billed its own budget, so batching saves
        # round trips and not image tokens.
        assert spend.images == 24
        assert spend.calls == 4
        assert spend.summary()["vlmCropPages"] == 1
        doc.close()

    def test_intersections_replaces_it_rather_than_joining_it(self, wired, monkeypatch):
        processing, vlm, called = wired
        monkeypatch.setattr(vlm, "CROP_MODE", "intersections")
        monkeypatch.setattr(vlm, "describe_crops", lambda *a, **k: "At 4/B: footing F1.")
        doc, page = self._page()
        assert processing._describe_page(page, "p", 1) == "At 4/B: footing F1."
        assert called == [], "the whole-sheet pass must not also run"
        doc.close()

    def test_a_declined_crop_pass_falls_back_instead_of_losing_the_page(
        self, wired, monkeypatch
    ):
        """No grid, too many intersections, nothing readable — one answer to
        all of them, because the page still deserves the description it would
        have had before this mode existed."""
        processing, vlm, called = wired
        monkeypatch.setattr(vlm, "CROP_MODE", "intersections")
        monkeypatch.setattr(vlm, "describe_crops", lambda *a, **k: None)
        doc, page = self._page()
        assert processing._describe_page(page, "p", 1) == "whole sheet"
        assert called == ["sheet"]
        doc.close()

    def test_a_raising_crop_pass_is_still_never_a_failed_page(self, wired, monkeypatch):
        processing, vlm, called = wired
        monkeypatch.setattr(vlm, "CROP_MODE", "intersections")

        def boom(*a, **k):
            raise RuntimeError("provider exploded")

        monkeypatch.setattr(vlm, "describe_crops", boom)
        doc, page = self._page()
        assert processing._describe_page(page, "p", 1) is None
        doc.close()


class TestGridMarksNeverFailAPage:
    """The geometric reader is an ADDITION to what a page stores: switched
    off it adds nothing, and an error inside it costs only its own chunk."""

    def test_switched_off_it_adds_nothing(self, processing, monkeypatch):
        monkeypatch.setattr(processing.config, "GRID_MARKS_ENABLED", False)
        monkeypatch.setattr(
            processing.gridmarks, "chunks_for", lambda page: pytest.fail("ran while disabled")
        )
        assert processing._grid_marks(object(), 3) == []

    def test_an_error_is_a_warning_not_a_failed_page(self, processing, monkeypatch, caplog):
        monkeypatch.setattr(processing.config, "GRID_MARKS_ENABLED", True)

        def boom(page):
            raise RuntimeError("odd grid")

        monkeypatch.setattr(processing.gridmarks, "chunks_for", boom)
        with caplog.at_level("WARNING"):
            assert processing._grid_marks(object(), 3) == []
        assert "grid marks skipped" in caplog.text

    def test_a_gridded_sheet_stores_its_marks_beside_its_text(self, processing, monkeypatch):
        """End to end through `_process_page`: the gridmarks chunk reaches the
        same write as the page's text chunks, and replaces nothing."""
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_gridmarks

        monkeypatch.setattr(processing.config, "GRID_MARKS_ENABLED", True)
        monkeypatch.setattr(processing.config, "VLM_ENABLED", False)
        written = []
        monkeypatch.setattr(
            processing.db, "replace_page_chunks", lambda doc, n, chunks: written.extend(chunks)
        )
        doc, _ = test_gridmarks.sheet()
        processing._process_page("proj", "doc", doc, 0, 0)
        kinds = [c.kind for c in written]
        assert "gridmarks" in kinds and "text" in kinds
        marks = next(c for c in written if c.kind == "gridmarks")
        assert "At 1/A: C-6 (14 x 30)." in marks.text
        doc.close()


class TestPageOcrAtIngest:
    """page_ocr at ingest: what is stored, and when a page is marked read."""

    def _blank_drawing(self):
        import fitz

        doc = fitz.open()
        page = doc.new_page(width=600, height=400)
        page.draw_rect(fitz.Rect(100, 100, 160, 112), color=(0, 0, 0), fill=(0, 0, 0))
        return doc

    def _stub_engine(self, monkeypatch, available=True):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import ocr
        import test_page_ocr

        monkeypatch.setattr(ocr, "available", lambda stage="upload": available)
        monkeypatch.setattr(ocr, "image_lines", test_page_ocr._boxes_engine)

    def test_a_page_with_no_text_layer_is_read_and_marked_examined(self, processing, monkeypatch):
        import page_ocr

        self._stub_engine(monkeypatch)
        monkeypatch.setattr(processing.config, "VLM_ENABLED", False)
        written, marked = [], []
        monkeypatch.setattr(processing.db, "replace_page_chunks", lambda doc, n, chunks: written.extend(chunks))
        monkeypatch.setattr(processing.db, "set_page_ocr", lambda *a: marked.append(a))
        assert processing._process_page("proj", "doc", self._blank_drawing(), 0, 0) is True
        assert [c.source_model for c in written] == [page_ocr.SOURCE_MODEL]
        assert marked[0][2]["reason"] == "no text layer" and marked[0][3] == page_ocr.OCR_VERSION

    def test_without_an_engine_the_page_is_left_for_one_that_has_it(self, processing, monkeypatch):
        self._stub_engine(monkeypatch, available=False)
        monkeypatch.setattr(processing.config, "VLM_ENABLED", False)
        marked = []
        monkeypatch.setattr(processing.db, "set_page_ocr", lambda *a: marked.append(a))
        assert processing._process_page("proj", "doc", self._blank_drawing(), 0, 0) is False
        assert marked == []


def test_a_reviewers_markup_never_reaches_the_extracted_text(processing, tmp_path, monkeypatch):
    """A stamp's words are read as page text, and a FreeText note is drawn into
    every render that OCR and the vision pass read: neither is the drawing."""
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 200), "FOOTING F1 24 INCH", fontsize=12)
    page.add_freetext_annot(fitz.Rect(72, 300, 400, 340), "WHY IS THIS 30 INCH", fontsize=12)
    page.add_stamp_annot(fitz.Rect(300, 400, 500, 460), stamp=0)  # "APPROVED"
    path = tmp_path / "marked.pdf"
    doc.save(path)
    seen = []

    class Stop(Exception):
        pass

    def capture(text):
        seen.append(text)
        raise Stop
    monkeypatch.setattr(processing.chunker, "strip_nul", capture)
    with fitz.open(path) as pdf:
        assert "APPROVED" in pdf[0].get_text()  # PyMuPDF does read the stamp as page text
        with pytest.raises(Stop):
            processing._process_page("proj", "doc", pdf, 0, 0)
        assert pdf[0].first_annot is None  # so no render, OCR tile or grid read sees the note either
    assert "FOOTING F1" in seen[0] and "APPROVED" not in seen[0]
    assert fitz.open(path)[0].first_annot is not None  # the stored file keeps its markup


def test_a_document_deleted_mid_run_is_never_embedded(monkeypatch, tmp_path):
    """Embedding costs money; a project deleted while its pages were read has
    nothing left to search, and its usage rows fail their foreign key."""
    import contextlib

    import fitz

    import processing as proc

    def fake_download(key, path):
        doc = fitz.open()
        doc.new_page()
        doc.save(path)

    exists = iter([True, False])  # there at the start, gone before embedding
    fake = {
        "document_exists": lambda _id: next(exists),
        "set_document_status": lambda *a: None,
        "set_document_progress": lambda *a: None,
        "set_document_pages": lambda *a: None,
        "combined_offset": lambda *a: 0,
        "document_page_count": lambda *a: None,
        "page_states": lambda *a: {},
        "processing_choice": lambda *a: (True, set()),
        "document_revision_info": lambda _id: {"previous_version_id": None, "revision": 1},
        "project_lock": lambda _id: contextlib.nullcontext(),
        "recompute_combined_numbering": lambda _id: None,
        "chunks_to_embed": lambda _id: pytest.fail("embedding was prepared for a deleted document"),
    }
    for name, fn in fake.items():
        monkeypatch.setattr(proc.db, name, fn)
    monkeypatch.setattr(proc.storage, "download_to_file", fake_download)
    monkeypatch.setattr(proc, "_extract_pages", lambda *a, **k: (1, 0))
    monkeypatch.setattr(proc.embeddings, "embed_document_chunks",
                        lambda *a, **k: pytest.fail("a deleted document was embedded"))
    assert proc._process_document("proj", "doc-0123456789", "key") == {"skipped": "document deleted"}


class TestDisciplineFirst:
    """Quick pass for every page; the full pass only for chosen disciplines."""

    def _calls(self, processing, monkeypatch):
        calls: list[str] = []
        monkeypatch.setattr(processing.db, "upsert_page", lambda *a, **k: calls.append("picture"))
        monkeypatch.setattr(processing.db, "replace_page_chunks", lambda *a, **k: calls.append("chunks"))
        monkeypatch.setattr(processing.db, "set_page_fully_processed", lambda *a: calls.append("full"))
        return calls

    def test_quick_pass_makes_the_page_viewable_and_nothing_searchable(self, processing, pdf_path, monkeypatch):
        calls = self._calls(processing, monkeypatch)
        doc = fitz.open(pdf_path)
        assert processing._process_page("proj", "doc", doc, 0, 0, None, True, False) is False
        assert calls == ["picture"]

    def test_full_pass_alone_does_not_redraw_the_picture(self, processing, pdf_path, monkeypatch):
        calls = self._calls(processing, monkeypatch)
        doc = fitz.open(pdf_path)
        processing._process_page("proj", "doc", doc, 0, 0, None, False, True)
        assert calls == ["chunks", "full"]

    @pytest.mark.parametrize("discipline, fully, choice, due", [
        ("structural", False, (False, {"structural"}), True),
        ("mechanical", False, (False, {"structural"}), False),
        ("structural", True, (False, {"structural"}), False),  # never twice
        (None, False, (False, {"unsorted"}), True),
        (None, False, (False, {"general", "architectural", "structural"}), False),
        ("mechanical", False, (True, set()), True),  # older projects: everything
    ])
    def test_which_pages_are_due(self, discipline, fully, choice, due):
        import db

        assert db.is_due(discipline, fully, choice) is due

    def test_page_modes_split_new_and_chosen_pages(self, processing, monkeypatch):
        monkeypatch.setattr(processing.db, "page_states", lambda _d: {
            1: ("structural", False), 2: ("mechanical", False), 3: ("structural", True)})
        monkeypatch.setattr(processing.db, "processing_choice", lambda _p: (False, {"structural"}))
        # page 4 is new: viewable now, processed once its title block says structural
        assert processing._page_modes("proj", "doc", 4) == {0: (False, True, "structural"), 3: (True, False, None)}


def test_processing_spend_is_tagged_with_its_discipline(processing, pdf_path, monkeypatch):
    """Each page's model calls (the vision pass) are billed to the discipline
    the page was processed for, so 'Process now' on one discipline shows its cost."""
    import usage

    seen: list[dict | None] = []
    monkeypatch.setattr(processing, "_process_page", lambda *a, **k: seen.append(usage.current_tag()) or False)
    processing._extract_pages("proj", "doc", pdf_path, [0, 1], 0, 2, "doc", processing.DocumentSpend(),
                              None, {0: (False, True, "mechanical"), 1: (False, True, None)})
    assert sorted(t["stage"] for t in seen) == ["process:mechanical", "process:unsorted"]
    assert all(t["reviewRunId"] is None for t in seen)
    assert usage.current_tag() is None  # nothing leaks out of the pass


@pytest.mark.parametrize("waiting", [True, False])
def test_a_revision_retires_the_old_one_only_once_its_pages_are_sorted(monkeypatch, waiting):
    """Discipline-first: the quick pass makes nothing searchable, so retiring the old
    revision on that run left chat and search with neither until the full pass."""
    import contextlib

    import processing as proc

    events: list[str] = []
    fake = {
        "document_exists": lambda _id: True,
        "set_document_status": lambda *a: None,
        "set_document_progress": lambda *a: None,
        "set_document_problem": lambda *a: None,
        "document_page_count": lambda *a: 1,
        "page_states": lambda *a: {1: (None, False)},
        "processing_choice": lambda *a: (False, {"structural"}),
        "document_revision_info": lambda _id: {"previous_version_id": "old-doc-0123", "revision": 2},
        "waiting_for_sort": lambda *a: waiting,
        "supersede_document": lambda doc: events.append(f"supersede {doc}"),
        "delete_document_page_summaries": lambda *a: events.append("summaries"),
        "project_lock": lambda _id: contextlib.nullcontext(),
        "recompute_combined_numbering": lambda _id: None,
        "chunks_to_embed": lambda _id: [{"chunk_id": "c1", "page_discipline": None}],
        "set_embedding_ids": lambda *a: None,
        "embedded_chunk_payloads": lambda *a: [],
        "connect": lambda: contextlib.nullcontext(None),
    }
    for name, fn in fake.items():
        monkeypatch.setattr(proc.db, name, fn)
    monkeypatch.setattr(proc.config, "EMBEDDINGS_ENABLED", True)
    monkeypatch.setattr(proc.cache, "invalidate_summaries", lambda *a: None)
    monkeypatch.setattr(proc.embeddings, "embed_document_chunks",
                        lambda chunks, previous_document_id=None: events.append(f"reuse {previous_document_id}") or ["c1"])
    monkeypatch.setattr(proc.embeddings, "delete_document_points", lambda doc: events.append(f"delete {doc}"))
    monkeypatch.setattr(proc.embeddings, "refresh_payloads", lambda *a: None)

    result = proc._process_document("proj", "new-doc-0123456789", "key")

    assert "reuse old-doc-0123" in events  # vectors are copied from the old revision either way
    retired = ["supersede old-doc-0123", "summaries", "delete old-doc-0123"]
    assert [e for e in events if e in retired] == ([] if waiting else retired)
    assert result["supersededPrevious"] is (not waiting)
