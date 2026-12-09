"""Worker configuration. Loads the repo-root .env, then reads process env."""

import os
from pathlib import Path

from dotenv import load_dotenv

import storage_config

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
load_dotenv()  # also allow a workers-local .env to override

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/cdip")
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
# Object storage. STORAGE_BACKEND=local|spaces picks between two sets of
# credentials that both live in the env file, so moving this deployment
# between the office server's own disk and DigitalOcean Spaces is one word.
# The rule is shared with the API (apps/api/src/storageConfig.ts) through
# packages/shared/fixtures/storage-backend.json: the API writes the uploaded
# PDF and this worker reads it back, so the two must resolve the same way.
_STORAGE = storage_config.resolve(os.environ)

STORAGE_BACKEND = _STORAGE.backend
SPACES_KEY = _STORAGE.key
SPACES_SECRET = _STORAGE.secret
# Region endpoint WITHOUT the bucket name (https://blr1.digitaloceanspaces.com
# for DO Spaces, http://localhost:9000 for MinIO).
SPACES_ENDPOINT = _STORAGE.endpoint
SPACES_BUCKET = _STORAGE.bucket
SPACES_REGION = _STORAGE.region
# Optional canned ACL for objects the worker writes (page images/thumbs/text).
# Leave unset to keep them private (served via presigned URLs); set to
# "public-read" only to deliberately expose them (matches the API's SPACES_ACL).
SPACES_ACL = os.environ.get("SPACES_ACL") or None


def _flag(name: str, default: str = "true") -> bool:
    return os.environ.get(name, default).strip().lower() not in ("false", "0", "no", "off")


# Pipeline stage switches — test the chat (embedding→retrieval) and summary
# flows independently, e.g. turn embeddings off while the embedding provider's
# free tier is rate-limited and still exercise summaries.
EMBEDDINGS_ENABLED = _flag("EMBEDDINGS_ENABLED")
SUMMARIES_ENABLED = _flag("SUMMARIES_ENABLED")

# Describe each page's GEOMETRY with a vision model (workers/src/vlm.py) and
# store it as a kind="description" chunk. OFF by default because it is the one
# stage that costs a model call per page whether or not anything asks for it —
# and because what it buys is measurable rather than assumed: run
# benchmarks/drawing_eval.mjs before and after. Descriptions are the model's
# words about the drawing, never a quotation from it, which is why they are a
# separate chunk kind all the way through to the prompt.
VLM_ENABLED = _flag("VLM_ENABLED", "false")

# Place each schedule mark (C-6, SR-8, PC1, HSS8X8X1/4) at the grid crossing it
# is PRINTED at, from the PDF's own positions (workers/src/gridmarks.py), and
# store it as a kind="gridmarks" chunk. ON by default: no model call, well
# under a second a page, and on the client's S2.105 it placed marks correctly
# where the vision crop pass got about 7 of 19. Turn it OFF when measuring the
# vision pass with benchmarks/drawing_eval.mjs — the eval's truth is derived
# from the same geometry, so this chunk would answer the questions for it.
GRID_MARKS_ENABLED = _flag("GRID_MARKS_ENABLED")

# Rendering: 2x zoom ≈ 144 dpi page PNGs; thumbnails resized to this width.
PAGE_RENDER_ZOOM = float(os.environ.get("PAGE_RENDER_ZOOM", "2"))
THUMB_WIDTH = int(os.environ.get("THUMB_WIDTH", "200"))

# FR-7: OCR pages with no text layer. Disable to run without PaddleOCR installed.
OCR_ENABLED = os.environ.get("OCR_ENABLED", "true").lower() != "false"


def _ocr_engine(name: str, default: str) -> str:
    value = (os.environ.get(name) or "").strip().lower() or default
    if value not in ("paddle", "rapid", "google", "off"):
        raise ValueError(f"{name}={value!r}: use paddle, rapid, google or off")
    return value


# Which OCR engine reads, per stage: paddle (PaddleOCR) | rapid (RapidOCR, the
# same PP-OCR models on ONNX Runtime) | off. UPLOAD = processing a document and
# reading its title blocks; RFI = the RFI scan, reviews and grid labels drawn as
# lines. A page skipped at upload (off) is left unread, so the next RFI scan
# reads it. Each falls back to OCR_ENGINE; OCR_ENABLED=false still turns all off.
# rapid by default: at 6-8pt PaddleOCR's English models run words together
# ("RTU-3 80 MBH" -> "RTU-380MBH"), RapidOCR with its English model does not
# (tests/test_ocr_engine.py reads the same lines through both).
OCR_ENGINE = _ocr_engine("OCR_ENGINE", "rapid")
OCR_ENGINE_UPLOAD = _ocr_engine("OCR_ENGINE_UPLOAD", OCR_ENGINE)
OCR_ENGINE_RFI = _ocr_engine("OCR_ENGINE_RFI", OCR_ENGINE)
# google = Google Cloud Vision, a paid service (first 1,000 pages a month free,
# then about $1.50 per 1,000). It reads each PAGE in one call; small images
# (title blocks, grid labels) stay on RapidOCR. The page picture is SENT TO
# GOOGLE, so it is off unless chosen, and without this key the stage falls back
# to RapidOCR.
GOOGLE_VISION_API_KEY = os.environ.get("GOOGLE_VISION_API_KEY", "").strip()
# RapidOCR's English recognition model. The model bundled with RapidOCR is the
# Chinese+English one, which drops the spaces between words at CAD text sizes
# ("RTU-3 80 MBH" read as "RTU-380MBH"), so RapidOCR does not run without this.
# The worker image downloads it; a native install fetches it once (README).
OCR_RAPID_REC_MODEL = os.environ.get("OCR_RAPID_REC_MODEL") or str(
    Path(__file__).resolve().parents[1] / "models" / "en_PP-OCRv3_rec_infer.onnx")
# page_ocr.py: also read pages whose words are DRAWN (CAD SHX fonts exported
# as strokes) — few text-layer words over a lot of linework — and pages with a
# large pasted picture. A page OCRs in ~40s of CPU, so this is bounded per scan.
OCR_SHAPE_TEXT = os.environ.get("OCR_SHAPE_TEXT", "true").lower() != "false"
OCR_SHAPE_TEXT_MAX_WORDS = int(os.environ.get("OCR_SHAPE_TEXT_MAX_WORDS", "400"))
OCR_SHAPE_TEXT_MIN_DRAWINGS = int(os.environ.get("OCR_SHAPE_TEXT_MIN_DRAWINGS", "2000"))
OCR_MAX_PAGES_PER_SCAN = int(os.environ.get("OCR_MAX_PAGES_PER_SCAN", "60"))
# Longest side (px) the OCR detector works at. 1600 keeps a page_ocr tile at
# the resolution it was rendered at; a worker short of memory can lower it
# (960 is PaddleOCR's own default). A tile the engine fails on is retried
# once at FALLBACK size regardless.
OCR_DET_LIMIT = int(os.environ.get("OCR_DET_LIMIT", "1600"))
# Memory guards for OCR (ocr.py). A long OCR run grows the worker's memory,
# and one ran a laptop's Docker VM out of memory and took Docker and the
# terminal down with it. Before every OCR call: under OCR_MIN_FREE_MB of free
# memory on the machine the call is refused (the page is left for later); the
# engine runs in its own process (ocr._ProcessEngine), restarted every
# OCR_ENGINE_RECYCLE images and whenever that process grows past
# OCR_MAX_RSS_MB — ending a process is the only way Paddle gives memory back.
# 0 turns a guard off.
OCR_MIN_FREE_MB = int(os.environ.get("OCR_MIN_FREE_MB", "1024"))
OCR_MAX_RSS_MB = int(os.environ.get("OCR_MAX_RSS_MB", "4096"))
OCR_ENGINE_RECYCLE = int(os.environ.get("OCR_ENGINE_RECYCLE", "100"))
# Intel's CPU speed-up (MKL-DNN / oneDNN) for OCR: roughly 2-3x faster on a
# modern Intel or AMD CPU. Off by default because it was the suspect in the
# "could not create a primitive" failures on a small laptop; the engine now
# runs in its own process, and the first failure turns it off for the rest
# of the worker's life (ocr._predict), so a server can safely try it.
OCR_MKLDNN = os.environ.get("OCR_MKLDNN", "false").lower() == "true"

# FR-8: lift schedules out of the page as whole tables instead of letting the
# block extractor shred them. Detection is a heuristic (workers/src/tables.py);
# turn it off if a particular sheet set trips it more than it helps.
TABLE_EXTRACTION_ENABLED = (
    os.environ.get("TABLE_EXTRACTION_ENABLED", "true").lower() != "false"
)
# Above this, the page's "tables" are its drawing border and grid lines being
# read as a grid, so the whole page's detection is discarded.
MAX_TABLES_PER_PAGE = int(os.environ.get("MAX_TABLES_PER_PAGE", "12"))

# Seconds a single page's table detection may take before the rest of THAT
# DOCUMENT gives up on it.
#
# `find_tables()` scans ruled lines for intersections, and a structural drawing
# is mostly ruled lines: measured on a real IFC set it took 32 SECONDS per page
# (one page 150s), against 0.1-0.8s on ordinary sheets. Ingest ran 4.8x slower
# with detection on — 1.9 pages/min versus 9.1 — to find 8 tables in 5 pages.
#
# A budget rather than a page-complexity threshold because complexity did not
# predict the cost: a synthetic page with 5,500 vector paths detected in 0.8s,
# so any path-count cutoff would be a guess. One slow page per document is the
# most this can now cost, instead of every page.
TABLE_DETECTION_BUDGET_SECONDS = float(
    os.environ.get("TABLE_DETECTION_BUDGET_SECONDS", "5")
)


# --- Parallelism ---------------------------------------------------------
#
# How many jobs one worker process runs at once, per queue. Ten people
# uploading at the same time should not queue behind each other, so these
# default above 1 — but they are not free, and each queue has a different
# reason to be capped:
#
#   process-document  memory. Each job holds one PDF plus the page it is
#                     rendering; PyMuPDF releases the GIL during rendering and
#                     the rest is network I/O, so threads really do overlap.
#                     Budget ~250-400 MB per concurrent job.
#   scrape-region     provider rate limits. A project's unresolved pages are
#                     batched into a few calls (SHEET_BATCH_SIZE), so this
#                     multiplies the request rate per PROJECT, not per page.
#   summarize-portion provider rate limits + spend. Sonnet, and every job is
#                     something a user is waiting on.
#   summarize-project rollups only, cheap, and one per project — 1 is plenty.
#
# WORKER_CONCURRENCY sets them all; the per-queue variables override it.
def _int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


WORKER_CONCURRENCY = _int("WORKER_CONCURRENCY", 4)
PROCESS_CONCURRENCY = _int("PROCESS_CONCURRENCY", WORKER_CONCURRENCY)

# Pages rendered at once WITHIN one document. A page is independent work, and
# a 400-page set processed serially leaves the CPU idle during every upload and
# the network idle during every render — concurrency across documents does
# nothing for a single large PDF.
#
# The number that actually matters for memory is the PRODUCT:
#
#     PROCESS_CONCURRENCY x PAGE_CONCURRENCY = pages in flight at once
#
# Each in-flight page holds a full-resolution pixmap — an ISO A1 sheet at
# PAGE_RENDER_ZOOM=2 is ~18 megapixels, a few hundred MB with its encode
# buffer. At the defaults that is 16 pages, so budget accordingly (or lower
# one of the two on a small worker).
PAGE_CONCURRENCY = _int("PAGE_CONCURRENCY", 4)
# Each of those pages in its OWN process, so the CPU work (rendering, encoding,
# table finding) really runs side by side: as threads they took turns on Python's
# one lock and a document took the SUM of its pages' CPU time. ~150 MB more per
# page in flight. Off (threads) whenever the upload reads pages with a LOCAL OCR
# engine, which would otherwise load its models once per process.
PAGE_PROCESSES = os.environ.get("PAGE_PROCESSES", "true").lower() != "false"
SCRAPE_CONCURRENCY = _int("SCRAPE_CONCURRENCY", WORKER_CONCURRENCY)
SUMMARIZE_PORTION_CONCURRENCY = _int("SUMMARIZE_PORTION_CONCURRENCY", WORKER_CONCURRENCY)
SUMMARIZE_PROJECT_CONCURRENCY = _int("SUMMARIZE_PROJECT_CONCURRENCY", 1)
# One scan per project is enforced by the API; this bounds scans across
# projects. A scan is a few SQL reads plus a handful of batched wording calls,
# so one at a time keeps it off the provider's rate limit without making anyone
# wait long.
RFI_SCAN_CONCURRENCY = _int("RFI_SCAN_CONCURRENCY", 1)
# Targeted RFI reviews at once. Each sends several images and three reasoning
# calls, so this is bounded by provider rate limits and spend, not by CPU.
RFI_REVIEW_CONCURRENCY = _int("RFI_REVIEW_CONCURRENCY", 2)
# Marked-up RFI packages rendered at once. Each opens the original PDFs its
# RFIs point at (one page at a time) and writes one PDF; 2 keeps a burst of
# "download" clicks from starving document processing.
RFI_PACKAGE_CONCURRENCY = _int("RFI_PACKAGE_CONCURRENCY", 2)
# Full AI scans at once (plan or run). A run already spreads its own tiles over
# FULL_SCAN_CALL_CONCURRENCY calls, so one scan at a time keeps a 500-page set
# from taking the whole provider rate limit; raise it for many small projects.
RFI_FULL_SCAN_CONCURRENCY = _int("RFI_FULL_SCAN_CONCURRENCY", 1)

# Postgres connections held by this process. Every db helper borrows one for
# the length of a single statement, so the pool has to cover the threads that
# might hold one at the same moment — which, with per-page parallelism, is the
# document workers TIMES their page threads, not just the job count. Sized too
# small, parallelism turns into pool-timeout errors rather than speed.
# Postgres defaults to max_connections 100 across ALL clients — keep
# replicas x DB_POOL_SIZE well under it.
DB_POOL_SIZE = _int(
    "DB_POOL_SIZE", max(4, PROCESS_CONCURRENCY * PAGE_CONCURRENCY, WORKER_CONCURRENCY * 2)
)

# Threads boto3 uses to fetch ONE file. Downloads are not a single stream:
# `download_file` runs a transfer manager that pulls 8 MB parts in parallel, so
# one 215 MB PDF can occupy this many connections by itself. Set explicitly
# rather than inherited, because the pool below is sized from it and a library
# default that moves would silently undersize the pool again.
SPACES_DOWNLOAD_CONCURRENCY = _int("SPACES_DOWNLOAD_CONCURRENCY", 10)

# How long BullMQ considers a job's lock valid, in milliseconds.
#
# The library default is 30 SECONDS, renewed from the asyncio event loop every
# lockDuration/2. Documents here run for minutes — a 148-page set took 29 —
# so a single missed renewal window marks the job stalled and hands it to
# another slot while the first is still working. That is not theoretical: a
# real run had job 565 delivered twice and two executions of the same document
# interleaving their page counters, doubling the uploads on the slowest link in
# the system.
#
# Ten minutes gives the renewal timer a wide margin. The cost of a longer lock
# is that a genuinely dead worker's job waits this long before another picks it
# up, which is the right trade when a job takes half an hour.
WORKER_LOCK_DURATION_MS = _int("WORKER_LOCK_DURATION_MS", 600_000)

# HTTPS connections botocore keeps open to Spaces.
#
# Overflow is not an error — urllib3 DISCARDS the connection coming back to a
# full pool and logs "Connection pool is full" — so it shows up as a slow
# upload rather than a failure: the next request pays a fresh TCP and TLS
# handshake to a region that may be a continent away.
#
# The demand is the sum of BOTH queues that touch storage, because they run at
# the same time:
#
#   process-document  PROCESS_CONCURRENCY documents, each either downloading
#                     (SPACES_DOWNLOAD_CONCURRENCY connections) or extracting
#                     (PAGE_CONCURRENCY page threads, 3 uploads per page)
#   scrape-region     SCRAPE_CONCURRENCY jobs, each downloading a PDF
#
# The first version of this counted only the page threads and landed back on
# the floor of 10 for a worker running PROCESS_CONCURRENCY=2 — which is exactly
# the configuration whose logs showed the pool exhausted, because a single
# download wanted all ten on its own.
#
# Lower SPACES_DOWNLOAD_CONCURRENCY if the resulting pool is larger than the
# deployment wants; on a bandwidth-limited link parallel parts buy little.
SPACES_POOL_SIZE = _int(
    "SPACES_POOL_SIZE",
    max(
        10,
        PROCESS_CONCURRENCY * max(PAGE_CONCURRENCY, SPACES_DOWNLOAD_CONCURRENCY)
        + SCRAPE_CONCURRENCY * SPACES_DOWNLOAD_CONCURRENCY,
    ),
)
