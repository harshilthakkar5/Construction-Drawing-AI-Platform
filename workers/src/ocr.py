"""OCR wrapper (FR-7): PaddleOCR or RapidOCR, chosen per stage.

`OCR_ENGINE_UPLOAD` reads documents and title blocks as they are processed,
`OCR_ENGINE_RFI` reads for the RFI scan, reviews and grid labels: each is
paddle | rapid | google | off. RapidOCR runs the same PP-OCR models on ONNX Runtime.
google (Google Cloud Vision, paid) reads whole PAGES only (`google_lines`, called
by page_ocr); every image-level call below stays on RapidOCR (`_local`).
Either is an optional dependency; if it isn't installed (or OCR_ENABLED=false),
pages without a text layer keep empty text and a warning is logged instead of
failing the whole document.
"""

import gc
import os
import re
import threading
import time

import config
import logutil

log = logutil.get("ocr")

# One engine process per kind, so an upload and a scan using different engines
# never rebuild each other's engine on every image.
ENGINES = ("paddle", "rapid")
_PACKAGE = {"paddle": "paddleocr", "rapid": "rapidocr_onnxruntime"}
_NAME = {"paddle": "PaddleOCR", "rapid": "RapidOCR"}
_engines: dict = {}
_unavailable: set = set()

# ONE call into the engine at a time. A Paddle predictor is not thread-safe,
# and the engine is shared by every thread in the worker: PAGE_CONCURRENCY
# page threads at ingest, the scrape threads and an RFI scan, all at once.
# Concurrent runs corrupt its state, and after that EVERY call fails — the
# oneDNN "could not create a primitive" a scan logged on page after page.
# OCR is CPU-bound and Paddle already uses several cores per call, so the
# lock costs no throughput.
_lock = threading.RLock()

# Longest side a failed tile is retried at: PaddleOCR's own default, small
# enough that a worker short of memory can still run it.
FALLBACK_LIMIT = 960


class OcrError(RuntimeError):
    """The engine failed on an image even after a rebuild and a smaller retry."""


# Set once OCR must not run again in this process: a failure that looks like
# memory running out, or a worker still over OCR_MAX_RSS_MB after the engine
# was thrown away. A laptop whose OCR run grew until Docker's VM ran out of
# memory lost Docker AND the terminal; the old recovery made that worse by
# building a SECOND engine while the first was still held. Missing OCR on a
# few pages is recoverable (they stay unmarked for the next scan); a machine
# that falls over is not.
_halted: str | None = None
_calls: dict = {}  # images read per engine since it was (re)started
# Memory failures in a row. Each one ends the engine's process (all its memory
# goes back to the OS) and the next image starts a fresh one; only a run of
# them says the machine cannot hold even one engine, and stops OCR.
_memory_strikes = 0
# Turned off after the first engine failure while it is on (see config.OCR_MKLDNN).
_mkldnn = config.OCR_MKLDNN
MEMORY_STRIKES = 3

# How oneDNN, Paddle and the C++ runtime say "no memory left". "could not
# create a primitive" is oneDNN failing to allocate; it is also what a CPU
# without AVX says, and that never recovers either.
_MEMORY_SIGNS = ("could not create a primitive", "out of memory", "bad_alloc", "memoryerror",
                 "resourceexhausted", "cannot allocate", "failed to allocate", "alloc failed")


def _looks_like_memory(message: str) -> bool:
    m = message.lower()
    return any(sign in m for sign in _MEMORY_SIGNS)


def _rss_mb() -> float | None:
    """This process's resident memory in MB, or None when it cannot be read."""
    try:
        import psutil

        return psutil.Process().memory_info().rss / 2**20
    except Exception:
        return None


def _cgroup_free_mb(root: str = "/sys/fs/cgroup") -> float | None:
    """Room left under this container's memory limit (cgroup v2), or None
    outside a limited container. psutil reports the whole Docker VM, so a
    worker at its WORKER_MEM_LIMIT still looked like it had gigabytes free."""
    try:
        with open(f"{root}/memory.max") as f:
            limit = f.read().strip()
        if limit == "max":
            return None
        with open(f"{root}/memory.current") as f:
            used = int(f.read().strip())
        return (int(limit) - used) / 2**20
    except (OSError, ValueError):
        return None


def _free_mb() -> float | None:
    """Memory still available to this worker in MB: the machine's (or Docker
    VM's), or the container limit's when that is tighter."""
    try:
        import psutil

        free = psutil.virtual_memory().available / 2**20
    except Exception:
        free = None
    room = _cgroup_free_mb()
    if room is None:
        return free
    return room if free is None else min(free, room)


def _memory_report() -> str:
    """The numbers that say which limit was hit, for the halt message."""
    rss, free = _rss_mb(), _free_mb()
    parts = []
    if rss is not None:
        parts.append(f"worker using {rss:.0f} MB")
    if free is not None:
        parts.append(f"{free:.0f} MB free" + (" under the container limit" if _cgroup_free_mb() is not None else ""))
    return "; ".join(parts) or "memory figures unavailable"


def halted() -> str | None:
    """Why OCR is stopped in this worker process, or None."""
    return _halted


def _halt(reason: str) -> None:
    global _halted
    _halted = reason
    _free_engine()
    # The image size in `reason` is the tile, always 1600px; the setting that
    # sizes the engine's work is OCR_DET_LIMIT, so say what it is now.
    lower = ("lower OCR_DET_LIMIT to 960 (now %d), " % config.OCR_DET_LIMIT
             if config.OCR_DET_LIMIT > 960 else "OCR_DET_LIMIT is already %d, so " % config.OCR_DET_LIMIT)
    log.error("OCR STOPPED in this worker until it is restarted: %s (%s). Pages not read stay unmarked and are "
              "read by a later scan. Fixes: give the worker more memory (WORKER_MEM_LIMIT, and the Docker "
              "VM's memory in .wslconfig on Windows), %slower PAGE_CONCURRENCY (now %d) so fewer pages are "
              "rendered beside the engine, or OCR_ENABLED=false.", reason, _memory_report(), lower,
              config.PAGE_CONCURRENCY)


def _free_engine(kind: str | None = None) -> None:
    """Drop one engine (every engine with no kind) AND end its process before
    anything new is built: a new engine next to a dead one doubles the memory
    at the worst moment."""
    for k in [kind] if kind else list(_engines):
        engine = _engines.pop(k, None)
        _calls.pop(k, None)
        close = getattr(engine, "close", None)
        if close:
            close()
        del engine
    gc.collect()


def engine_for(stage: str) -> str:
    """paddle | rapid | google | off for a stage: "rfi", or anything else for upload."""
    return config.OCR_ENGINE_RFI if stage == "rfi" else config.OCR_ENGINE_UPLOAD


def _local(stage: str) -> str:
    """The engine image-level calls use: a title block or a grid label is one
    small image each, and would be one billed Google call each."""
    kind = engine_for(stage)
    return "rapid" if kind == "google" else kind


GOOGLE_URL = "https://vision.googleapis.com/v1/images:annotate"
GOOGLE_MAX_B64 = 9_500_000      # Vision refuses a JSON request over 10 MB
GOOGLE_BW_CUT = 160  # grey at or above this is paper; pale linework goes, text stays
GOOGLE_MAX_PIXELS = 70_000_000  # ...and an image over 75 megapixels
# Seconds before the 2nd and 3rd try. Retrying at once lost two pages to a ~25 s
# network drop: both tries failed within the same second.
GOOGLE_RETRY_WAITS = (5, 30)
_google_noted: set = set()


def google_ready(stage: str = "upload") -> bool:
    """Whether this stage reads pages with Google Cloud Vision. A stage set to
    google without GOOGLE_VISION_API_KEY falls back to RapidOCR, said once."""
    if not config.OCR_ENABLED or engine_for(stage) != "google":
        return False
    note = "missing" if not config.GOOGLE_VISION_API_KEY else "ready"
    if (stage, note) not in _google_noted:
        _google_noted.add((stage, note))
        if note == "missing":
            log.warning("OCR (%s): Google Cloud Vision is chosen but GOOGLE_VISION_API_KEY is not set; "
                        "reading pages with RapidOCR instead", stage)
        else:
            log.info("OCR (%s): pages are read by Google Cloud Vision — each page picture is sent to Google, "
                     "one billed unit a page (first 1,000 a month free, then about $1.50 per 1,000)", stage)
    return note == "ready"


def _google_image(pix) -> bytes:
    """The page picture as Vision gets it: BLACK AND WHITE (1 bit, cut at
    `GOOGLE_BW_CUT`) as PNG, falling back to grey JPEG only when that would pass
    the request limit. Line art needs no greys: on UT Law S 129-131 Google read
    as many real words from it as from the grey picture (93.5-95.6% against
    92.2-95.0%) at a ninth of the bytes, 0.24 MB a sheet against 2.6 MB of JPEG,
    and answered in ~2 s instead of 12-20. The upload to Google is what a page
    waits on."""
    import io

    import fitz
    from PIL import Image

    gray = pix if pix.n == 1 and not pix.alpha else fitz.Pixmap(fitz.csGRAY, pix)
    out = io.BytesIO()
    # Straight to 1 bit through a table: 0.03 s a sheet against 0.19 for point() then convert().
    (Image.frombytes("L", (gray.width, gray.height), gray.samples)
     .point([255 if v >= GOOGLE_BW_CUT else 0 for v in range(256)], "1").save(out, "PNG"))
    data = out.getvalue()
    if len(data) * 4 / 3 < GOOGLE_MAX_B64:
        return data
    for quality in (90, 80, 70, 60):
        data = gray.tobytes("jpeg", jpg_quality=quality)
        if len(data) * 4 / 3 < GOOGLE_MAX_B64:
            return data
    raise OcrError("the page picture is too large for one Google Vision request even at JPEG quality 60")


def google_lines(pix) -> list[tuple[list, str, float]]:
    """Every line Google Cloud Vision (DOCUMENT_TEXT_DETECTION) reads in a
    Pixmap, as (four corner points in pixels, text, confidence) — the shape
    `image_lines` returns. One call is one billed unit. A line ends where Vision
    marks a line break. Raises OcrError when nothing could be read; a timeout,
    a rate limit or a server error is tried again after GOOGLE_RETRY_WAITS."""
    import base64

    body = {"requests": [{"image": {"content": base64.b64encode(_google_image(pix)).decode()},
                          "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
                          "imageContext": {"languageHints": ["en"]}}]}
    started = time.monotonic()
    try:
        return _ask_google(body)
    finally:
        _google_wait.seconds = getattr(_google_wait, "seconds", 0.0) + time.monotonic() - started


_google_wait = threading.local()


def take_google_wait() -> float:
    """Seconds this thread spent waiting on Google Vision since the last call."""
    waited, _google_wait.seconds = getattr(_google_wait, "seconds", 0.0), 0.0
    return waited


def _ask_google(body: dict) -> list[tuple[list, str, float]]:
    import httpx

    failure = ""
    for wait in (0, *GOOGLE_RETRY_WAITS):
        if wait:
            log.info("%s; trying Google Vision again in %ds", failure, wait)
            time.sleep(wait)
        try:
            r = httpx.post(GOOGLE_URL, json=body, headers={"X-Goog-Api-Key": config.GOOGLE_VISION_API_KEY},
                           timeout=180)
        except httpx.HTTPError as exc:
            failure = f"Google Vision could not be reached ({type(exc).__name__})"
            continue
        if r.status_code == 429 or r.status_code >= 500:
            failure = f"Google Vision answered {r.status_code}"
            continue
        if r.status_code != 200:
            # The body says why (bad key, API not enabled, billing off); it never echoes the key.
            raise OcrError(f"Google Vision answered {r.status_code}: {r.text[:300]}")
        res = (r.json().get("responses") or [{}])[0]
        if "error" in res:
            raise OcrError(f"Google Vision could not read the page: {res['error'].get('message', res['error'])}")
        return _google_as_lines(res)
    raise OcrError(f"{failure}, {len(GOOGLE_RETRY_WAITS) + 1} times")


def _google_as_lines(res: dict) -> list[tuple[list, str, float]]:
    """A Vision response's words joined into lines. Pure."""
    out = []
    for page in (res.get("fullTextAnnotation") or {}).get("pages", []):
        for block in page.get("blocks", []):
            for para in block.get("paragraphs", []):
                words, text, confs = [], "", []

                def flush():
                    nonlocal words, text, confs
                    if words and text.strip():
                        xs = [v.get("x", 0) for w in words for v in w["boundingBox"]["vertices"]]
                        ys = [v.get("y", 0) for w in words for v in w["boundingBox"]["vertices"]]
                        quad = [[min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]]
                        out.append((quad, zeros_for_os(text.strip()), sum(confs) / len(confs)))
                    words, text, confs = [], "", []

                for w in para.get("words", []):
                    words.append(w)
                    confs.append(float(w.get("confidence", 0.0)))
                    for sym in w.get("symbols", []):
                        text += sym.get("text", "")
                        brk = ((sym.get("property") or {}).get("detectedBreak") or {}).get("type")
                        if brk in ("SPACE", "SURE_SPACE"):
                            text += " "
                        elif brk in ("EOL_SURE_SPACE", "LINE_BREAK", "HYPHEN"):
                            flush()
                flush()
    return out


def _boxes_as_paddle(boxes) -> list:
    """Detection only (boxes, no text) in the same shape, with empty text."""
    return [[[box, ("", 0.0)] for box in boxes or []]]


def _rapid_as_paddle(result) -> list:
    """RapidOCR's [[box, text, score], ...] (or None) in PaddleOCR's shape,
    [[[box, (text, score)], ...]], so every caller reads one format."""
    return [[[box, (text, float(score))] for box, text, score in result or []]]


def _paddle_device() -> str:
    """Where PaddleOCR runs: the same test it applies itself (tools/infer/utility.check_gpu),
    which falls back to the CPU without a word when the GPU build sees no card."""
    try:
        import paddle

        built_for_gpu = paddle.is_compiled_with_cuda()
        on_cpu = paddle.device.get_device() == "cpu"
    except Exception:  # noqa: BLE001 - a report, never a reason to stop OCR
        return "CPU"
    if not built_for_gpu:
        return "CPU"
    if on_cpu:
        return "CPU (the GPU version is installed but no graphics card is visible: see docker-compose.gpu.yml)"
    return "GPU"


def _child_main(conn, det_limit: int, mkldnn: bool = False, kind: str = "paddle") -> None:
    """The OCR engine's own process: build the engine, then read images from
    `conn` until told to stop. Paddle keeps the memory it allocates for the
    life of the process, so rebuilding the engine in the worker never gave it
    back and a long run grew until an allocation failed; ending this process
    does."""
    try:
        if kind == "rapid":
            from rapidocr_onnxruntime import RapidOCR

            rapid = RapidOCR(det_limit_type="max", rec_model_path=config.OCR_RAPID_REC_MODEL)
            # Find text at OCR_DET_LIMIT, as PaddleOCR does: RapidOCR's "max" mode picks its own
            # limit (2000px for a 1600px tile), so the two engines did different work per image.
            # Detection only; each line is still read from the full-size image.
            # A RapidOCR that moved these internals keeps its own sizing: slower, never broken.
            try:
                from rapidocr_onnxruntime.ch_ppocr_det.utils import DetPreProcess

                det = rapid.text_det
                det.get_preprocess = lambda max_wh: DetPreProcess(det_limit, "max", det.mean, det.std)
            except (ImportError, AttributeError):
                pass

            def read(img):
                return _rapid_as_paddle(rapid(img)[0])

            def detect(img):
                return _boxes_as_paddle(rapid(img, use_cls=False, use_rec=False)[0])

            device = "CPU"
        else:
            from paddleocr import PaddleOCR

            paddle = PaddleOCR(use_angle_cls=True, lang="en", show_log=False, enable_mkldnn=mkldnn,
                               det_limit_side_len=det_limit, det_limit_type="max")

            def read(img):
                return paddle.ocr(img, cls=True)

            def detect(img):
                return _boxes_as_paddle((paddle.ocr(img, det=True, rec=False, cls=False) or [None])[0])

            device = _paddle_device()
    except BaseException as exc:  # noqa: BLE001 - reported to the parent, which decides
        conn.send(("missing" if isinstance(exc, ImportError) else "error", f"{type(exc).__name__}: {exc}"))
        return
    conn.send(("ready", device))
    while True:
        try:
            msg = conn.recv()
        except EOFError:
            return
        if msg is None:
            return
        mode, img = msg
        try:
            conn.send(("ok", detect(img) if mode == "detect" else read(img)))
        except Exception as exc:  # noqa: BLE001
            conn.send(("error", f"{exc}" or type(exc).__name__))


class _ProcessEngine:
    """An OCR engine in a child process, with PaddleOCR's own `ocr` method."""

    START_SECONDS = 600  # the first start may download the models
    CALL_SECONDS = 600

    def __init__(self, det_limit: int, mkldnn: bool = False, kind: str = "paddle"):
        import multiprocessing

        ctx = multiprocessing.get_context("spawn")  # the same on Windows, macOS and Linux
        self._conn, child = ctx.Pipe()
        self._proc = ctx.Process(target=_child_main, args=(child, det_limit, mkldnn, kind), daemon=True,
                                 name="ocr-engine")
        self._proc.start()
        child.close()
        kind, detail = self._reply(self.START_SECONDS, "starting")
        if kind == "missing":
            self.close()
            raise ImportError(detail)
        if kind != "ready":
            self.close()
            raise RuntimeError(detail)
        self.device = detail or "CPU"

    def _reply(self, seconds: float, doing: str):
        try:
            if self._conn.poll(seconds):
                return self._conn.recv()
        except (EOFError, OSError):
            self._proc.join(5)  # its pipe closes a moment before the process has ended
        code = self._proc.exitcode
        self.close()
        if code is None:
            raise RuntimeError(f"the OCR process did not answer within {seconds:.0f}s while {doing}")
        raise RuntimeError(f"the OCR process ended while {doing} (exit code {code}); the usual cause is "
                           "the system running out of memory")

    def ocr(self, img, cls=True, rec=True):
        try:
            self._conn.send(("read" if rec else "detect", img))
        except (OSError, ValueError) as exc:
            self.close()
            raise RuntimeError(f"the OCR process is gone ({exc})") from None
        kind, detail = self._reply(self.CALL_SECONDS, "reading an image")
        if kind != "ok":
            raise RuntimeError(detail)
        return detail

    def rss_mb(self) -> float | None:
        try:
            import psutil

            return psutil.Process(self._proc.pid).memory_info().rss / 2**20
        except Exception:
            return None

    def close(self) -> None:
        try:
            self._conn.send(None)
        except Exception:
            pass
        self._proc.join(5)
        if self._proc.is_alive():
            self._proc.kill()
            self._proc.join(5)
        self._conn.close()


def _guard_memory(kind: str = "paddle") -> None:
    """Before a call: refuse it when the machine is nearly out of memory, and
    recycle (or stop) the engine when this process has grown too large."""
    free = _free_mb()
    if config.OCR_MIN_FREE_MB and free is not None and free < config.OCR_MIN_FREE_MB:
        _free_engine()
        raise OcrError(f"only {free:.0f} MB of memory free (OCR_MIN_FREE_MB={config.OCR_MIN_FREE_MB}); "
                       "OCR skipped so the machine does not run out")
    calls = _calls.get(kind, 0)
    if config.OCR_ENGINE_RECYCLE and calls >= config.OCR_ENGINE_RECYCLE:
        log.info("OCR: restarting %s after %d images to release its memory", _NAME[kind], calls)
        _free_engine(kind)
    # OCR_MAX_RSS_MB caps the ENGINE's process: past it, the process is
    # replaced, which hands every byte it held back to the OS.
    measure = getattr(_engines.get(kind), "rss_mb", None)
    rss = measure() if measure else None
    if config.OCR_MAX_RSS_MB and rss is not None and rss > config.OCR_MAX_RSS_MB:
        log.info("OCR: %s uses %.0f MB (OCR_MAX_RSS_MB=%d); restarting it", _NAME[kind], rss,
                 config.OCR_MAX_RSS_MB)
        _free_engine(kind)


def _get_engine(kind: str = "paddle"):
    if kind in _engines or kind in _unavailable:
        return _engines.get(kind)
    if not config.OCR_ENABLED:
        _unavailable.add(kind)
        return None
    try:
        import importlib.util

        # Checked without importing: importing Paddle here would put it in the
        # worker's own memory, which is what the separate process avoids.
        if importlib.util.find_spec(_PACKAGE[kind]) is None:
            raise ImportError(f"No module named '{_PACKAGE[kind]}'")
        if kind == "rapid" and not os.path.isfile(config.OCR_RAPID_REC_MODEL):
            raise ImportError(f"RapidOCR's English model is missing at {config.OCR_RAPID_REC_MODEL} "
                              "(OCR_RAPID_REC_MODEL); without it words run together")
        # The first start downloads ~15 MB of models to ~/.paddleocr (the
        # Dockerfile pre-warms them). det_limit_side_len: PaddleOCR shrinks
        # anything larger to 960px by default, which throws away the tile's
        # resolution; small crops are not enlarged ("max").
        _engines[kind] = _ProcessEngine(config.OCR_DET_LIMIT, _mkldnn and kind == "paddle", kind)
        log.info("OCR: %s started on %s", _NAME[kind], _engines[kind].device)
    except (ImportError, ModuleNotFoundError) as exc:
        # Permanent: the package genuinely isn't installed. Latch it, so every
        # page doesn't retry an import that cannot start working.
        #
        # Name the consequence, not just the cause: without OCR a scanned or
        # flattened sheet yields no text at all — no page content to chunk, and
        # an empty title-block region, so the sheet ends up unclassified.
        missing_model = kind == "rapid" and "model is missing" in str(exc)
        log.warning(
            "%s %s, OCR disabled for it (%s) — scanned pages will return no text and no sheet number. Fix: %s",
            _NAME[kind], "cannot start" if missing_model else "not installed", exc,
            "download the model into workers/models (see README), and leave OCR_RAPID_REC_MODEL unset "
            "or give it a FULL path" if missing_model else "pip install -r requirements.txt",
        )
        _unavailable.add(kind)
    except Exception as exc:
        # Usually the model download dropping partway. Transient, so do NOT
        # latch: a blip during one page must not leave the whole worker without
        # OCR until it is restarted. The next page tries again.
        log.warning(
            "%s could not start (%s) — skipping OCR for this page and retrying on the next. "
            "If it repeats with PaddleOCR, pre-download the models: "
            "python -c \"from paddleocr import PaddleOCR; PaddleOCR(lang='en')\"",
            _NAME[kind], exc,
        )
    return _engines.get(kind)


def _predict(img, kind: str = "paddle", detect: bool = False):
    """engine.ocr(img), serialised and memory-guarded, with one recovery: on a
    failure the engine is released and rebuilt and the image retried at
    FALLBACK_LIMIT (scaled back, so the caller sees pixel coordinates of the
    image it passed). A failure that looks like memory running out is NOT
    retried — OCR stops in this worker instead (`_halt`). Raises OcrError when
    nothing could be read — never an empty reading, since "could not read" and
    "nothing there" must stay tellable apart."""
    global _memory_strikes, _mkldnn
    import cv2

    with _lock:
        if _halted:
            raise OcrError(_halted)
        _guard_memory(kind)
        engine = _get_engine(kind)
        if engine is None:
            return None
        failure = None
        try:
            result = engine.ocr(img, cls=False, rec=False) if detect else engine.ocr(img, cls=True)
            _calls[kind] = _calls.get(kind, 0) + 1
            _memory_strikes = 0
            return result
        except Exception as exc:
            # Only the message leaves this block: the exception's traceback
            # holds the failed engine's frames, which must be freed with it.
            failure = f"{exc}" or type(exc).__name__
        del engine
        _free_engine(kind)
        if _mkldnn and kind == "paddle":
            _mkldnn = False
            log.warning("OCR: the Intel speed-up (OCR_MKLDNN) is turned off for the rest of this worker "
                        "after the engine failed with \"%s\"; OCR carries on without it", failure)
        if _looks_like_memory(failure):
            # Not retried now: the engine's process is gone with its memory,
            # and the NEXT image starts a fresh one. Only a run of these stops OCR.
            _memory_strikes += 1
            message = (f"the OCR engine failed on a {img.shape[1]}x{img.shape[0]} image with \"{failure}\", "
                       "which is how it reports running out of memory")
            if _memory_strikes >= MEMORY_STRIKES:
                _halt(f"{message}, {_memory_strikes} times in a row on a fresh engine each time")
                raise OcrError(_halted)
            log.warning("%s (%s); its process was ended, the next image starts a fresh one",
                        message, _memory_report())
            raise OcrError(message)
        log.warning("OCR engine failed on a %dx%d image (%s); rebuilding it and retrying at %dpx",
                    img.shape[1], img.shape[0], failure, FALLBACK_LIMIT)
        engine = _get_engine(kind)
        if engine is None:
            raise OcrError(f"{failure} (and the engine could not be restarted)")
        scale = min(1.0, FALLBACK_LIMIT / max(img.shape[:2]))
        small = img if scale == 1.0 else cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        second = None
        try:
            result = engine.ocr(small, cls=False, rec=False) if detect else engine.ocr(small, cls=True)
            _calls[kind] = _calls.get(kind, 0) + 1
        except Exception as exc:
            second = f"{exc}" or type(exc).__name__
        _memory_strikes = 0 if second is None else _memory_strikes
        if second is not None:
            del engine
            _free_engine(kind)
            if _looks_like_memory(second):
                _memory_strikes += 1
                if _memory_strikes >= MEMORY_STRIKES:
                    _halt(f"the OCR engine failed twice, the second time with \"{second}\"")
                    raise OcrError(_halted)
            raise OcrError(second)
        if scale == 1.0:
            return result
        return [[[[[x / scale, y / scale] for x, y in item[0]], *item[1:]] for item in block or []]
                for block in result or []]


def image_boxes(pix, pad_to: int | None = None, stage: str = "upload") -> list[list]:
    """Where the engine finds text in a Pixmap, without reading it: the four
    corner points of each box, in pixels. Much cheaper than `image_lines` on a
    page full of text, since nothing is recognised."""
    if not available(stage):
        return []
    return [item[0] for block in _predict(_as_image(pix, pad_to), _local(stage), detect=True) or []
            for item in block or []]


def _as_image(pix, pad_to: int | None):
    """A Pixmap as the BGR array the engines expect, padded to `pad_to` (see image_lines)."""
    import numpy as np

    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 3:
        img = img[:, :, ::-1]  # RGB -> BGR, what PaddleOCR's cv2 pipeline expects
    if pad_to and (img.shape[0] < pad_to or img.shape[1] < pad_to):
        padded = np.full((max(pad_to, img.shape[0]), max(pad_to, img.shape[1]), img.shape[2]), 255, dtype=np.uint8)
        padded[: img.shape[0], : img.shape[1]] = img
        img = padded
    return np.ascontiguousarray(img)


def ocr_png_bytes(png: bytes, stage: str = "upload") -> str:
    if not available(stage):
        return ""
    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return ""
    result = _predict(img, _local(stage))
    lines: list[str] = []
    for block in result or []:
        for item in block or []:
            # item = [box, (text, confidence)]
            if len(item) >= 2 and item[1]:
                lines.append(zeros_for_os(str(item[1][0])))
    return "\n".join(lines)


# OCR reads a zero drawn as strokes as the letter O. Victaulic's structural sheets
# printed "SO.1" twenty times for S0.1 (so no reference reached the footing
# schedule's sheet), "1O psf", "3OOO psi" and "IBC 17O4". Two narrow shapes only:
# a discipline prefix before ".digit", and an O inside a run that starts with digits.
_SHEET_O = re.compile(r"\b(FP|FA|FS|IT|AV|A|C|E|F|G|H|I|L|M|P|S|T|X)O(?=\.\d)")
_NUMBER_O = re.compile(r"(?<![A-Za-z0-9.])\d+[O\d]*O[O\d]*(?![A-Za-z0-9])")


def zeros_for_os(text: str) -> str:
    """`text` with an O OCR read where a zero is printed put back. Pure."""
    text = _SHEET_O.sub(r"\g<1>0", text)
    return _NUMBER_O.sub(lambda m: m.group(0).replace("O", "0"), text)


def available(stage: str = "upload") -> bool:
    """Whether OCR can run for this stage (loads its engine on first call).
    False when the stage's engine is "off", and once OCR has been stopped in
    this worker (`halted`) — unless the stage reads pages with Google."""
    if google_ready(stage):
        return True
    kind = _local(stage)
    with _lock:
        return kind != "off" and _halted is None and _get_engine(kind) is not None


def image_lines(pix, pad_to: int | None = None, stage: str = "upload") -> list[tuple[list, str, float]]:
    """Every line the stage's OCR engine finds in a fitz Pixmap (RGB, no alpha), as
    (four corner points in pixels, text, confidence). Raises OcrError when
    the engine cannot read it.

    `pad_to` pads a smaller image with white on the right and bottom to that
    square, so every tile reaches the detector at ONE size: Paddle keeps work
    buffers per input shape, and the edge tiles of every page were each a new
    shape. Coordinates are unchanged, since the padding is after the image."""
    if not available(stage):
        return []
    out = []
    for block in _predict(_as_image(pix, pad_to), _local(stage)) or []:
        for item in block or []:
            if len(item) >= 2 and item[1]:
                out.append((item[0], zeros_for_os(str(item[1][0])), float(item[1][1])))
    return out
