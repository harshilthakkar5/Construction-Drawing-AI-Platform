# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

Phases 1–5 done: project CRUD, direct-to-storage resumable multipart upload, worker pipeline
(per-page text/PNG/thumb + OCR fallback + status flow + resume), virtual page manifest, lazy
combined react-pdf viewer, portion detection (rule classifier + Haiku fallback), hybrid
chunking with bbox metadata, embeddings → Qdrant (payload-partitioned by project,
payloads refreshed after portion rebuilds), RAG chat with chunk-ID citations mapped to
document/page/bbox, portion filter, Redis retrieval cache, FR-23 persistence, and hierarchical
summaries (page → section → portion → project; page level is incremental and can use the
provider's batch API via SUMMARY_USE_BATCH=true; every item cites chunk IDs with the
jump page derived server-side from the first cited chunk).

Phase 6 (current): discipline detection is region-driven and summaries are user-approved. The
user drags ONE box over the title block per project (`sheet_regions`); the `scrape-region` job
applies it to every page (`workers/src/region.py`, rotation-aware, ported from the standalone
scraper in docs/reference/), stores `pages.sheetRegionText`, and only that string goes to Haiku
for the sheet number. Portions are stable rows UPSERTed on `(projectId, discipline)`, so a
re-scrape keeps portion IDs — and the summaries and chunk links hanging off them. Nothing is
summarized automatically: each discipline has a "Generate summary" button (`summarize-portion`
job), the project rollup is its own button, and a re-scrape that moves pages marks the affected
summaries `stale` instead of deleting them. Full spec:
docs/region-based-classification.md.

RFIs: a log, deterministic project checks, and the targeted review (RFI-A) against the 16 original
questions are built — see "Targeted RFI review" below and README "RFI status" for the canonical
table. Review ACCURACY is not measured (all review tests use stub models); whole-project review
(RFI-B) is not built. The FULL AI SCAN (docs/rfi-full-scan.md, `RFI_FULL_SCAN=off|beta|on`,
default beta) is built: it shows the AI every pair of sheets that should agree, area by area —
see "Full AI scan" below. Its accuracy is not measured either.
`RFI_DIAGNOSTICS=on` (worker, off by default; docs/rfi-diagnostics.md, `workers/src/diagnostics.py`)
exports one folder per full scan or targeted review — the exact request each call handed the SDK
(hooked in `llm.py`, batch entries included), every image byte for byte, evidence, page mapping,
`postprocess.jsonl` decisions and the final findings + package — zipped to
`objectKeys.rfiDiagnostics` and downloaded via `GET /rfis/diagnostics/:kind/:runId`. It scrubs keys,
signed URLs and thinking text, and every recorder failure is swallowed: an export must never break a run.

Phase 5 additions: FR-19 bbox highlighting (pages store pdfWidth/pdfHeight; chat sources carry
bbox+dims; summary items resolve via GET /projects/:id/chunks/:chunkId/location; overlay in
CombinedViewer scales bbox percentages); auth + RBAC (scrypt passwords in users, Redis
sessions, Project.ownerId + project_members owner/member; requireAuth on everything below
/health + /auth, requireProjectMember on /projects/:projectId; media GETs accept ?token=;
legacy ownerless projects open to any authenticated user); upload validation (%PDF magic,
filename sanitization, 2 GiB cap) + malware-scan hook (MALWARE_SCAN_URL, fails closed);
document revisions FR-4 (POST documents with replacesDocumentId → previousVersionId chain; on
completion the worker supersedes the old doc — excluded from manifest/numbering/summaries via
supersededAt filters, Qdrant points deleted — and reuses embeddings for unchanged chunks via
chunks.textHash + Qdrant vector fetch; reuse must run BEFORE old-point deletion); prompt
caching (cache_control on chat system prompt + retrieved-chunk block in apps/api/src/llm.ts
and on the summarizer system prompt in workers/src/summarize.py); Redis summaries cache
(cache:summaries:{projectId}, API reads / worker invalidates — key format duplicated in
apps/api/src/routes/summaries.ts ↔ workers/src/cache.py); OpenTelemetry metrics (API
Prometheus endpoint :9464 — HTTP/Qdrant/chat latency, queue depths; worker :9465 — job
durations; monitoring/ has Prometheus + provisioned Grafana dashboard, both in docker
compose); README covers DO App Platform/DOKS deployment. Worker logs every pipeline stage
(1/6 download … 6/6 finalize, LOG_LEVEL env, workers/src/logutil.py); DELETE /projects/:id
purges all stores — Postgres cascade + Spaces prefix + Qdrant points + Redis caches
(apps/api/src/cleanup.ts, each stage logged, failures non-blocking).

Chat and embedding need `ANTHROPIC_API_KEY` and the active embedding provider's key
(`VOYAGE_API_KEY`/`COHERE_API_KEY`/`GEMINI_API_KEY`); without them the worker skips
embedding (chunks wait with NULL embeddingId) and the chat endpoint returns 503. For offline
E2E, both APIs can be pointed at a stub via `ANTHROPIC_BASE_URL` and the embedding
provider's `{VOYAGE,COHERE,GEMINI}_BASE_URL`.

Common commands (see README.md for full setup, including the two `.env` copies and the Python
worker venv):

- `docker compose up -d` — local Postgres, Redis, Qdrant, MinIO (+ bucket init)
- `npm install` — all workspaces; also builds `packages/shared`
- `npm run prisma:migrate` / `npm run prisma:generate` — migrations / client (workspace `@cdip/api`)
- `npm run dev:api` (port 4000, `/health` checks Postgres/Redis/Qdrant) and `npm run dev:web` (port 3000).
  `@cdip/shared` runs from its BUILT `dist/` (gitignored), so both apps rebuild it in `predev` (and
  the api in `pretest`) — starting from inside `apps/api` used to run a stale build and crash on
  the first new export (`does not provide an export named 'SUMMARY_DETAILS'`)
- `npm run typecheck` / `npm run build` / `npm test` — all TS workspaces (tests: vitest in `apps/api`)
- Single test file: `npx vitest run src/manifest.test.ts` from `apps/api`
- Workers: `cd workers && python src/worker.py` (consumes process-document, scrape-region,
  summarize-portion, summarize-project, rfi-scan, rfi-review, rfi-package and rfi-full-scan; deps in `requirements.txt`;
  PaddleOCR is optional locally — the OCR wrapper degrades gracefully if it isn't installed, as
  does the Haiku classifier fallback when `ANTHROPIC_API_KEY` is unset)
- Python tests: `cd workers && python -m pytest tests/ -q` (dev deps in `requirements-dev.txt`)
  — `benchmarks/rfi_eval.py … --code-only` scores only what a code check made (a run whose AI calls
  went to a stand-in: point `ANTHROPIC_BASE_URL` / `VOYAGE_BASE_URL` at a local stub and set the keys
  to dummies — the env files never override a variable already set)
  — `RFI_REVIEW_TEST_PDF` (the S2.105/A3.01 set) with `RFI_TEST_DATABASE_URL` runs the targeted review end to end
  — set `RFI_TEST_DATABASE_URL` to a MIGRATED database to also run the rfi-scan job against real
  SQL (`tests/test_rfi_scan.py`); without it those tests skip

Key invariant: the combined-numbering rule (documents ordered by `createdAt` then `id`, pages
1..N within each) is implemented twice — `apps/api/src/manifest.ts` and the recompute SQL in
`workers/src/db.py` (mirrored as a pure function in `workers/src/numbering.py`). Both sides read
ONE golden fixture, `packages/shared/fixtures/combined-numbering.json`, so changing the rule in
either language fails the other's tests. `numbering.verify_against_db` checks the SQL's actual
output against the rule when a database is available.

Object keys and queue contracts are no longer hand-synced: `workers/src/generated.py` is emitted
from `packages/shared/src/index.ts` by `packages/shared/codegen.mjs` (`npm run codegen`), and a
vitest test fails if the checked-in copy is stale. Adding a field to a job interface without
declaring it in `JOB_FIELDS` is a TypeScript compile error naming the missing field. The citation format is another
cross-cutting contract: the model is told to emit `[chunk:<uuid>]` (apps/api/src/answer.ts) and
`apps/api/src/citations.ts` (unit-tested) parses/renumbers it. That parser must tolerate the
shapes the model actually emits, not just the documented one: asked to cite two chunks for one
claim it writes `[chunk:a, chunk:b]`, which an `\[chunk:<id>\]` pattern matches NEITHER half of
— so both raw UUIDs rendered in the chat bubble. It now matches the bracket GROUP and pulls the
ids out of it, and a final sweep deletes any `chunk:<uuid>` still standing: a reader must never
see a UUID, whatever shape the model invents. Or a PART of one: an answer that hit the output cap
mid-citation ended "[chunk:8eb7546e-eb96-", which neither pattern matches (both want a whole id),
so `PARTIAL_CITATION_RE` sweeps fragments last. The cap was hit because the chat transport sent
NO thinking field — the Sonnet 5 trap the worker had already paid for, repeated in the API: an
omitted field is adaptive reasoning on Sonnet 5 and the TOP level on Gemini 3, spent from the
same 1024 tokens as the answer. `CHAT_THINKING` (default `off`, always sent, a refused setting
walks a ladder and is latched per model) and `CHAT_MAX_TOKENS` (default 2048) fix the cause;
`Completion.truncated` means an answer that still stops at the cap ends with a note saying so,
rather than reading as the model's whole account. The summary provider/model
defaults are duplicated across the process boundary too — `workers/src/summarize.py` runs the
summaries, `apps/api/src/llm.ts` resolves the same env vars only to quote what they will cost
(`summaryEstimate.ts`), so a drift shows a user one model's price for another model's work.
The embedding provider is the sharpest of these duplications — `workers/src/embedllm.py`
embeds the documents and `apps/api/src/embedding.ts` embeds the question they are searched
with, off the same env vars. A drift there does not degrade retrieval, it destroys it: a
cosine distance between two embedding spaces is noise, and nothing raises.

The API rate-limits six tiers (flood/general/auth/register/chat/summary, all Redis-backed and
env-tunable — see README). The auth tier sits on the anonymous POSTs only (login, register,
password reset): on the whole `/auth` router an expired session's 401 from `GET /auth/me` counted as a
failed sign-in, and the mount had been commented out — under a test that only checked the text was in
the file. Register also counts successes (`RATE_LIMIT_REGISTER_PER_HOUR`), since sign-up is open.
`/queues` (every project's jobs) answers only accounts in `ADMIN_EMAILS`; empty means nobody. A finished
upload is measured (`objectSize`) against the 2 GiB cap, since part URLs carry no size. Buttons that start
paid work CLAIM their row in one conditional update before queueing (summarize, re-read sheets), or a
double-click starts two runs (`routes/doubleClick.db.test.ts`). Pure API tests need no env:
`vitest.config.ts` loads `src/testEnv.ts` placeholders and can fork HTTP workers with `API_CLUSTER_WORKERS`, default 1.
`benchmarks/` holds the two things that had never been measured: worker pages/minute + peak RSS,
and API throughput/p95.

No lint config yet.

## What we are building

A web application that manages construction projects, ingests very large sets of construction
drawing PDFs (100 MB – 1 GB+ combined, 1000+ pages), and provides AI-powered hierarchical
summaries plus a project-scoped RAG chat assistant. Every AI statement must be traceable to the
exact PDF document, page, and bounding box, verifiable with one click.

## Core architectural principle

The AI NEVER chats directly with raw PDFs. PDFs are the source of truth for viewing/verification
only. The AI operates on a derived knowledge base: extracted text → markdown → chunks →
embeddings → summaries.

ONE bounded exception: a targeted RFI review (and the opt-in vision pass, `VLM_ENABLED`) RENDERS
pages of the original PDF as images for the model, because a coordination problem is often a
picture and never a word. Only pages a person approved in the review's plan, with annotations
stripped (`grid.without_markup`), never from a document excluded from RFI analysis, and every
picture stored so the report shows what the model saw. Chat and summaries stay text-only.

## Tech stack (fixed — do not substitute)

- Frontend: React + TypeScript, TanStack Query, Zustand, Tailwind CSS v4, shadcn/ui (Radix +
  class-variance-authority; components live in `apps/web/src/components/ui`, imported via the
  `@/` alias)
- PDF rendering: PDF.js / react-pdf (programmatic page jump + region highlight)
- Backend API: Node.js (Express), REST
- Processing workers: Python (PyMuPDF, pdfplumber, PaddleOCR, OpenCV)
- Database: PostgreSQL + Prisma ORM
- Vector DB: Qdrant (metadata filtering by project/portion)
- Queue: BullMQ + Redis (also used for cache/sessions)
- Object storage: S3-compatible, behind ONE switch — `STORAGE_BACKEND=local|spaces`
  (`apps/api/src/storageConfig.ts`, `workers/src/storage_config.py`). `spaces` is
  DigitalOcean Spaces (AWS S3 SDK with endpoint override, e.g.
  blr1.digitaloceanspaces.com); `local` is a MinIO container writing to a folder on the
  machine's own disk, which is what lets the whole stack run on one office PC
  (docs/local-server-deployment.md). Both sets of credentials live in the env file at
  once, so it is a restart and not a rewrite — and because MinIO speaks the same API,
  there is no second storage code path to rot untested. Unset means whichever set you
  filled in: any of the four required `SPACES_*` present picks `spaces`, none picks
  `local`; three of the four still fails at startup naming the fourth. The two sides
  resolve it from ONE golden fixture, `packages/shared/fixtures/storage-backend.json`,
  because the API writes the uploaded PDF and the worker reads it back — a drift is not
  a degraded system, it is a worker that cannot find any file it is handed. The switch
  MOVES NOTHING: keys live in Postgres and the two stores hold different bytes, so it is
  for an empty system or after `mc mirror`. `LOCAL_S3_PUBLIC_ENDPOINT` /
  `SPACES_PUBLIC_ENDPOINT` exist because a presigned URL is signed against the host it
  will be REQUESTED on: the API reaches MinIO at `http://minio:9000` and a laptop across
  the office reaches it at `http://<server-ip>:9000`, so `s3.ts` keeps a second client
  for the URLs that leave the process. Server-to-server presigns (the malware scanner)
  use `presignGetObjectInternal` instead.
- OCR: PaddleOCR
- Embeddings: Voyage AI (voyage-3 / voyage-3-large) by default, with Cohere (`embed-v4.0`)
  and Gemini (`gemini-embedding-001`) as ALTERNATIVES behind one switch:
  `EMBEDDING_PROVIDER=voyage|cohere|gemini`, transports in `workers/src/embedllm.py`
  (documents) and `apps/api/src/embedding.ts` (the chat question). Unlike the LLM switches,
  this one is not transport-only in its consequences: two providers embed into different
  SPACES, so the two sides must always agree, and a switch means a re-index into a new
  `QDRANT_COLLECTION` rather than a restart. `EMBEDDING_DIM` must match the collection —
  `ensure_collection` refuses to index otherwise. Cost control lives in `embeddings.py`:
  revision reuse, in-run dedup of identical chunk text, a Redis vector cache keyed on
  (provider, model, width, text), and `EMBED_USE_BATCH` for the provider's async batch API
  at 50% (Gemini only today; a logged no-op on the other two). Batched runs record usage
  under `<model>-batch` so the dashboard prices them at what they cost.
- LLM: Claude via Anthropic API (Sonnet for chat/summaries/reasoning; Haiku for cheap per-page
  classification). Use prompt caching for repeated context and the Batch API for bulk
  summarization. Gemini is a supported ALTERNATIVE at every model call site, switched per
  stage: `SHEET_PROVIDER` / `SUMMARY_PROVIDER` / `CHAT_PROVIDER` / `VLM_PROVIDER` = `claude`
  (default) | `gemini`, with transports in `workers/src/llm.py` and `apps/api/src/llm.ts`. The provider is
  a TRANSPORT detail: both get the same instructions and the same untrusted document text, and
  both replies go through the same strict parser (`parse_sheet_response`, `parse_summary_json`,
  the `[chunk:<id>]` citation parser), so a swap changes WHO answers and never what an answer
  may claim or cite. Bulk summaries batch on both (Anthropic Message Batches / Gemini inline
  batch jobs, half price either way, bounded by `BATCH_TIMEOUT_SECONDS`); explicit cache
  breakpoints become Gemini's implicit caching. Thinking is OFF by default on BOTH
  (`GEMINI_THINKING_BUDGET`, `CLAUDE_THINKING`): thinking tokens are spent from
  `max_output_tokens` before the answer is written, so on a thinking model they truncate the
  JSON every parser here depends on — and they bill as output, so they are recorded as output.
  The Claude half existed only after the failure it prevents: Sonnet 5 runs ADAPTIVE thinking
  when the `thinking` field is OMITTED, where every earlier model ran none, so a transport that
  had never sent the field started reasoning the day the model id changed. Its text is hidden by
  default too, so `_complete_claude` joined zero text blocks into `""` — `VLM_PROVIDER=claude`
  at `VLM_MAX_TOKENS=4000` returned 200 OK and no description, for a whole project, reported as
  "description was 0 chars" which reads like a refusal. `_complete_claude` therefore also logs
  what a textless reply was MADE of (`1x thinking`), because a model that said nothing and a
  model that spent the budget before it could speak are the same empty string to every caller.
  Sonnet 5.5 rejects `disabled` outright and turns thinking off with `between_tools`
  (`llm._claude_off`), because omitting the field there is adaptive thinking at high effort.
  A model that rejects the field (older tiers take `budget_tokens`) is retried once without it
  and latched, mirroring the Gemini path, which learns the opposite lesson the same way.
  And then learned it AGAIN, from the other vendor: from Gemini 3 on, `thinking_budget` is not
  the control — the field is `thinking_level` (`minimal|low|medium|high`, `GEMINI_THINKING_LEVEL`,
  default `minimal`), sending both is an error, and an UNSPECIFIED level is the TOP of the scale.
  So the old fallback — drop the field this model rejected and carry on — did not disable
  thinking on those models, it asked for the most of it, and said "retrying without the thinking
  budget" while doing so. `VLM_PROVIDER=gemini` on `gemini-3.6-flash` therefore spent 3900 of a
  4000-token budget reasoning and wrote 103 tokens of an ARCH E1 drawing, from a transport that
  believed it had turned thinking off — the identical shape to the Sonnet 5 failure above, at the
  identical cost, because a transport that does not send the CURRENT field gets the model's
  default and the default had moved. Omission is now the LAST rung of a ladder rather than the
  first fallback: a refused level steps UP one (`minimal` is not accepted by every model in the
  family), whatever works is latched, and surrendering to omission on a level-taking model is an
  ERROR naming the env var, because there it is a defeat and not a fallback. Which field a model
  takes is a VERSION SNIFF (`gemini-<N>`, N≥3) rather than a list of model names: this file has
  already paid for one of those, and Gemini 4 has to work without a code change. The switch a log
  line recommends had to be corrected with it — `vlm.describe_page` was telling whoever read it
  to set `GEMINI_THINKING_BUDGET=off`, which on the model in front of them was the instruction
  that caused the failure. Automatic Function Calling is
  off too (`_gemini_config`): no call here declares a tool, so AFC can never act, but the SDK
  still routes every `generate_content` through its agentic wrapper and logs two lines — one at
  WARNING — per call. That noise sat directly above the line reporting the vision pass had
  returned 98 characters. Adding a call site means
  adding its switch too. A Gemini model NAME also expires on a schedule this repo does not
  control, and expires per KEY: Google removes a retired model for new users first, so the same
  commit keeps working for whoever set a deployment up and returns `404 ... no longer available
  to new users` for whoever creates a key the month after. Every default here was one generation
  behind at once (`gemini-2.5-flash` for the sheet read and the vision pass, `gemini-2.5-pro`
  for summaries). What makes that expensive rather than obvious is the fallback design: an
  unavailable provider is SUPPOSED to degrade, so a dead model name finishes a 400-page scrape
  with the rules ladder standing in for the sheet reader, or with no description on any page,
  reporting one warning per call among thousands. `llm._note_missing_model` says it once per
  model and stage at ERROR, naming the stage and saying the fix is an env var — a name the
  provider does not know will fail identically on every remaining call, which is configuration,
  not weather. Ordinary failures (a rate limit, a timeout) stay warnings, since the fallback
  really is the right answer for those. Pricing degrades on its own: a model missing from
  `RATES` is quoted at its family rate with a warning. The worker's summary defaults are
  MIRRORED in `apps/api/src/llm.ts`, whose comment already said the two must match — and they
  had drifted, the worker running `gemini-2.5-pro` while the "Generate summary" dialog priced
  `gemini-3.1-pro-preview`. `test_summarize.py` now reads the TypeScript and fails on a drift.
- Monitoring: OpenTelemetry + Grafana
- Deployment target: DigitalOcean App Platform / DOKS, or the two Droplets in
  `deploy/docker-compose.{app,worker}.yml`. API and workers scale independently. A third
  shape is ONE machine running everything
  (`deploy/docker-compose.local.yml`, `./deploy/deploy.sh local`) — an office PC on a
  LAN (docs/local-server-deployment.md) or a single laptop at localhost
  (docs/laptop-deployment.md), the same file sized by the env-tunable `*_MEM_LIMIT`
  and `*_CONCURRENCY` values rather than by a second compose file. Plain HTTP either
  way, since a LAN address has no certificate anyone can issue: fine at localhost, for
  a trusted network otherwise, and never port-forwarded. For a machine that will never
  hold the source — a client's laptop — `deploy/release.sh` builds and publishes the
  three images and writes `deploy/dist/`: `deploy/docker-compose.dist.yml` (every
  `build:` replaced by an `image:`, plus a one-shot `migrate` service the api and
  worker wait on) with a generated `.env`. The web image bakes `Caddyfile.local` as its
  default so that bundle stands alone; every other compose file still mounts its own
  over the top. Images PACKAGE the code, they do not hide it — the worker image ships
  `workers/src/*.py` verbatim — so never present them as a licensing control
  (docs/client-install.md).

## Monorepo layout

```
/apps/web        React + TypeScript frontend (Vite)
/apps/api         Express REST API
/workers          Python processing workers
/packages/shared  Shared types
docker-compose.yml  Local Postgres, Redis, Qdrant, MinIO (local stand-in for Spaces)
```

## Spaces bucket layout (per project)

```
projects/{projectId}/
  pdfs/{documentId}/original.pdf
  pdfs/{documentId}/ocr.pdf
  pdfs/{documentId}/pages/{n}.png       (rendered page images)
  pdfs/{documentId}/thumbs/{n}.jpg      (thumbnails)
  pdfs/{documentId}/text/{n}.txt        (per-page extracted text)
  pdfs/{documentId}/extract.json        (structured extraction)
  pdfs/{documentId}/markdown/{n}.md
```

## Large-file handling (hard rules)

- Never load an entire PDF into memory; never process inside an HTTP request.
- Browser uploads go DIRECTLY to Spaces via presigned multipart upload (resumable); the API
  server never proxies file bytes.
- Workers stream one page at a time with PyMuPDF; memory stays flat.
- Failed jobs retry with exponential backoff; partial results are preserved (a failure at page
  700 must not discard pages 1–699).
- PDFs are merged VIRTUALLY, not physically: a page manifest maps each (document, page) →
  continuous combined page number. This manifest and the chunk→page→bbox citation mapping are
  the correctness-critical paths in this codebase — they need direct test coverage.

## Functional requirements

- FR-1–4: CRUD for projects (name, roles, description, created date, owner); multi-PDF upload per
  project (no fixed count limit); document version management (revisions of the same drawing).
- FR-6: PDFs merged VIRTUALLY, not physically — see page manifest, above.
- FR-7: OCR applied automatically when a page lacks a text layer.
  A text layer can also be SCRAMBLED: some CAD exports embed symbolic fonts and PyMuPDF reports every
  letter as U+F000 + its code ("A1.2A" → "\uf041\uf031…"). Madison's Bartillon Shelter bid set (public, contract 9358)
  had 246 of 247 sheets so — no sheet number, chunk or check worked. `workers/src/pdftext.install()` wraps
  `fitz.Page.get_text` (worker.py, the page processes, refresh_gridmarks.py) and decodes a page only when ALL its
  private-use codes lie in U+F020–U+F0FF; Denver's glyph-numbered codes (U+F001…) are left untouched. Over every cached
  set it changes Madison's 246 pages and Victaulic's one "NORTH" only. `search_for` is not covered.
- FR-8: Per page, extract text, images, tables, title-block metadata, page number.
- FR-9: Per-document processing status visible to the user: `uploaded → processing →
  completed / failed`.
  Beside the status, `documents.progress` ({stage, done, total, ocr, at}, written by
  `processing.Progress`, page counts at most every 2s) drives a progress bar, and
  `documents.problem` ({kind, detail, attempt, attempts, retrying}) says why a run stopped.
  `doc_errors.classify` maps any exception to a kind; the UI shows only the plain words in
  `PROBLEMS` (`@cdip/shared`); the raw text (keys and signed URLs scrubbed) is stored for the logs
  and never shown — an unreachable host is `offline`, ahead of `storage`, since its URL is the
  storage one but the fix is the network. The same holds for EVERY error on screen: `userMessage` (`@cdip/shared`)
  keeps a sentence our code wrote for people and turns anything technical (error class, env-var
  name, URL, id, status code, stack, "internal error") into its kind's plain words. The web
  `request` helper throws `ApiError` (plain message + `status`; 0 = unreachable) and logs the
  method/path/body to the console instead of the screen, so code branches on `statusOf(err)`,
  never on message text — AuthScreen, AccountPage and `getRegion` matched "401"/"409"/"→ 404". Scan and
  review NOTES follow the same rule from the worker side: `doc_errors.user_message(exc)` (the shared
  `TECHNICAL_PATTERN` + `PROBLEMS`, codegen'd) and `doc_errors.check_label` (`RFI_CHECK_LABELS`) word
  them, the raw error and the fix that names a setting go to the log, and
  `test_no_note_shows_a_setting_name_or_a_raw_error` reads every `notes.append` in `workers/src`. While a retry is coming the document stays `processing`; a damaged
  PDF, no AI credit or a wrong key (`doc_errors.PERMANENT`) fails at once (`job.discarded`),
  since retrying the same file fails the same way. `test_doc_errors.py` holds the kinds and
  stage names equal to the shared lists. The same pieces (`JobProgress`, `ProblemNotice` in
  `components/shared.tsx`) show discipline summaries (`portions.summaryProgress`, stages
  `SUMMARY_STAGES`: pages → sections → rollup, written by `summarize._progress` through the
  run's thread-local context) and RFI runs (each element's NEWEST run on the RFI's page and
  in its pop-up; the card's bar is `RfiSetDto.progress`). The error RULES live once, as
  `PROBLEM_RULES` in `@cdip/shared` (codegen copies them to `generated.py`), so a summary or
  review error stored as text is classified on screen by `classifyProblem` with the worker's
  own list. A review that gives up after its retries now says what the provider said
  (`llm.last_failure()`): "see the worker log" hid an empty AI account behind "something
  went wrong".
- FR-10–12: Whole-project summary, a separate summary per detected portion (discipline), and
  page-level summaries as the building blocks for both — see hierarchical summarization, above.
- FR-13: Every fact/summary statement stores source references (chunk IDs → document, page,
  bounding box).
- FR-14: Project-scoped chat answers generated ONLY from retrieved project content, with
  citation links.
- FR-15: Each portion stores name, start page, end page (combined numbering), own summary.
- FR-16: Clicking a portion jumps the viewer to its start page and switches the left panel to
  that portion's summary.
- FR-17: Split layout: left = summary + chat, right = combined PDF viewer.
- FR-18–19: Clicking any summary item or chat citation opens the corresponding page; the viewer
  highlights the referenced bounding box / cited text.
- FR-20: Viewer lazy-loads pages; cached thumbnails support 1000+ page navigation.
- FR-21: Every chat answer includes clickable sources (e.g. "S201 Page 17").
- FR-22: Chat is optionally filterable to a single portion.
- FR-23: Persist per project: prompt, retrieved chunks, Claude response, sources, timestamp
  (replay, audit, analytics).

## Portion (discipline) detection — region-driven

Classify pages by the SHEET NUMBER, not content, and read that number out of a region the USER
points at. Per project the user drags one box over the title block on a single page
(`sheet_regions`, relative 0–1 coordinates); the `scrape-region` job (`workers/src/scrape.py`)
applies it to every page of every PDF and stores what it reads in `pages.sheetRegionText`. Only
that string reaches the model (`classify_region_batch` → `extract_sheets_from_regions`), which
reports the sheet number; the deterministic `PREFIX_TO_DISCIPLINE` table maps it, so the mapping
never depends on model judgement.

The reader is swappable: `SHEET_PROVIDER=claude|gemini` (`workers/src/sheetllm.py`, transports
in `workers/src/llm.py`). The provider is a TRANSPORT detail only — both are asked for the same
JSON, `parse_sheet_response` validates it, and the same prefix table decides the discipline, so
the two are directly comparable. The Redis cache key includes the provider, so switching
re-reads rather than serving the other model's answers. An unavailable or failing provider falls
through to the rules ladder. Results are Redis-cached by `sha256(region_text)` — hundreds of
sheets share a box layout — and the instructions are prompt-cached.
Most pages never reach a model at all. `confident_sheet_from_region` (the rules-first pre-pass,
`SHEET_RULES_FIRST=true`) resolves a box that says exactly one thing — one strong sheet token, no
license/job/permit context word, no cross-reference word — and abstains on everything else. It is
deliberately NOT `classify_by_rules`: that one is the permissive end of the fallback ladder where
a guess beats nothing, whereas a pre-pass sits in FRONT of the model and must be right, so it
trades recall for precision. The pages it abstains on are then read MANY PER REQUEST
(`SHEET_BATCH_SIZE`, default 25) — round trips, not tokens, are what a 400-page scrape spends its
wall clock and rate limit on. Batching adds exactly one new failure mode, alignment: every entry
carries an index the model must echo, `parse_sheet_batch_response` discards anything out of range
or duplicated, and a page the model did not answer for is retried in a smaller batch (bounded by
`_BATCH_MAX_DEPTH`) rather than silently downgraded — a drifted answer must become "unresolved",
never a confident wrong discipline.

The reader is swappable: `SHEET_PROVIDER=claude|gemini` (`workers/src/sheetllm.py`). The provider
is a TRANSPORT detail only — as is the batching — both are asked for the same JSON, the same
`_sheet_from_payload` validates it, and the same prefix table decides the discipline, so the two
are directly comparable. The Redis cache key includes the provider, so switching re-reads rather
than serving the other model's answers. An unavailable or failing provider falls through to the
rules ladder, and its non-answer is NOT cached — only a real "the model looked and found nothing"
is. Results are Redis-cached by `sha256(region_text)` — hundreds of sheets share a box layout, and
the single-page and batched readers share the key — and the instructions are prompt-cached.

**The sheet read also reads the SHEET MAP** (`workers/src/sheet_info.py`, Nov 2026). The same title-block step
asks ONE call per 25 sheets (`SHEET_BATCH_SIZE`; default model `claude-haiku-5-5`, thinking off) for each sheet's
number, title, levels and kind, from the title-block box plus the page's biggest lines (`pages.titleLines`) and,
when the project has a sheet index, that sheet's index entry (`pages.indexEntries`). The discipline still comes
from the prefix table. Every answer is GROUNDED: a level is kept only when the text sent prints it (an invented
"LEVEL 7" on a details sheet is dropped), a title only when its words are printed, a kind only from `KINDS`; a
miss falls back to the code readers (`sheet_facts.title_block_level` / `level_in` / `classify_kind`). Stored as
`pages.levels` (one entry per floor: "LEVEL 7-9" → 7, 8, 9), `level`, `sheetTitle`, `sheetKind`, and
`pages.sheetRefs` (sheets it points to, by code). `buildSheetMap` (`@cdip/shared`) turns the manifest into four
links: level → sheets, same level other disciplines, enlarged ↔ overall plan, points to / pointed to by
(missing references listed apart). Shown in Categories (`SheetMapPanel`, with "Re-read sheets" = region
rescrape) and as the Level picker in Create RFI, a tick list: ticking a level ticks its sheets, unticking it takes them off again (a sheet another ticked level draws stays, hand edits to other sheets are kept), and the RFI's name follows the levels until the person types their own. "Re-read sheets" makes EVERY live page pending
(`titleLines` set NULL) — the worker reads only pending pages, so it used to re-sort without reading; unchanged
sheets still cost no AI (cache by text). It shows `sheet_regions.progress` ({stage reading|sheets|grouping, done,
total}, `REGION_STAGES` + `regionPercent` in `@cdip/shared`) and a Stop button (`POST /region/rescrape/stop`:
status failed + lastError `REGION_STOPPED`, queued jobs removed). The worker sees it at its progress writes (every
5 sheets, each AI batch landing, before grouping — `scrape.ScrapeStopped`, `sheet_info.read(on_batch=)` cancels
unsent calls) and stops before any page is re-sorted; a heartbeat never undoes it (`unless_stopped`), and a read
queued by an upload still runs. Cached in Redis per
(provider, model, text). Existing projects are re-read once (`titleLines IS NULL` counts as pending).
Thinking is OFF for the sheet read whatever `CLAUDE_THINKING` says (`SHEET_THINKING` overrides): a PC with the
chat's `CLAUDE_THINKING=on` sent no thinking field, Haiku 5.5 thought by default, and every batch came back
empty or cut short ("stop_reason=max_tokens … 1x thinking") — 1 of 114 sheets read, after ~40 retries.
Batches go out `SHEET_READ_CONCURRENCY` (4) at a time — 15 calls one after another were 88 s of a 297-sheet read —
and a reply broken by an unescaped inch mark (`1/4" = 1'-0"` in a title) is repaired with
`rfi_review.parse_json_object` instead of re-asked; a batch still lost says whether it was unreadable or skipped.
Drawing titles that NAME A LEVEL are sent too, whatever their size (`sheet_info.level_lines`): UT Law's S2.201-207
print their floors only in 12.6 pt view titles ("Enlarged Forming Plan - … - Level 3-4"), as small as the grid
letters, so the biggest lines never carried them. A line counts only if it names a drawing (PLAN/RCP/LAYOUT — a
section's "LEVEL 01..06" height marks are not), is under 80 characters and is no pointer (SEE/REFER/PER); the sheet
that IS the drawing list gets none (it names every sheet's floor), and an index entry's floors are always added
(S2.103: drawing "Level 3", index "Level 3-4"). The code fallback takes every titled floor, not the scan's one. One line may name SEVERAL levels: "Framing Sections - Level 14 & Roof" (UT Law S4.150-171) was filed under
Level 14 only, on Gemini and on Haiku, because grounding and the readers took the FIRST level of a line
(`sheet_facts.level_in`). `sheet_info.levels_in` reads each part between &, +, "," and AND; grounding uses it, and
`final` adds every level the sheet's own grounded title and index entry name, so a model that answers one floor still
files the sheet under both. A drawing title may be a SECTION too (A5.14 "RAMP SECTION - LEVEL 5"). Measured on all
351 UT Law sheets: exactly those 23 sheets gain a level, none loses one.
`sheet_facts.sized_lines` reads TEXT ONLY: the default "dict" also extracted every picture, 1.7 s a sheet on UT Law's
raster-heavy structural set against 21 ms, identical lines. Measured on all 351 UT Law sheets with
`gemini-3.6-flash`: page reading 7 min 37 s → 55 s, levels 125 → 132, 84 of 84 index-listed levels match, ~9 cents.
A batch whose reply is not readable JSON is asked ONCE MORE whole before it is halved (1 call, not 2), and the log
names where the JSON broke (`_json_error`). Gemini is already in JSON mode; the slip is random — call 4 of one run,
call 10 of another, and the same batches came back clean when re-asked — and it was not truncation (2,117 of 2,506).

The scraping itself is the correctness-critical part and is unit-tested at 0/90/180/270 rotation
(`workers/tests/test_region.py`): `page.rect` and `page.get_pixmap()` are rotation-aware, but
`page.get_text(clip=…)` is NOT, so the clip must be mapped with `clip * page.derotation_matrix`
first or every rotated CAD sheet comes back empty. Extraction ladder per page: vector text →
word-overlap pass (≥30% of a word inside the box) → OCR the rendered crop.

Fallbacks, in order: pattern match on the scraped string (`classify_by_rules`), the filename sheet
number (`classify_by_filename`), then neighbour inheritance (`fill_unresolved`) — so detection
still works with no `ANTHROPIC_API_KEY` or `SHEET_EXTRACTION=rules`. The rules fallback stores the sheet number
it took the discipline from (`_rules_match`), never the first token: 9361's "P2 FLR FRAMING PLAN … S1002-A-1" was
stored as plumbing sheet P2. A pair the table lacks (Gatesville SB-01, MF-05) is also read in a box that says DRAWING NO., SHEET NO. or DRAWING TITLE (`_labelled_pair`), or after its building's number ("90-AE-101", VA Tucson), and a dash printed before the number ("-SF-101", VA Gainesville) is ignored. Other letters the table lacks are read by `classify.prefix_discipline`, only where the box is that number, alone or with title words after it ("EL102 SCHEDULE AND CUTS")
(or a model reported it): DS501 / GS002 are structural (a trade's own detail and general sheets), D101 is demolition, AR000 / EL121N take their
first letter. Madison 9289's foundation details had been filed as electrical, after the sheet before them. There is NO content-based
classification. `workers/src/portions.py` is the LEGACY page-text path, kept only for projects with
no region defined; the document pipeline no longer calls it. Editing the region bumps
`sheet_regions.version`, and the pages to re-scrape are exactly those whose `pages.regionVersion`
differs. Stage switches `EMBEDDINGS_ENABLED` / `SUMMARIES_ENABLED` (workers/src/config.py) let the
chat and summary flows be tested independently; `POST /projects/:id/documents/reindex` re-queues
completed documents to fill in vectors afterwards. Prefix →
discipline (two-letter prefixes win over single letters; mirrored in workers/src/classify.py
`PREFIX_TO_DISCIPLINE` and `@cdip/shared` `Discipline`):

G → General | A → Architectural | S → Structural | C → Civil | L → Landscape | I → Interiors |
M → Mechanical | H → HVAC | P → Plumbing | E → Electrical | F/FP → Fire Protection |
FA → Fire Alarm | AS / AD / AI → Architectural (site, demolition, interiors; AS is STRUCTURAL when two or more AS sheets are titled a
foundation or framing plan, `classify.building_structural`: a Navy pier's building set) | FS → Other (food service) | T → Telecommunications | IT → Information Technology | AV → Audio Visual |
X → Other/Special. Each page's discipline is stored on pages.discipline; there is ONE portion
per discipline (FR-15) covering all its pages even when non-contiguous (startPage/endPage span
them, start is the jump target). Chunks and page summaries group by pages.discipline (not page
range) — assign_chunk_portions joins pages.discipline = portions.discipline; summarize.run
groups covered pages by discipline. Portion and section summaries are therefore per-discipline.

## Chunking strategy (hybrid)

1. Structural split first, in two passes (`workers/src/chunker.py`):
   a. **Tables** (`workers/src/tables.py`, `page.find_tables()`) are lifted out whole — a
      door/panel/beam schedule becomes ONE chunk of markdown with the table's own bbox, and
      the text blocks inside that region are dropped from the block stream so the schedule is
      indexed once, not twice. A region rejected as not-a-schedule (one column, prose-length
      cells) absorbs nothing and leaves its text alone. Detection is a heuristic: a page
      reporting more than `MAX_TABLES_PER_PAGE` tables has had its drawing border read as a
      grid, and all of that page's detection is discarded. It is also BOUNDED
      (`TABLE_DETECTION_BUDGET_SECONDS`): `find_tables()` scans ruled lines for
      intersections and a structural drawing is mostly ruled lines — measured at 32s per page
      on a real IFC set against 0.1–0.8s on ordinary sheets, which ran ingest 4.8x slower.
      The first page to blow the budget disables detection for the rest of that document, so
      a drawing-heavy set pays for one slow page rather than all of them. A budget rather than
      a page-complexity cutoff because complexity did not predict the cost. Detection is also
      SERIALIZED process-wide: `find_tables()` is pure Python and holds the GIL, so concurrent
      scans bought no parallelism, raced the budget (every thread was inside a scan before the
      first returned to set it) and starved the uploads — the same run's upload fell from
      0.3 MB/s to 0.03. A page arriving mid-scan skips its own detection rather than queueing.
   b. **Spatial clustering** (`cluster_blocks`) groups the remaining blocks by proximity
      BEFORE packing. A CAD sheet returns blocks in content-stream order, so packing in that
      order merged a top-left note with a bottom-right callout: the chunk read as two
      unrelated fragments and its bbox union spanned the whole sheet, making the FR-19
      highlight useless. The gap threshold scales with the page's short side (a D-size sheet
      and a letter page are treated proportionally); `merge_small_clusters` then merges tiny
      neighbours back up to MIN_TOKENS, bounded by `MAX_BBOX_AREA_RATIO` so the merge cannot
      re-create the sheet-wide bbox this exists to prevent.
2. Size split second: 400–800 token chunks, 100-token overlap — packed WITHIN a cluster group,
   so overlap is never carried across a spatial break.
3. Every chunk carries metadata:
   `{ chunk_id, document_id, page, portion, discipline, bbox: {x, y, width, height}, text, image_ref, revision, token_count }`

Purity split: everything needing a `fitz` page lives in `tables.py`; every rule about what a
chunk may contain lives in `chunker.py`, unit-tested without a PDF.

## Vision pass — the geometry the text layer cannot hold

`VLM_ENABLED` (default OFF, `workers/src/vlm.py`) describes each page with a vision model and
stores the result as `kind="description"` chunks. It exists because a sheet carries two kinds
of fact and the pipeline only had one. The VOCABULARY — every footing mark, every member size,
every schedule row — is in the text layer, and retrieval finds all of it. The GEOMETRY is not
there at all: `page.get_text()` returns every member size in one run and every footing mark in
another, because what joins them is a diagonal LEADER LINE. Nothing a chunker does recovers a
fact that was never written.

So the prompt asks for pairings, positions and connections, and says outright that the text is
already indexed and a description which merely lists labels is worthless. It demands a FULL GRID
COORDINATE on every pairing, because that one habit is the whole measured difference between a
useful description and a useless one: two descriptions of the same sheet scored 84% and 47% on
grid questions, and the weaker one had written its first row as "At 8/B: ..." and the other two
as ordered lists under a heading ("Middle row, around grid C: F9 ... F8 ... F12"). The coordinated
row scored 6/7; the two listed rows scored 3/12 — a list of marks in reading order is EXACTLY what
the text layer already holds. The failing shapes (no coordinate, an approximate one like
"near grid 9/8", two grid lines merged into one entry, and the coordinate written row-first) are
quoted back at the model as counter-examples.

The grid itself can be over-read, and that is its own failure: one description named 12 column
lines and 8 row lines on a sheet carrying 8 and 3, having counted the letters and numbers printed
around the drawing's FRAME. Those are zone markers for finding things on a printed sheet — evenly
spaced, in the border, no line attached, no circle — and it is the same trap `drawing_truth.py`
documents from the generator's side, where an uncircled zone letter read as a grid line put the
wrong footing at 7/C. The prompt now defines a grid line by what it IS (a line drawn across the
drawing ending in a circled label) rather than by where the label sits. It also inflates
`grid_coverage`'s denominator, so a coverage warning should be read against the grid the sheet
actually has before it is believed.

Naming the GRID comes before any pairing — two lines listing the column lines left to right and
the row lines top to bottom, and every coordinate must then use only those names. That step
exists because the pairing can be RIGHT while the row name is WRONG, which is the one failure
here that leaves nothing to see. The first description good enough to score got the footing mark
AND the member size right at three consecutive intersections and labelled that whole row with
its neighbour's letter; 14 of the eval's 40 questions ask about that row, and they had nothing
to answer from. It reported as 15 abstentions, which reads like a model that could not see
rather than one that mislabelled. A coordinate may also appear only ONCE: the same description
wrote one intersection twice with different footings, flagging it itself as a "second column
line row", which is the merged-grid-line failure in a third costume — one label over two
physical rows, both entries unusable. And the ordering had to change with it. "Then, and only
with the room left over" listed dimensions as permitted, so a third of the budget went to nine
grid-to-grid spacings, every one already indexed, while a whole grid row went undescribed.
Intersections come first; everything else is what is left.

The vision provider was then measured against those rules rather than argued about, once the
Gemini thinking control worked at all. `GEMINI_THINKING_LEVEL` is the whole experiment on that
side: at `minimal` the same sheet scored 20% correct with 17 off-target and answered one member
size to 75% of the column questions it attempted — a size the sheet shows on 14% of them, so not
even the majority guess — while at `low` it scored 60% and beat the baseline on BOTH tags for the
first time, 12 of 24 hits on minority labels. Against Claude's best run on the same sheet (63%,
footings 74%, columns tying their baseline) `low` traded: worse on footings, better on columns.

**That comparison no longer stands, and the way it fell over is the point.** It was n=1 per arm,
and it was written as settled cause — "the floor of the scale is not a cheap version of the next
rung; on this task it is a different model". A later run at `GEMINI_THINKING_LEVEL=low`, on the
far better configuration this section arrives at, reproduced the failure signature this paragraph
attributes to `minimal` almost exactly: the column tag at 19% with 10 off-target, answering
`HSS6X6X3/8` to 67% of the questions it attempted — the same fixation, on a size the sheet shows
on the same 14% of them. One arm's characteristic failure appearing under the other arm is not a
detail; it says the variable named here was probably not the one doing the work.

What it is instead is unknown, and the run cannot say, because TWO settings had moved from the
83% run before it (`GEMINI_THINKING_LEVEL` off its default and `VLM_MAX_TOKENS` 4000 to 20000)
and the run before that predates `_report_settings`, so its values were never recorded at all.
Two variables at once against an unknown baseline is three unknowns and one number. The honest
state is: `minimal` versus `low` is UNMEASURED on this pipeline, both of the runs that pretend to
measure it are confounded, and nothing in this section should be read as knowing which way that
switch cuts until one variable moves on its own.

Those four rules were then measured, on a fresh ingest of the same sheet: 28% correct with 15
abstentions became 63% correct with 4, and the footing tag went from guesswork to 74% against its
32% baseline with 9 of its 14 hits on minority marks. Naming the grid first is what bought most
of it — the row those 14 questions ask about now answers. The column tag did not move off its
baseline, and the report now says why: it answered HSS8X8X3/8 to 15 of the 18 cases it attempted,
where the sheet shows that size on 52% of them. Two of its remaining misses name the right
section with the wrong thickness and two the reverse, which is the signature of a mark being half
read — not of a row nobody located.

Every example value in the prompt is SYNTHETIC on purpose, and that is load-bearing rather than
tidy. The counter-examples carried this sheet's real footing marks for a while — `F9` among
them, which is exactly the label the majority-class baseline guesses and scores 32% with. A
model falling back on the prompt's own examples would produce the frequency prior the benchmark
exists to punish, and the run would be scoring the prompt rather than the drawing.
`test_the_prompt_never_seeds_an_answer_from_the_sheet_under_test` asserts that no mark, member
size or detail number from this sheet appears in it. Two prohibitions come from the same comparison: do not transcribe the schedules,
notes, title block or loose dimensions (the weaker description spent two thirds of its budget on
them, all already indexed, all displacing pairings), and never carry an unreadable value forward
(both descriptions answered nearly every column with one repeated size rather than once saying a
mark was illegible). That second rule had to be widened once it was measured: it forbade
REPEATING the last value read, and the failure that got through was a fresh guess at the
unreadable part — "column HSS8X8X1/8 (marking illegible beyond HSS8X8, exact thickness not
readable)", both halves in one sentence. Only the value survives retrieval: the chat answered
with the size and dropped the caveat, and the scorer recorded an invented member size. An
illegible item now gets NO value at all, partial readings included, because a value written
beside the word "illegible" is still a value. `VLM_MAX_TOKENS` IS a lever for this format, which is the reverse of what the prose prompt
showed. Given 10000 the old prompt wrote 1285 and 2231 tokens and stopped on its own, so room
looked irrelevant; but "At 8/B: footing F12, column HSS8X8X3/8." carries the same fact in far
more TOKENS, since every mark and member size is one word and many tokens. At 1500 both providers
failed on the same sheet from opposite ends — Claude truncated mid-grid and every intersection
past the cut became a question the chat could not answer (8 of 19 footing cases, which read as a
comprehension regression), while Gemini 3.1 Pro spent the whole budget reasoning and returned 98
characters, discarded as too short. A thinking model bills its reasoning from the SAME
`max_output_tokens` as its answer, and 3.1 Pro does not let you turn it off. Neither log line
named the budget, so both looked like model quality; `vlm.describe_page` now reports the
`stop_reason` on a discarded reply and says outright that a truncated description leaves the rest
of the sheet with no description at all. The default is 4000.

Demanding that count moved both tags, in opposite directions, which is the clearest statement
yet of what limits this pass. The footing tag went to 95% — 18 of 19, no wrong answers, nothing
declined, 12 hits on minority marks and its common mark named at exactly the rate the sheet shows
it — while the column tag fell from 57% to 24%, answering one member size at 17 of 21
intersections. A footing mark is large text in a bubble and READS at 61 DPI; a member size with a
fraction on the end does not. Forced to put a line at every intersection, the model filled the
half it could not read with the value from the line above, which is precisely the failure the
illegible rule already forbade — the count rule simply outweighed it. So the prompt now separates
the two in the same breath: a LINE is owed at every intersection, a VALUE is not, and the same
size five times in a row is the signature of filling the count rather than reading the drawing.
The resolution ceiling is the real constraint underneath, and it is why the column tag is where
the remaining work is.

"Why is this description short?" has a THIRD answer, and it is the one the token count cannot
reach at all: the model ended cleanly because it thought it had finished. `gemini-3.6-flash`
wrote 255 tokens of an ARCH E1 foundation plan and stopped of its own accord, so `VLM_MAX_TOKENS`
at 4000 and at 20000 buy the identical description — raising it is the obvious move and it does
nothing. What was missing is COVERAGE, and coverage is checkable without the PDF, because the
prompt has already made the model list the column lines and the row lines: those two lines say
how many intersections the sheet has, and counting the `At <col>/<row>:` entries says how many it
described. `vlm.grid_coverage` measures a description against the grid IT NAMED and warns below
half (`MIN_GRID_COVERAGE`), saying outright that nothing was cut off and the budget is not the
lever. The prompt earned its share of that failure: it said to STOP once every intersection was
covered without ever saying how many that is, and praised "a short description that named every
intersection" — written when truncation was the problem, read as permission to stop when
incompleteness became it. It now asks for the COUNT (six column lines and four row lines is
twenty-four lines owed, empty intersections included, one row line at a time), and short is a
virtue only after that count is met.

`stop_reason == "max_tokens"` has TWO causes and they need opposite responses, so the log reports
how many tokens were actually WRITTEN, not just the budget. A run stored a description of 64
tokens against a 4000-token budget and logged "it is TRUNCATED … Raise VLM_MAX_TOKENS": the model
had written forty-odd words and spent the other 98% reasoning, so more budget buys more reasoning
and not one more pairing. This is the same thinking-model failure that returns 98 characters and
is discarded — it merely cleared `MIN_DESCRIPTION_CHARS` (120) and was therefore kept, indexed,
and read as an account of the whole sheet. Written tokens under half the budget now says so
explicitly and points at the model rather than the number. Watch for the consequence in a
benchmark: that 64-token chunk still occupied one of k=18 slots and still counted as
"description in prompt 40/40".

Every line `describe_page` emits NAMES THE PROVIDER AND MODEL, and a page that worked emits one
too. `VLM_PROVIDER` is read here, at ingest, so nothing downstream can recover it: the benchmark
reads chunks and the chunks do not carry it. "Was that run Claude or Gemini?" therefore cost
three separate investigations, twice on a project whose owner was sure of the answer — and the
two ingests being compared had produced 64 tokens and zero, both from a model that reasons.
Until a `sourceModel` column exists on `chunks`, the log is the only record of which model
wrote a description. What comes back is the
model's account of a drawing, NEVER a quotation from it, and that distinction is carried all the
way through — `chunks.kind`, a `kind="description"` attribute on the prompt's chunk tag, a rule
telling the model to write "the drawing shows…" rather than "the note says…" and to let the
sheet's own text win any disagreement, and a "described" marker on the citation chip. Break that
chain and FR-13 starts lying: a reader clicks a citation and finds none of its words on the page.
Descriptions are deliberately kept OUT of `chunk_identifiers` — that arm is exact-match and
weighted 3x, so a member size the model misread would outrank the chunk carrying the real one.
They are still reachable by dense search and FTS.

A description is PACKED to chunk size like everything else (`chunker.split_description`), because
its length is whatever `VLM_MAX_TOKENS` allowed and it was being stored whole. At 1500 that is
merely large; at 10000 it is one chunk 12-25x the size of every other chunk in the corpus. A long
text embeds toward the centroid of its own content and loses the sharpness a question matches on,
it spends one of k retrieval slots on twenty times the payload of the chunks it displaces from
the prompt, and `embedllm.batch_texts` does not protect it: that splits on TOTAL request tokens,
so a single oversized INPUT goes straight to a provider that may truncate it (Voyage, Cohere) or
reject it (gemini-embedding-001 caps at 2048 tokens per input). The split follows LINE boundaries
and only falls back to word windows for one line that is itself too long — the pairing of a grid
label with a member size is the one fact this pass exists to carry, it lives on a single line,
and a word-count split lands in the middle of one about as often as not. There is no overlap
between line groups, since nothing is severed; the word-window fallback keeps its overlap, since
something is. Every piece keeps the whole-page bbox: splitting the prose gives no piece of it a
narrower claim on the drawing. Watch the reverse failure — thirteen description chunks now
compete for k=18 where one used to, so a query can fill its prompt with them. That is at least an
honest competition through the same RRF as everything else, and `drawing_eval.mjs` records how
many description chunks reached each case so it is measurable rather than guessed at.

Images reach the provider through `llm.complete(..., images=[png])`, which builds base64 blocks
for Anthropic and `inline_data` parts for Gemini. A call that passes no image sends the exact
string it always sent — a cache breakpoint is a prefix match, so reshaping the user turn for
every existing call site would have cost them all their cached prefix on the day this shipped.

Resolution is the constraint, not cost, and `vlm.render` now SAYS so once per process — the
number that decides what can be read at all, which nothing printed until the column tag had been
blamed on three other things. These sheets are ARCH E1 (42x30in): at the 2576px long
edge Claude's high-resolution models accept, that is 61 DPI and 8.2px of text, which reads —
verified against the text layer, including `HSS6.875X0.375`. "Reads" turned out to mean reads a
FOOTING MARK. The measured split is a footing tag at 79-95% beside a column tag at 19% answering
`HSS6X6X3/8` — the size that belongs to ONE ROW of the sheet — at every intersection on it. The
member callouts sit 47pt from their intersections, CLOSER than the footing marks that are read
correctly, so it is not proximity, and the illegible rule has now been widened twice without
moving it: "F9" is two characters and "HSS8X8X3/8" is ten with a fraction on the end. Haiku 4.5
and every pre-4.7 model cap at 1568px, which on that sheet is 5px and cannot be read at all, so
the cheap model is not an option here. `vlm.render` scales UP only for a page that was DRAWN, and that
distinction had to be learned the hard way. "Never scale up: extra pixels carry no extra
information" is true of a RASTER page and false of a vector one — a PDF re-rendered above 1.0
draws its glyphs again at a higher sampling rate. Because 42in at 72pt/in is 3024pt, a blanket
`min(1.0, max_edge/longest)` pinned this whole pass at 72 DPI or below, so `VLM_MAX_EDGE=5000`,
set to test whether resolution was the column tag's limit, rendered 3024px and logged `72 DPI`:
the experiment could not run, and the only thing that revealed it was the log line added for that
same hypothesis. Upscaling now requires a text layer (`_has_vector_text`), because a page without
one is a scan already fixed at its own resolution and there the original rule holds exactly. The
default is unaffected: 2576 is below 3024, so it still downscales.

And then the experiment did not run a SECOND time, for a reason no log line here could have
shown, because the transport was reporting the number it rendered as though it were the number
the model read. `VLM_MAX_EDGE=5000` on a vector sheet now genuinely renders 119 DPI, and the run
scored the column tag at 14% — worse than the 72 DPI run it was meant to beat, with eleven
answers naming `HSS8X5X3/8`, a size written nowhere on the drawing. Read as a resolution result
that is decisive: more pixels made it worse. It was not a resolution result. Gemini scales an
image into 3072x3072 BEFORE tokenizing it, which on a 3024pt sheet IS 73 DPI whatever is sent,
and from Gemini 3 on it then tokenizes to a fixed per-part budget — `media_resolution`, whose
unspecified value is HIGH at 1120 tokens for an image. Extra pixels are resampled into the same
budget. So the two providers' ceilings are 61 and 73 DPI on this sheet, twelve apart, and the
claim written here twice — that Gemini "tiles at 768px with no hard cap, making resolution a cost
knob rather than a wall" — was simply false. It is a wall 19% further out.

`GEMINI_MEDIA_RESOLUTION` (default `ultra_high`, `llm.py`) is the one control that varies what is
read, and it exists only on the image PART: `GenerateContentConfig.media_resolution` stops at
HIGH, which is the default already. It is version-sniffed like the thinking level rather than
listed by model name, and a model that rejects it is retried once without it and latched — with
a matcher deliberately NARROWER than the thinking one, which had to widen to a bare
INVALID_ARGUMENT: there the fallback is another thinking setting, here it is reading the sheet at
the provider's default, so an unrelated 400 must not silently undo it. `_report_resolution` now
prints the read DPI beside the rendered one and warns when they differ, because the gap between
those two numbers is the whole of what went wrong twice.

Measured, at `VLM_MAX_EDGE=3072` and `GEMINI_MEDIA_RESOLUTION=ultra_high`, it is the largest
single move in this file's history and it settles which of the two axes was the constraint. Same
73 DPI as the run before it — the log says so — and the column tag went 14% to 43% while the
footing tag went 74% to 84%: 63% overall against a 43% baseline, 17 of 25 hits on minority
labels, ZERO abstentions, and the description itself grew from 406 to 601 tokens because there
was more the model could resolve to write down. Pixels were never the lever; the IMAGE TOKEN
BUDGET was, and `VLM_MAX_EDGE` had been the knob under the light.

It also changed what the misses ARE, which is the finding that matters more than the score. Eight
of the eleven are drift — 5 of 8 on columns, 3 of 3 on footings, every one naming the truth at an
intersection 130-162pt away with the bay at 130. `invented` fell from 11 to 4. The failure is no
longer "cannot read the glyph" and is now "read it correctly, placed it one bay off", which is
exactly the boundary where more resolution stops helping and starts hurting: the grid bubbles are
at the sheet's edge, the intersections are in the middle.

That boundary broke a report gate, in the same way the pooled baseline and the minority-hit
defence each broke once. ANSWER CONCENTRATION cannot tell a frequency prior from a label read
correctly and misplaced, because the two produce the identical count — a tag that reads row F's
size and smears it up into rows B and C over-names that size exactly as hard as a tag that never
looked. So the report printed "its hits ride on a frequency rather than on the intersection each
question names… right by coincidence, while reading nothing" over the column tag's best run,
three lines below its own drift annotation saying 5 of its 8 misses named the truth one bay away.
`tagConcentration` now asks how many of the over-named label's MISSES are drift and refuses the
prior verdict when most of them are. It is not a defence of the score — a misplaced read is still
wrong at that intersection — but the two want opposite fixes, and naming the wrong one points the
next change at comprehension when what is missing is locality.

The next run then scored 80% — 32 of 40, both tags beating their baseline for the first time
(columns 71% against 52%, footings 89% against 32%), 20 of 32 hits on minority labels, zero
abstentions, one invented. The column tag's concentration INVERTED: it named `HSS8X8X3/8` on 33%
of its answers where the sheet shows it 52% of the time, which is the opposite of the fixation
this section has been chasing since the beginning. Five of the eight remaining misses are drift.

And that run is where the methodology broke, because it is the best number in this file and
nothing on disk can say what produced it. The code that writes a description was BYTE-IDENTICAL
to the 63% run before it — the only commits between them added `crops()`, which nothing calls,
and a scorer wording gate that cannot move a tally — yet the description came back at 307 tokens
where the previous one was 601, on the same sheet at the same 73 DPI. So either a `VLM_*` setting
moved between the two ingests or that is simply the spread of asking one model twice, and the
repository could not tell the difference. Every comparison recorded in this section is n=1, and
n=1 cannot separate a 17-point improvement from a 17-point spread.

Two things now make that answerable. `vlm._report_settings` logs, once per process, every setting
that decides a description — model, thinking level, media resolution, output budget, crop bays —
because the DPI line was added for exactly this reason and stopped one level short: the provider
and model were recoverable afterwards and the settings that have each moved a tag twenty points
were not. And `drawing_eval.runHistory` reads the run files the harness has always written and
prints what this set has scored BEFORE, grouped by the description chunk ids: runs sharing a
corpus are one sample however often they are re-scored, and runs with different ids are separate
INGESTS. Same corpus scoring differently is a separate and louder line — `temperature: 0` means
same chunks in, same answer out, so a disagreement there is the SCORER or the chat path moving
under the set, which nothing else in the report can see.

That feature then shipped two mistakes of exactly the kind it exists to prevent, and both showed
up on its first real run against 25 accumulated run files. It keyed a corpus on the sorted chunk
ids, so every run from BEFORE the vision pass existed — which has no description ids at all —
collapsed into one group under the empty string and was reported as a single corpus that had
scored 35%, 38%, 40% and 48%. That is the alarm claiming `temperature: 0` had been violated, on a
corpus that does not exist. An empty list is not an identity; a run with no descriptions is its
own sample and can never be a re-score of anything. And it quoted the range across ALL ingests as
"the error bar", which on a real history reaches back to runs with no vision pass — a 63-point
number that measures the project's history rather than any configuration's spread, printed in the
one place a reader is deciding how much to believe. The line now shows the last five ingests
oldest first and says outright that the range between them is NOT an error bar: it mixes real
changes with run-to-run spread, and only REPEATING one configuration separates those. A benchmark
may report bad news; it may never invent it, and a number offered as evidence has to be evidence
of the thing it is standing next to.

With that fixed the tail reads 38%, 43%, 63%, 80%, 83% — the last of those 33 of 40 with both
tags over baseline (columns 76% against 52%, footings 89% against 32%), 19 of 33 hits on minority
labels, and every tag's concentration "in step with the sheet" for the first time: the footing tag
named F9 on exactly the 32% the drawing shows it. Five of the six remaining misses are drift, and
the sixth is `HSS16X0X1/2` for `HSS10X10X1/2` — a glyph misread, not a fabrication. That
trajectory is monotone across the last four, which is what a real improvement looks like and what
run-to-run noise does not; it is still not the repeat measurement, and the report says so every
time it prints.

`_report_settings` earned its place on the first run it saw. That run scored 53% — a 30-point
drop from the 83% before it — and the line named the configuration in one glance:
`VLM_MAX_TOKENS=20000 GEMINI_THINKING_LEVEL=low GEMINI_MEDIA_RESOLUTION=ultra_high`. Without it
this would have been another unexplained swing filed next to the others, and the temptation would
have been to explain it with whatever had changed in the repository — which was nothing that
touches a description. It does NOT identify the cause: two settings moved at once and the run they
are being compared against was never logged, so the comparison has three unknowns in it. What the
line buys is knowing that, rather than guessing.

The failure it produced is the old one exactly: the column tag at 19%, `HSS6X6X3/8` on 14 of 21
answers where the sheet shows it on 3, and the footing tag untouched at 89%. That asymmetry has
been stable through every configuration in this section — a footing mark in a bubble reads and a
member size with a fraction on the end is the thing under pressure — and it is why the column tag,
not the score, is the number to read. The `placement` gate behaved correctly under it, and only
just: 5 of the 11 misses naming the over-named size were drift, one short of the majority that
would have called it placement rather than a prior. It is a 50% threshold on eleven cases, so
treat the two verdicts as neighbours near the boundary rather than as opposites.

Then the one-variable run happened, and it answers the question the paragraph above had to leave
open. Holding everything else exactly where the 53% run had it — `VLM_MAX_TOKENS=20000`,
`ultra_high`, 3072 — and moving `GEMINI_THINKING_LEVEL` from `low` back to `minimal`: 65% against
53%, the column tag 33% against 19%, and the footing tag 19 of 19. **`minimal` beats `low` on this
pipeline**, which is the opposite of what this section claimed for a year of its own history. Still
n=1 per arm, but for the first time one variable moved on its own, which is worth more than the
four confounded comparisons that came before it. What is still unexplained is the 83% run, and the
remaining suspect is now `VLM_MAX_TOKENS`: the same thinking level at 20000 gives 318 tokens of
description and a 33% column tag, where the 83% run gave 602 and 76%.

The footing tag reaching 100% is the first perfect tag in this file. It is also the tag that has
never been the problem.

And the column tag's misses finally said what they are. Of its fourteen, THIRTEEN carry the
thickness exactly — 3/8, 5/8 and 1/2 each landing where the drawing puts them — and get only the
section wrong, always `8X8` read as `6X6` and never once the reverse. The report called that
"reaching for one label far more often than the drawing offers it… right by coincidence, while
reading nothing". A model reading nothing does not place three different thicknesses correctly
thirteen times. It is one glyph pair misread, in one direction, at every intersection on the
sheet — which is a RESOLUTION failure on half of a compound label, and exactly the kind a crop at
roughly 990 DPI makes go away.

`componentMisreads` measures it. A footing mark is atomic; a member size is a SECTION and a WALL
THICKNESS printed as one string and read as two facts, and every measure in this report that
counts labels was treating them as atoms. That is the FOURTH time a measure here has read a
specific failure as a guess for want of looking inside the thing it was counting — after the
pooled baseline, the minority-hit defence and the placement gate — and the verdict is now gated on
it the same way.

The condition that makes it worth anything is that the held part must VARY. A tag answering one
constant string holds whichever component the truth happens to share with it: answer `HSS6X6X3/8`
to everything on a sheet whose columns are mostly X3/8 and the thickness "matches" every time,
from a model that never looked. Reading shows up as the held part TRACKING the drawing — three
different thicknesses, each where the sheet puts it — so one distinct held value is an artifact of
the truth distribution and several is the claim. Without that condition the gate excuses the exact
fixation the concentration measure exists to catch, and the old tests proved it: they fired on the
first fixture built to represent a pure frequency prior.

The citation check fired on the same run: 8 of 40 answers named a label that appears in none of
the chunks they cited, including two that scored CORRECT. FR-13's chain does not hold for those,
and nothing but this line would have said so.

The next run falsified the obvious follow-up and found something better. Holding `minimal`,
`ultra_high` and 3072, and moving `VLM_MAX_TOKENS` from 20000 back to 4000 — the last unlogged
difference between here and the 83% run — scored **25%**, the worst result since descriptions
existed. The prediction was that columns would climb back toward 76%; they went to 24%, and the
FOOTING tag, which had been 84-100% through every configuration in this section, fell to 26%. The
description was 604 tokens against the 83% run's 602, which also disposes of length as an
explanation for anything.

So `VLM_MAX_TOKENS` is a large lever in a direction nobody predicted, OR the 83% run was at these
same settings and this is the repeat measurement finally arriving with a 58-point spread. The data
cannot separate those, because the 83% run predates `_report_settings`. One more ingest at
`minimal` + 4000 decides it, and no reading of this section is safe until it happens.

What the run did settle is the SHAPE of the failure, and it needed one more measure to see.
`drift` annotates each miss on its own — "the truth at 3/B, 148pt away" — which reads as N
independent slips. Seven of the footing tag's ten drifted misses were the IDENTICAL offset: one
column line over, same row. Column 4 answered with column 3's footing, 4.6 with 4's, 6 with 4.6's,
7 with 6's, 9 with 8's, every one the same direction and every one exactly one grid step. That is
not ten mistakes, it is ONE mistake made seven times: the model named the grid correctly and then
walked its values along that grid off by one.

`systematicOffset` reports it, in GRID INDEX space rather than points — "one column line over" is
the claim, and the bays here run 130 to 218pt, so no distance can say it. An enumeration error is
a third failure distinct from the two this section already separates: not a misread glyph, which
wants resolution, and not a correctly-read label dropped at an arbitrary neighbour, which wants
locality. It is the one failure a crop removes COMPLETELY, because a crop is handed its coordinate
instead of counting its way to one.

Writing the tests exposed a limit in `drift` worth stating rather than fixing. It measures the bay
as the SHORTEST gap in the set and looks 1.5 bays out, so on a sheet whose bays run 130 to 218pt
the widest pair (1.5 x 130 = 195) falls outside the window. Every drift count in this file is
therefore a LOWER bound, and so is every offset built on one. Widening the threshold would rebase
every drift figure here against runs that never measured it, which is the same reason drift is
reported and never scored.

**And then the error bar arrived, and it eats most of this section.**

Two ingests at a byte-identical, fully logged configuration — `VLM_MAX_TOKENS=4000`,
`GEMINI_THINKING_LEVEL=minimal`, `GEMINI_MEDIA_RESOLUTION=ultra_high`, 3072, same model, same
sheet, same prompt, same commit — scored **25% and 68%**. The footing tag inside those two runs
ran **26% and 95%**. Nothing moved between them but the model being asked twice.

A 43-point spread set-wide, 69 on the tag underneath it, is WIDER THAN EVERY EFFECT THIS SECTION
CLAIMS TO HAVE MEASURED. `minimal` beating `low` was 12 points. `media_resolution` as "the largest
single move in this file's history" was 20. The four-rules change, the count rule, the grid-naming
rule — every one of them is a single run against a single run, and every one of them is smaller
than the noise. They are not refuted; they are UNSUPPORTED, which is a different and more
uncomfortable thing: the experiments were never powered to see what they reported.

What survives is what was never a between-run comparison:

  * The mechanical facts, which are properties of code and APIs rather than measured effects —
    Gemini's 3072 cap and its fixed per-part image token budget, `thinking_level` replacing
    `thinking_budget` with omission at the TOP of the scale, the prompt heading leaking into 25 of
    40 answers, the citations that name a chunk which cannot support them.
  * The failure SHAPES, which are observations INSIDE one description rather than differences
    between two: thirteen of fourteen column misses carrying the right thickness and only the
    section wrong; seven of ten footing misses sharing one column-line offset. Those are
    structural claims about a single run's own misses, and a coin flip does not produce them.

What does not survive is any sentence of the form "configuration A scores better than B" on n=1.

`--label` is the repair, and it is the one thing the harness cannot work out for itself: `VLM_*`
is read by the WORKER at ingest and the chunks carry none of it, so only the person running the
ingest can say what configuration produced it. Copy it off `_report_settings` in the worker log,
pass it to the benchmark, and two ingests sharing a label are the same experiment repeated.
`runHistory` then reports the spread between them as an ERROR BAR — printed FIRST, above every
other history line, because it bounds what all of them may claim — and names the widest TAG
separately, since the set-wide number averages the variance away exactly where it is worst. A
wrong label is worse than no label: it manufactures a measurement rather than merely lacking one.

The size of that spread is itself the next question this pass has to answer. Forty cases against
one description is a small sample of a stochastic generator, and the fix is more ingests per
configuration rather than more configurations — which is the opposite of how every experiment
above was run.

The two survivors then turned out not to be independent of each other, which is the fifth time a
measure here has read one failure as another and the first time two of them did it to the same
cases at once. Re-scoring the 68% corpus (identical project, identical tallies, identical drift
list — `temperature: 0` means a re-score of one corpus is arithmetic, not a sample) printed both
gates on the column tag, two lines apart: "3 of those 6 are the SAME offset — 1 row line down",
and then "10 of its 11 misses carry the right thickness and miss only the section". Those are the
SAME three answers. Row C's columns are HSS8X8 where row F's are HSS6X6 at the same thickness, so
"took the value one row line down" and "read 8X8 as 6X6" predict the IDENTICAL string at 2/C,
4.6/C and 7/C. The report offered each as independent evidence for a different mechanism, and the
two mechanisms want opposite fixes — a crop for the enumeration, resolution for the glyph.

The tie-break is the misses the other hypothesis cannot reach, and here it is one-sided. That same
substitution appears on four more misses (2/B, 8/B, 8/C, 9/C) where NO neighbour holds what was
said, so displacement is not available as an explanation at all; no drifted miss needed an offset
that a substitution could not produce. The misread has evidence of its own, the offset has none,
and the three ambiguous cases belong to neither.

`componentSwap` decides it per miss: the single edit that turns one label into another, or null
for two edits, no edit, a hedge, or a label with no parts. Only misses it CANNOT explain vote on
an offset. The asymmetry is the point — a footing mark is atomic, so `F3` for `F4` has no
substitution to be confused with, and the seven-of-ten footing offset this function was written
for stands exactly as it did. On a compound label over a sheet with this few distinct sizes, an
offset is close to unprovable, and the report now says that in the place it used to assert one.
When neither side has a miss the other cannot account for, it says that too rather than picking.

Read that against the error bar rather than beside it. The error bar bounds what a comparison
BETWEEN runs may claim; this bounds what a shape WITHIN one run may claim, and those shapes were
listed above as the things that survived. One of them still does — nine of eleven misses one edit
from their truth, always toward 6 (8X8 read as 6X6 nine times, 10X10 as 16X10 once, never the
reverse) — and it is a glyph collapse, which is the resolution argument the crop was always for.
The enumeration error is not in evidence on this tag. It is in evidence on the footings, where the
labels cannot confound it.

None of that run is a new measurement, and the reason is worth keeping: it was invoked without
`--label`, so the repeats group was empty and the ERROR BAR line — the one thing that would bound
every number above it — did not print. The flag is the whole of what the previous commit added,
and a run without it is another single point on a scale nobody has calibrated.

`vlm.crops(page)` is that lever's geometry, and nothing more — one display-space rectangle per
grid intersection, labelled `<column>/<row>` off `grid.py`, with no model call and no rendering.
On the sheet measured here it is 187x223pt against a 3024x2160pt page: 0.6% of the area, so the
same 3072px ceiling that buys 73 DPI on the whole sheet buys roughly 990 on a crop. The size is
`VLM_CROP_BAYS` (0.6) times the MEDIAN bay per axis, and median rather than minimum is load-
bearing: the columns here are 130 to 218pt apart, and sizing every crop off the 130 cuts the
furthest footing label (83.7pt out) from the crop that exists to carry it. The minimum bay is the
right unit for `drawing_eval.mjs`'s drift annotation and the wrong one for this.

The second thing a crop buys is not resolution at all, and it is the half the DPI argument keeps
hiding: the model is no longer asked WHERE the grid is. The measured failure is a label read
correctly and placed one bay off — five of seven footing misses in one run — and the bubbles that
would settle it are at the sheet's edge while the intersections are in the middle, so a
higher-resolution whole-sheet image makes that worse rather than better. The crop's label comes
off the PDF's own geometry and is handed to the model as given.

Which is exactly why the grid's NAMES had to be got right first, and Phase B found they were not.
`grid.bubbles` reports DISPLAY coordinates, so on a /Rotate 90 sheet the numbered lines share a
display x and `axes` files them as the ROWS: the labels stay correct and the two axis names swap.
That was survivable while the generator was the only reader — a case asked about "column line B"
and derived its answer at the same point, self-consistently — and it stops being survivable the
moment a label is handed to a model as ground truth, because "B/2" for an intersection the
drawing calls 2/B is then our own error, agreed on by both readers of `grid.py` at once. Geometry
cannot break that tie, so the CONVENTION does (`grid.transposed`): column lines are numbered, row
lines are lettered, applied only when one axis is entirely numeric and the other entirely
alphabetic, and never otherwise. The fix belongs in `intersections` and NOT in `axes`, which was
the first attempt and was wrong in a way worth recording: the two dicts hold different
coordinates — an x per column, a y per row — so swapping them does not rename the axes, it
reflects the whole grid about its diagonal. A transposed sheet assembles its point the other way
round instead.

`drawing_truth.py --crops [--against set.json]` prints the dump and checks it: every crop centred
on the set's own `intersectionPt`, every `labelDistancePt` inside its crop, every intersection the
set asks about present. It exits non-zero on a disagreement. That check is worth stating carefully
— both sides read `grid.py`, so it cannot catch a grid they are wrong about together. That blind
spot is still `--explain` plus one person looking at the sheet.

**Phase C** is `VLM_CROP=intersections`, and it REPLACES the whole-sheet pass rather than joining
it. `describe_crops` cuts one crop per grid crossing, sends them in batches of `VLM_CROP_BATCH`,
and assembles the answers into exactly the `At 4/B: footing F12, column HSS8X8X3/8.` lines the
sheet prompt asks for — identical on purpose, because `grid_coverage` counts those lines,
`split_description` splits on them and `drawing_eval.mjs` scores what the chat makes of them, so
a crop run and a sheet run have to be directly comparable or the experiment measures the format.
There is no `both` mode: a whole-sheet description writes `At 4/B:` lines too, so running both
would put two accounts of one intersection into one corpus with nothing to say which retrieval
should surface — and it would move two variables at once in the only experiment that can say
whether cropping works at all.

Two things it removes STRUCTURALLY, which is a different claim from scoring better and the only
kind this section is still entitled to make at n=1. The model is never asked where it is: the
coordinate is handed to it, and the prompt says outright never to infer it, never to correct it,
and never to second-guess it from a grid bubble visible at a crop's edge — a small window shows
bubbles that may belong to another line. And the GRID'S NAMES come from `grid.intersections`
rather than from a reply, which closes the failure that leaves nothing to see: one description
got the pairings right at three consecutive intersections and labelled the whole row with its
neighbour's letter, costing 14 of the eval's 40 questions and reporting as abstentions. No reply
can do that here. The header claims no DIRECTION either — "Column lines: 2, 4, 4.6" and not
"left to right" — because the order is derived and on a rotated sheet the display axes carry each
other's names, so a directional claim nothing verifies would be a fresh fabrication of exactly
the kind this pass exists to remove.

What it ADDS is one failure mode, and it is the one that would be worst here: alignment. A
drifted sheet-batch answer gives a page the wrong discipline; a drifted crop answer puts a real
footing mark at an intersection it does not belong to — the precise failure the mode exists to
remove, reintroduced by the mechanism meant to remove it. So the model echoes BOTH the index and
the coordinate and `parse_crop_batch` checks both: the index says which image, the coordinate
says which intersection the model thought it was, and either alone can drift in silence. An
index outside the batch is discarded, an index answered TWICE discards both answers rather than
the later one (two answers for one image means neither can be trusted, and keeping either is
choosing a wrong placement at random over an honest gap), and a coordinate disagreeing with the
one its index was given is discarded. Every discard becomes an ABSENCE. A crop that went
unanswered is retried once on its own, but only when a batch's worth or less is missing — more
than that is the reply FORMAT failing rather than any one crop, and asking again one at a time
would buy twenty more images and the same silence. The sheet reader draws the line in the same
place for the same reason.

The cost is the reason it is off by default, and the log says it on every page. The sheet pass
sends ONE image; this sends one per intersection — 24 on the sheet measured here — and on Gemini
each image part carries its own `media_resolution` budget, so batching saves round trips and NOT
image tokens. That is roughly 24x the image spend per page, for every page of a document.
`VLM_CROP_MAX` (60) refuses a page whose grid would cost more than that, names the number in the
refusal, and falls back to the whole-sheet pass; so does a page with no orthogonal grid, and so
does a reply nothing survived. One answer to all of them, because a page still deserves the
description it would have had before this existed.

`render_crop` is where the resolution argument is finally cashed, and the arithmetic is the whole
case for the mode: the provider's cap is on the IMAGE, so the question is never how many pixels
are sent but how much DRAWING one budget has to cover. A 190x220pt crop at the same ceiling as a
3024x2160pt sheet is the same spend on 0.6% of the area — roughly 990 DPI against 73. It keeps
the vector-text gate for the same reason `render` has one: a scan is already fixed at its own
resolution and there bigger is empty pixels at full price.

The illegible rule is at its most dangerous in this mode, because the crops look alike. Answering
one size five times in a row is what filling in a count looks like, and the prompt names that
signature rather than just forbidding the behaviour. Its examples had to be SYNTHETIC for the
third time in this file, and the test caught it on the first run:
`test_the_prompt_never_seeds_an_answer_from_the_sheet_under_test` fired on `F9` and
`HSS8X8X3/8` — this sheet's majority footing mark and its majority column size, i.e. the two
labels the majority-class baseline guesses and scores 32% and 52% with. A model falling back on
the prompt's own examples would have produced precisely the frequency prior the benchmark exists
to punish, and the run would have scored the prompt.

The grid check then ran on the real PDF and passed — 27 crops from 9 column lines and 3 row
lines, every one centred on the set's own `intersectionPt`, every `labelDistancePt` inside its
own crop, 22 of the 27 asked about by the set, 0 problems. It also said something the summary
line does not: columns 1 and 3 are real grid lines the set barely covers, because the generator
REFUSED those cases, so the crop pass will describe five intersections the eval cannot score.
That is not a fault in either side — it is the jitter test doing its job — but a coverage number
from a crop run should be read against 27 and a score against 22.

And the check passed while missing the question that decides whether any of this works. It asks
"is my label inside my crop?" A crop exists to stop a model answering 2/C with row F's member
size, so the question that matters is "is anyone ELSE's label inside my crop?", and the two can
have opposite answers. On this sheet they do, everywhere: all 22 intersections have a label that
can reach a neighbouring crop.

The arithmetic is short and it is not a sizing bug. A crop must be big enough to hold its OWN
furthest label, which here is 83.7pt out, so a clean separation needs every grid gap above
167.4pt. The tightest are 129.9pt (columns 4.6 to 4) and 137.2pt (rows C to F). No value of
`VLM_CROP_BAYS` satisfies both constraints, because they pull opposite ways: below about 0.55 the
furthest footing label falls outside the crop that exists to carry it, and at 0.6 the crop is
222.8pt tall on a 137.2pt row gap. Rows C and F therefore OVERLAP by 85.6pt, and F's crop begins
25.8pt from C's intersection while every label on this sheet sits 47pt or more out.

Rows C and F are exactly the pair the 68% run confused — 2/C, 4.6/C and 7/C each answered with
row F's size, the three misses `componentSwap` could not attribute. So the crop does NOT separate
them geometrically. The prompt's rule that a neighbour's label is not yours to report is the only
thing that can, which is a much heavier load than it was written to carry, and instruction is
precisely what the whole-sheet pass already failed at.

`_report_crop_overlap` prints this and deliberately never fails. The condition is unsatisfiable
on this sheet, so exiting non-zero would block a run that is as good as the geometry allows; what
the line buys is knowing which pairs to suspect before the run rather than after it. The median
bay earns a second look here too: the row axis has only TWO gaps, 234 and 137.2, so the median is
their mean and the crop is sized between a gap it clears and one it overruns. Median was chosen
so the furthest label stays inside its crop and that reason still holds — it simply guarantees
the tight pair overlaps on a bimodal axis.

None of which says it works. A 43-point error bar at a fixed configuration is wider than every
effect this section has ever claimed, so a crop run scoring 80% proves nothing next to a sheet
run scoring 68%, and the column tag's 43% is inside the noise by itself. The comparison this mode
needs is three to five labelled ingests of `VLM_CROP=off` and the same again at
`intersections` — `--label "off+minimal+4000"` against `--label "crops+minimal+4000"`.

The prediction worth writing down in advance, now that the geometry is known, needs a
DISCRIMINATOR rather than a direction, because the overlap above gives the obvious outcome two
readings. The 8X8-read-as-6X6 substitution is a glyph collapse at 73 DPI and should largely
disappear at 990. If it persists, that is not by itself "cropping does not help": look at WHERE.
Confined to the C and F rows it is contamination, since those crops share 85.6pt of drawing and
the answer is a marker at the intersection or a tighter window that accepts clipping a label;
spread evenly across pairs that do NOT overlap — 8 to 7 at 218pt, 6 to 4.6 at 194pt, and every B
row, which shares nothing with C — it is resolution, and cropping has been falsified as the fix.
The footing tag, which already reads at 73 DPI, has nothing to gain and can only be hurt by a
crop that cuts a label out, so a drop there points at the window before anything else.

**And then it ran, and the prediction held — the first time in this file an advance prediction
has.** `VLM_CROP=intersections` on the same sheet at `minimal` + 4000 + `ultra_high`: **98%**, 39
of 40, with **zero wrong, zero off-target, zero invented, zero hedged** and one abstention. The
column tag — the number this whole section has been chasing since the beginning, stuck between
14% and 43% through every configuration and never once beating its 52% baseline — scored
**21 of 21**. The log confirms the mechanism in one line: `993 DPI reaches the model against 73
for the whole sheet`.

The 8X8-read-as-6X6 substitution is GONE. Nine occurrences in one direction in the run before it,
none here. That was the narrow falsifiable claim written above before the run, and it is the only
prediction in this file that was stated in advance, was capable of failing, and did not. The
discriminator behind it never had to fire.

The C-to-F overlap did not bite either, and that is worth recording because the risk was real:
those two crops share 85.6pt of drawing and rows C and F were the exact pair the 68% run confused,
yet not one answer crossed between them. The handed coordinate plus the prompt's rule that a
neighbour's label is not yours to report carried the load the geometry could not.

What the run does NOT say, and the distinction matters more here than anywhere else in this
section. It is n=1, and the error bar above is 43 points. The defence is not the score — it is
that the score is not where the evidence is. A 43-point spread was measured across runs that each
still produced five to eleven WRONG answers; this run produced none. Every miss bucket emptying at
once is a WITHIN-run observation, which is the category this file already established as the one
that survives a single sample, and it is not something a lucky draw from the old distribution
produces. The claim is "the failure mode this section spent its whole history on is absent", not
"cropping is worth 30 points".

The honest boundary is narrower still, and it is not a caveat about confidence. **The crop pass is
not better at reading drawings. It is better at this SHAPE of question**, because the system hands
it the coordinate out of the PDF's own geometry — which is legitimate (production asks "what is at
2/B" and the pipeline can derive 2/B the same way) and is also the whole trick. A question the
grid cannot locate gains nothing, and the crop description is strictly NARROWER than the sheet
pass: it holds a grid header and one line per intersection, and nothing at all about what lies
between them. Everything this pass ever wrote about layout is gone. `retrieval_eval.mjs` is where
that would show, and its set still carries a dead `projectId`, so the regression is currently
unmeasured rather than absent. That is the next thing to check, ahead of any further crop work.

The run also spent the benchmark, and `saturation` now says so. With no wrong, off-target,
invented or hedged answer anywhere, the only headroom left is one case — 2.5 points on a 40-case
set, against a measured 43-point spread. Nothing a future change does can be demonstrated through
a gap that small in either direction, so a run scoring 95% next time is not a regression and one
scoring 100% is not an improvement. A benchmark that has been beaten has to say so, for the same
reason every other gate here exists: the report must not let someone keep quoting a number it can
no longer earn. The next measurement needs a harder SET rather than a better pipeline —
regenerate against all 27 intersections the grid actually has rather than the 22 that survived the
jitter test, emit `sheetLabels` while doing it, and add a tag this pipeline is not already built
to answer.

Re-scoring that corpus printed the saturation line for the first time, which is how the wording
got checked: it read "1 of 40 case". The plural belongs to the DENOMINATOR, and the version that
reads correctly when one case is left is exactly the version that reads wrong there — a bug the
test could not have had, because the test asserted the sentence's claims and not its English.
It now asserts the phrase.

Cost, measured rather than estimated: 27 images in 5 calls, about 60 seconds of wall clock, for
ONE page. The sheet pass sends one image. That is the trade in full — it buys the column tag and
it is not a default, it is a per-sheet decision for structural plans with a grid, and a 400-page
set is a different order of spend entirely.

Its usage kind is `vlm`, and that has to exist in THREE places or the pass fails in a way that
looks like nothing: `usage.KINDS`, the `UsageKind` Prisma enum, and the `@cdip/shared` union the
dashboard labels from. It did not, first run — and the cost was not a missing dashboard row.
`usage.record` raised on an unrecognised kind from INSIDE the model call, after the request had
gone to the API and come back 200 OK twenty-six seconds later, so `complete()` caught it and
returned None: a description bought and discarded to report a typo in a constant. That guard is
now a log line, because this module's own contract is that accounting never breaks the pipeline
and every other failure in it already honoured that. `workers/tests/test_usage.py` asserts both
halves — an unknown kind does not raise, and `KINDS` is checked against the enum text itself so
the vocabulary cannot drift again. (It already had: `rerank` was in the enum and missing from
the shared union, so reranker spend reached the dashboard with no label.)

**The crop mode had never run on a client's drawings, and the reply parser could erase a correct
reading.** An accuracy review against the client's RFI_002 set (S2.105 structural, A3.01
architectural, 36x24) found four defects, none visible in any score, because every benchmark in
this section ran on sheets drawn the way `grid.bubbles` expects:

  * `crops()` read `grid.bubbles`, whose 30-45pt window saw NO grid on sheets whose bubbles are
    27pt and 18pt — `VLM_CROP=intersections` logged "no orthogonal grid" at INFO and ran the
    whole-sheet pass on every page. It also refused secondary labels (`C.1`, `B1.6`). Both the
    vision pass and `drawing_truth.py` now read `grid.page_grid` — the styled reader the RFI grid
    check already used, taking the LARGEST single style rather than pooling two grids on one
    sheet (pooled, `axes` keys by label and two different lines "6" collapse to one position).
    A sheet whose axes differ in style falls back to the old pooled reading.
  * Reading secondaries made the cost gate refuse the sheet instead: S2.105 is 48 primary
    crossings and 360 in all. `crop_plan` now drops secondary lines FIRST when over
    `VLM_CROP_MAX`, crops the primaries (sized off the PRIMARY bay — a secondary's gap would cut
    a primary crossing's own labels out), warns, and writes a line into the description naming
    the undescribed lines, because the chunk is all the chat sees and a question about 4.3/C
    must read "not described", never "nothing there".
  * `_CROP_LINE` matched only the prompt's own example. `footing: F9` — the commonest variation
    — captured ": F9", refused it as prose and stored "nothing legible": a correct reading
    turned into a claim of absence, silently, since the line still counted as answered (and
    `grid_coverage` counted it as covered). Bold, bullets, backticks, `=`, `;` and a dash after
    the coordinate were each a way to lose a batch. Alignment (index + coordinate) stays exactly
    as strict; only the punctuation is forgiven.
  * Values with a space were all refused, including `PC1 (-1'-0")` (S101P's pile cap over its
    elevation — a plausible share of that sheet's 11 pile-cap abstentions) and `C-6 (14 x 30)`
    (the client's column mark over its size). A trailing parenthetical of numbers is now kept
    beside the mark; one of WORDS ("(illegible)") is still a hedge and still refused.

And a batch where every crop aligned and none carried a value now falls back to the whole-sheet
pass instead of storing "nothing legible" at every crossing of a structural grid — that shape is
far likelier to be a reply the parser misread than a drawing with nothing on it.

The first real run on that sheet then failed a new way, and the log said exactly how:
`CLAUDE_THINKING='on'` with `VLM_CROP_BATCH=20` — two of three batches came back
`stop_reason=max_tokens` holding nothing but a thinking block, 8 of 48 crossings were answered,
and the retry rule reported "the reply FORMAT" and gave up. The global switch is set for the
chat and the vision pass inherited it. `_ask_crops` now returns None for a call that wrote
NOTHING (distinct from a reply whose lines failed alignment), and such a batch is retried whole,
once, with thinking `off` — reading a mark in a close-up is perception, not reasoning.
`VLM_THINKING` is the stage's own switch so `off` can be the first attempt; `crop_budget` grows
with the batch (1500 was sized for batches of 6); a page with under half its crossings answered
falls back to the whole-sheet pass; and crossings that got no reading are named in the
description, for the same reason skipped secondary lines are.

With that fixed the run answered 48 of 48 crossings — and the chat answer built on it was still
wrong in ways only the PDF could show. `scratchpad truth.py` (every `C-n`/`SR-n` in the text
layer, assigned to the grid crossing that OWNS it, secondary lines included) scored it: of 19
primary crossings that carry a mark, about 7 were right; 5 got another crossing's mark, 4 were
missed, and most of the other values were marks standing on the SECONDARY line beside the
primary one (C-14 on 2.3/B reported at 2/B, C-30 on 3.4/F-H reported at 3/F-H). On this sheet
most columns stand on secondary lines, so dropping secondaries to fit `VLM_CROP_MAX` puts their
marks inside primary crops with nothing to say they belong elsewhere. Three repairs, none of
which addresses that last point: each crop image is LABELLED beside the picture
(`llm.complete(image_labels=…)`) instead of being counted to in a run of 20 look-alikes; stud
rails and other marks go in an optional `other` field (the model had filed SR-8 under "footing" on
a level-5 forming plan); and the description states which way the lines run in DISPLAY space,
because "column lines" is `grid.transposed`'s naming convention and the chat read it as
"vertical" on a sheet whose numbered lines are horizontal. The honest conclusion for a
schedule-marked sheet like this one: the marks AND their positions are in the text layer, so the
pairing can be computed from geometry with no model at all — and it now is.

**`workers/src/gridmarks.py` places marks by geometry, no model** (`GRID_MARKS_ENABLED`, default
ON). Every mark-shaped word (`MARK`: a short schedule mark or a printed member size, deliberately
generic rather than one sheet's vocabulary) is assigned to the grid crossing it is PRINTED nearest
to, over the FULL grid including secondary lines (`grid.page_grid`). It is assigned only when that
crossing wins by `MARGIN_PT`; a mark about equally near two is written as BETWEEN them and given
to neither; one further than `MAX_PT` from every crossing is a schedule row, not a grid mark. The
size printed under a mark (`C-6` over `(14 x 30)`) is matched by POSITION — directly under,
overlapping — because the first version took "the next line of the block", the client's sheet
numbers its lines in no visual order, and C-13 came out with C-6's size. A mark the text layer
draws twice is kept once, preferring the copy that carries a size. The page is read for marks
FIRST and the grid scanned only if any exist (the scan is 0.3-2.3s on the client's sheets; a notes
page costs 5ms). It stores `kind="gridmarks"` chunks — `split_description(kind=…)`, the
explanation line repeated on every piece — which DO enter `chunk_identifiers` (every mark is
verbatim sheet text), are skipped by the RFI checks (they read only `kind="text"`), carry a "grid"
chip in the chat, and get their own prompt rule: most reliable source for "what is at X/Y",
placement only, never pick a side for a "between" mark, take direction from the sheet's own
"Drawn vertically/horizontally" lines (`grid.orientation`, now shared with the crop pass). On
S2.105 it matched the drawing at every crossing checked by eye where the crop pass had been wrong
(5/B C-1, 4/F C-1, 5/G C-29, 4/E C-13 + SR-4). Its blind spot is stated in the chunk itself: a mark
drawn away from its column with a LEADER LINE is placed where it is printed. It also answers the
drawing eval's questions by the same rule the generator derives them with, so set
`GRID_MARKS_ENABLED=false` when benchmarking the vision pass, or the eval measures this instead.

A schedule printed INSIDE the grid is not a set of marks (`gridmarks.schedule_rows`): three or more
DISTINCT marks of ONE family (P-30, P-36, P-36A, P-42), left-aligned, each within 2.5 line heights of the next,
are a table's Type column and are skipped. UT Law S1.101's pier schedule sits at 1.4/D, was listed as three
piers there, and the 30 Oct paid review raised it as "1.4/D shows P-30, P-36 and P-36A" — the second confirming
round's only false finding. A label stack under one column mixes families ("C-5" over "HSS8X8X1/4" over
"SR-8") and stays; so do one family's marks a bay apart. Over all 648 Leland + UT Law pages it drops only
schedule, legend and index columns. Stored readings are written at ingest; `python src/refresh_gridmarks.py
<projectId>` (workers) re-reads them alone — `db.replace_page_kind` swaps only the `gridmarks` chunks, so text
chunk ids, summaries and RFIs stay, and only the new chunks are embedded (none when `EMBEDDINGS_ENABLED=false`).
In a review a grid-mark reading is WEAK evidence (`rfi_review.WEAK_KINDS`): the server's own nearest-crossing
measurement, never a finding's only support. The confirming run after the refresh raised "Pier label between
grids" on S1.101 — a label printed between two crossings — and kept it Low on that reading alone.

One drawn line can carry TWO names. S2.105 bubbles a horizontal line "2.3" at its left end and
"2.4" at its right end (drawn in two halves with a gap between), and "1.4"/"1.5" the same way.
Read as two lines, every crossing on it existed twice at ONE point, so each mark there was exactly
as near one name as the other and came out "between" them — 13 of that sheet's 29 "between"
marks, while the chat listed them as unplaced. `grid.shared_lines` finds labels within
`COINCIDENT_PT` on one axis, `grid.one_name_per_crossing` names each crossing after the bubble
printed NEARER to it (`page_grid_with_bubbles` carries the bubble centres), and the gridmarks
chunk says in words that the line has two names and which end carries which, so a question about
"2.4/B" is answerable. On S2.105: placed 32 → 42, between 29 → 19. The 19 left are honest — 3.3
and 3.4 are 7pt apart, closer than `MARGIN_PT`. It says nothing about whether two names for one
line was intended; it may be worth an RFI. The crop pass and `drawing_truth.py` do not use it yet.

On a sheet that is not structural the same mark shape is a TAG. A3.01's A4B, S1B and B2 are unit
and room tags, and the chat listed them as "marks printed at intersections" beside S2.105's
columns. The reader cannot know at ingest (it runs before the title block is scraped), so the
decision is made at CHAT time from `pages.discipline`: `gridLabelKind` in `@cdip/shared` (known and
not structural → "tags"; structural, "other" or unscraped → "marks"), which `serializeChunks` turns
into a `labels="tags"` ATTRIBUTE — ours, not a line in the chunk text, which is untrusted quoted
material — with a prompt rule, and which the source chip shows as "grid tags". Page summaries
get the same: `db.pages_with_chunks` now carries each chunk's `kind` and the page's discipline,
`summarize._chunk_tag` emits `kind=` (and `labels="tags"`) exactly as `serializeChunks` does, and
`_SYSTEM` carries the chat's three rules — before this, summaries read descriptions and grid
readings as plain text. Text chunks send the byte-identical tag they always did. The rule exists
twice (`gridLabelKind`, `gridmarks.grid_label_kind`), so both read ONE fixture,
`packages/shared/fixtures/grid-label-kind.json`. A page summary written before this is reused
until its chunks change; re-uploading the document is what refreshes it.

Verified on the client PDF with no model call: S2.105 now plans 48 crops (every 27pt primary
line), and rendered crops at 3/C and 4/D sit on the dashed grid crossing with the column mark
`C-6 (14 x 30)` legible inside. A3.01 plans 72 primary crossings and is refused on cost, loudly.
What this does NOT establish is a score: no labelled set exists for either sheet, and no model
was asked.

A failure is never a failed page. An unavailable provider, a refusal, an empty or too-short
reply all return None and the page keeps everything else it produced — a page without a
description is exactly as good as it was before this existed. A reply under
`MIN_DESCRIPTION_CHARS` is discarded rather than stored, because "I cannot see the image"
written into a chunk would be retrieved and cited as though it described a drawing.

## Source verification chain (never break it)

Answer → chunk_id → page → bounding box → original PDF. Summaries and chat answers reference
chunk IDs; the UI maps chunk IDs back to pages/regions for click-to-highlight.

## Project roles — whose questions the summaries answer

A project is created with a name, ONE OR MORE roles (`projects.roles`, the `Discipline`
vocabulary via `PROJECT_ROLES` in `@cdip/shared`), and a description. The roles are read by
`summarize._system_blocks`, which appends `_role_focus(...)` as a SECOND system block —
the first block stays byte-identical so it keeps its cache breakpoint. The instruction is
about ORDER and DETAIL, never omission: a plumbing reader still needs the structural note
that moves their pipe. Roles never filter extraction, classification, chunking or retrieval.

## Hierarchical summarization — on demand, never automatic

Bottom-up only: page → section → portion → project. Never summarize 1000 pages in one call.
Each level cites chunk IDs from the level below. Summaries are stored as structured JSON with
sources. Use the active provider's batch API for bulk page summaries (`SUMMARY_USE_BATCH`).
Pressing the button first shows a cost estimate (`apps/api/src/summaryEstimate.ts`) that mirrors
the worker's tier structure and prices it at the model `SUMMARY_PROVIDER` resolves to; a model
missing from `RATES` is priced by family rather than at the default frontier rate.

Every tier gets exactly one salvage retry (`summarize._parse_or_retry`): a truncated answer is
re-asked with more room AND a shorter target, anything else gets a formatting reminder. The
rollups share it with the page tier — without it one bad rollup response silently dropped a
whole discipline to `_merge_lower`, which concatenates the level below in place of the summary
the user reads.

**Size and thinking are the user's to choose.** `SUMMARY_DETAILS` in `@cdip/shared` (brief 5 /
standard 8 / detailed 15 / full 25 highlights, each with an overview length) is offered by the
"Generate summary" dialog, priced by `summaryEstimate` (rollup output scales with the point count)
and sent as the job's `detail`; `summarize.DETAIL_LEVELS` mirrors it and `test_summary_controls`
reads the TypeScript to fail on a drift — a dialog promising 25 points over a worker writing 8
would charge for one and deliver the other. The size applies to the ROLLUPS a user reads; page
summaries stay standard because every later run reuses them. Each rollup records its `detail` in
its JSON, the portion remembers `summaryDetail`, and the dialog reopens at the last size used.
`SUMMARY_THINKING` is the stage's reasoning switch (the `RFI_THINKING` vocabulary, via
`llm.stage_thinking`) and reaches batch calls too — which exposed that `_batch_claude` had never
sent a `thinking` field at all, so on Sonnet 5 (adaptive thinking when the field is omitted)
`CLAUDE_THINKING=off` held for direct summary calls and silently did not for the half-price batch
path. Adaptive thinking at an explicit effort now gets output headroom like a budget does.
That headroom can push a call past what the Anthropic SDK allows WITHOUT streaming (max_tokens
above ~21,333): it raises "Streaming is required…" before sending anything, and a raised
`SUMMARY_MAX_TOKENS` + `SUMMARY_THINKING=medium` failed every page call twice and ended the run
"no page summaries". `llm._send_claude` streams any request over `_STREAM_ABOVE_TOKENS` (16,000)
and returns the same Message via `get_final_message()`; smaller calls are sent as before.

Per-run state lives in a thread-local `RunContext` (project, roles, size, thinking), not in module
globals: up to `SUMMARIZE_PORTION_CONCURRENCY` runs share the module at once in separate threads,
and a global set by one was overwritten by the next — its calls billed to another project and
written with another project's role focus. `classify.set_usage_project` had the same global for
sheet reads (parallel `scrape-region` jobs billed each other's spend) and is thread-local too.

**A run survives a dead worker.** Page summaries are written as each answer arrives; the direct
path used to make every call first and write afterwards, so a worker that stopped at page 90 of
100 discarded 90 paid answers. And the worker's `_heartbeat` thread touches
`portions.summaryHeartbeatAt` every `SUMMARY_HEARTBEAT_SECONDS`; `summaryRunRules` treats a
running portion silent for `SUMMARY_STALE_MINUTES` (queued: `SUMMARY_QUEUED_STALE_MINUTES`) as
dead — the list reports it failed with the reason and the button accepts a new run, which reuses
every page already saved. Keyed on the heartbeat rather than the start time, because a large
discipline legitimately runs longer than any fixed limit. Verified by `kill -9` mid-run: 4 of 12
pages survived, the next run summarized the other 8.

The section tier exists to BOUND the portion rollup's input (40 pages → 4 section summaries →
one portion call). It is therefore skipped when a discipline has ≤ `SECTION_SIZE` (10) pages —
`summarize.needs_section_tier` — because `group_sections` yields exactly one group there and the
call would only restate the page summaries before the portion rollup restates them again. A
one-page discipline costs one rollup call, not three.

**Nothing is summarized until a user asks.** Each discipline card carries a "Generate summary"
button → `POST /projects/:id/portions/:portionId/summarize` → the `summarize-portion` job runs
`summarize.run_portion`, which summarizes ONLY that discipline's pages (reusing any page summaries
that already exist, so a second discipline over the same pages is nearly free). The project rollup
is its own button (`POST /summaries/project` → `summarize.run_project`) and combines the portion
summaries that exist. `POST /summaries/rebuild` is the admin full re-run (job name `rebuild` →
`summarize.run`). `portions.summaryStatus` tracks the lifecycle
(`none|queued|running|ready|failed|stale`); a re-scrape that changes a discipline's page set marks
its summary `stale` and keeps the text rather than deleting work the user paid for.

## RAG chat flow

question → HYBRID retrieval → Claude prompt (chunks + inline metadata + chat history) → answer
with cited chunk IDs → map to clickable page links. Claude only ever sees retrieved chunks,
never raw PDFs. Cache frequent retrievals in Redis (the key includes the retrieval mode).
Persist the full exchange to PostgreSQL.

Retrieval is THREE searches run CONCURRENTLY and fused by weighted Reciprocal Rank Fusion
(`apps/api/src/retrieval.ts`, `HYBRID_RETRIEVAL=true`): the dense embedding
(`EMBEDDING_PROVIDER` → Qdrant, filtered by project + optional portion), a Postgres
full-text search over `chunks.text`, and an EXACT identifier lookup weighted 3x. Dense alone cannot separate `S102A` from `S201` — both
are "a structural sheet number" — so every question naming a sheet, a detail or a member size
depended on luck. The FTS side uses the `english` configuration on BOTH the index and the
query (`simple` keeps stop words, so "what is S102A" demands a chunk containing "what" and
matches nothing) and OR's the question's lexemes rather than AND-ing them, building the
tsquery from `tsvector_to_array` so it is injection-safe. A failure in any arm degrades to
the others rather than failing the question.

The identifier arm exists because FTS treats `S102A` as one more word (and `english` mangles
`A-301` into the lexeme `-301`, dropping its leading letter). What counts as an identifier is
defined ONCE, in the `cdip_identifiers()` SQL function — the worker calls it writing a chunk
(`db.replace_page_chunks` → `chunk_identifiers`), the API calls it on the question. A regex
duplicated across Python and TypeScript would drift, and a drift means a question's identifiers
silently stop matching the documents'. The extractor is case-SENSITIVE so prose stays out of
the index; the query side uppercases first so someone can type "what is s102a". The 3x weight
is arithmetic: at 2x an identifier hit exactly TIES a chunk both similarity arms rank first,
and the tie breaks alphabetically.

`RERANK_PROVIDER=cohere|voyage` (`apps/api/src/rerank.ts`, off by default) then widens the
fused pool to `RERANK_CANDIDATES` and lets a cross-encoder that reads the question and each
chunk TOGETHER pick the final cut — the one thing an embedding cannot do, since by the time a
chunk is a vector the question is not in the room. A missing key, a failed call or a malformed
reply all leave the fused order: reranking improves a working system, it is never a dependency
of one. Cohere bills per SEARCH, so `usage.ts` prices `rerank-*` per-million-searches and
rerank.ts records one search as one unit.

`benchmarks/retrieval_eval.mjs` is what makes any of this checkable: it runs a tagged question
set (`retrieval_eval_set.json`) through the REAL `retrieveChunkIds` and reports recall@k and
MRR, per tag. Run it before and after a retrieval change — every claim in this section is
otherwise unfalsifiable. A case says what should come back as `expectedText` (a phrase quoted
off the sheet), `expectedPages` or `expectedChunkIds`; prefer TEXT, because a combined page
number is derived from document order and a re-upload silently repoints every case in the file
at a different sheet while the run still prints a number. That is not hypothetical: a set
marked up from the source PDFs' filenames rather than the combined numbering reported 40% and
20% recall for two configurations that were both returning the right chunk at rank 1. So every
expectation is now checked against the corpus BEFORE the run, and one that cannot match is an
error rather than a reported miss — a benchmark may report bad news, never invent it.

It takes `--project <uuid>` too, and it took far too long to get it. A generated set carries the
`projectId` it was captured against, and the natural way to test an ingest change is a FRESH
project per configuration — so the set ends up asking a project nobody has touched, which does not
error. It returns nothing for every question and reports 0% recall: a number that looks like a
retrieval result and is not one. `drawing_eval.mjs` grew the flag for exactly this and this file
needed it MORE, because its set had been naming a dead project for the whole of the vision work.
The one benchmark that could say whether a change to the CHUNKS hurt retrieval was unrunnable
through every change that rewrote them. `applyProjectOverride` runs BEFORE the placeholder and
one-project refusals, so the flag rescues a stale set rather than being blocked by it, and
`oneProjectOrThrow` refuses a set naming two — recall across two corpora is one number measuring
neither. `main()` is now guarded by the `import.meta.url` check `drawing_eval.mjs` already had, so
the pure functions can be tested without a database, a key and a live Qdrant.

That matters immediately rather than in principle — but NOT in the way the sentence that used to
stand here claimed, and the first run with the flag is what corrected it. `VLM_CROP=intersections`
stores strictly less text about the sheet, so this set was called "where the regression would
show". It is not, and the reason is structural: `processing._extract_page` builds the `kind="text"`
chunks from `chunker.chunk_page` and then APPENDS the description to them. The vision pass has
never replaced a text chunk and cannot. Every note, schedule row, abbreviation and specification on
the sheet is indexed identically under both modes, and those are exactly what this set's questions
ask for, so it would report the same recall either way.

What a crop run can actually lose is narrower: geometry described in prose that is NOT at a grid
intersection — a relationship between two things the grid cannot locate. No set in this repository
asks about that, which means the regression is not merely unmeasured, it is currently
UNMEASURABLE, and saying "run the retrieval eval before any further crop work" was advice that
would have produced a confident null result.

"Build a set asking about non-intersection geometry" was then the SECOND wrong answer, and
capturing one case is what showed why. This harness scores RECALL, which needs a fixed string
sitting in a chunk, and the loss has no such string on either side of it. Ask "what is between
column lines 7 and 8" and the only thing on the sheet to quote is a DIMENSION — text-layer text,
indexed identically under both modes, so the case is markable and scores the same either way. The
version that would discriminate is the whole-sheet description's own prose about that bay, and
that cannot be an expectation at all: it is a stochastic model output with a 43-point error bar
on it, so a set anchored to it would re-measure the generator's variance and call it retrieval.
`expectedChunkIds` is no better, since `replace_page_chunks` mints fresh uuids per ingest.

So the regression is not missing a SET, it is in the wrong HARNESS. It belongs in
`drawing_eval.mjs`, which scores an answer against a truth derived from the PDF rather than a
string fetched from a chunk, on a tag `drawing_truth.py` generates off `grid.axes` — the column
xs and row ys are already there, so a bay question has a ground truth no model is asked for. That
is the same tag `saturation` demanded when it declared the set spent, arrived at from the other
direction.

Running that one case anyway is what found the next gate, and it is this file's oldest shape. It
printed `1 cases · recall@18 100.0%` — the grammar slip `saturation` already paid for once, and
beside it a percentage carrying a precision the set does not have. One case can only ever print
0.0% or 100.0%, and the second reads exactly like a result. `headline` now states the rate's own
STEP SIZE below ten cases — "moves in steps of 100.0 points, because one answer is 1/1 of the
set… it is not a recall FIGURE, it is 1 of 1" — for the same reason the pooled baseline, the dead
`projectId` and the cross-ingest range each needed a line: a number offered as evidence has to be
evidence at the resolution it is printed to. Ten is deliberately generous, since below it one
answer moves the rate further than any retrieval change measured in this repository.

`grid-spacing` is that tag, and it is built. `drawing_truth.py` reads DIMENSION strings off the
page's SPANS rather than its words — `26' - 2 1/2"` is four words and one span, so the word
extractor every other label here uses cannot see it at all — and assigns each to the gap it is
printed INSIDE. Containment rather than nearest-neighbour, because a dimension is not a label OF a
gap: it is written along a dimension line that may sit far above the plan, so its distance from
the two grid lines says nothing and being between them says everything. Only ADJACENT lines are
asked about, since "between 7 and 9" spans a line and the drawing does not answer it either.

Two refusals keep it honest, and they are the same two the label tags have. More than one DISTINCT
dimension inside one gap is refused outright — a structural sheet carries a bay run, an overall
dimension and partials at once, and a question with two true answers is not a question; the same
value written twice is one answer and is kept. And the jitter test moves to the BOUNDARY rather
than the point: widen and narrow the gap by 20pt and the reading must not change, so a dimension
sitting just outside a grid line belongs to whichever side the rounding fell on, which is not an
answer. `adjacent_pairs` orders by POSITION and never by name, because 4.6 sits between 4 and 6
and "10" sorts before "7" as a string.

Why it is the right tag rather than one more: the value IS in the text layer and the ASSOCIATION
is not, which is precisely the footing-mark argument one level up. `page.get_text()` returns every
dimension on the sheet in one run, attached to nothing. And a crop description holds a grid header
and one line per intersection — nothing about what lies between them — so this is the narrowest
question that separates the two vision modes. It is what the retrieval set could not be.

Its first regeneration against the real sheet emitted **no spacing case and, more tellingly, no
spacing REFUSAL** — 40 cases and 14 refusals, every one of them a footing or a column, which is
the old generator's output exactly. Ten candidate gaps producing neither an answer nor a reason is
the signature of a loop that never ran, and here it had not: the commit was on the branch and not
in the checkout being run. A refusal count is a liveness signal as much as a diagnostic, and it is
the only thing in that output that could have said so.

It also exposed a gap the unit tests could not reach, which is why `build` is now exercised
end to end against a PDF made in the test. Every decision `dimension_between` makes was covered
and the LOOP calling it was not, so no assertion in the file could have failed on a loop that
never executed. The synthetic page then found a real bug on its first run: containment on ONE axis
cannot tell a horizontal dimension from a vertical one, so a bay dimension written across the plan
also sits inside every row gap it spans and was emitted as the answer to "what is between row
lines B and C" — a horizontal measurement offered for a vertical distance, derived from the PDF
and therefore carrying every appearance of ground truth. `dimensions_of` now reports which way the
text RUNS (`line["dir"]`, the writing direction) and each axis takes only the dimensions written
along it, the way a drafter writes them. Where that convention fails the case refuses for want of
a dimension rather than emitting a wrong one, which is the direction an error here has to fall.

Run against the real sheet the loop then produced **1 case from 10 candidate gaps**, and the
refusals said why in a shape no unit test had reached. Seven of the eight column gaps reported
"no dimension printed inside this gap" — on a drawing that visibly carries a dimension chain —
while the two ROW gaps each held several. Dimensions were being offered to the wrong axis, and
the cause is the same one `test_region.py` was written for: `get_text` reports in the page's
UNROTATED system. The bbox was mapped to display space and `line["dir"]` was read raw, so on a
/Rotate 90 sheet position and orientation sat 90 degrees apart and the filter was not approximate,
it was EXACTLY INVERTED — every column gap hunting text that runs down the sheet. A `dir` is a
vector, so only the matrix's linear part applies; translating it would move a direction to a
place.

Tests at 0/90/180/270 assert AGREEMENT rather than a fixed answer, and the first version of them
asserted the wrong thing: that a given string stays horizontal at every rotation. It does not —
rotating a page genuinely changes which way its text reads — and a test demanding that is testing
a misunderstanding. The claim is that the two readings describe ONE drawing, so a run called
horizontal has a display bbox wider than it is tall, checked independently of `dir`.

Orientation is also a THIRD state rather than a boolean. A run that is not clearly along an axis
belongs to neither, because forcing it onto the nearer one lets a skewed callout answer a bay
question. `runs_along` is pure and separate for one reason: the threshold's boundary cannot be
reached through a PDF — a page whose text sits at exactly `atan(1/2)` is a floating-point
coincidence, not a fixture — and an untestable branch is how the first two attempts at this
survived their own mutation run.

With the orientation fixed the tag then emitted **nothing at all**, and that is the honest state
of it. Every one of the ten gaps now finds dimensions — the fix worked — and every one refuses for
holding several DIFFERENT ones: `6-4.6` carries `1' - 6"`, `2' - 0"`, `2' - 6"`, `21' - 6 5/8"`
and `145' - 10 7/8"`, which is a bay, three detail dimensions and the overall building length
stacked in one gap. A structural sheet layers several dimension chains at once, so "the dimension
between 6 and 4.6" has five candidate answers and the rule refuses all five rather than picking.

That is the rule behaving correctly and the tag being useless, which are not in tension. The
containment rule assumed a gap holds at most one dimension, and this sheet says otherwise on
every gap it has. What would rescue it is the structure the refusals themselves reveal: a bay
CHAIN lies along one dimension line and has exactly one entry per gap, so the question to ask is
not "which dimensions are in this gap" but "is there a line on which EVERY gap has exactly one
dimension". That is a derivable property rather than a preference — the chain either tiles the
grid or it does not — and it refuses the same way when two lines qualify or none do. It is not
built.

The run also said none of this out loud. "40 cases emitted, 24 refused" read as healthy, and 40
is exactly the footing-plus-column count, so the figure that should have raised the alarm was the
one that looked normal. `tally` now breaks the emitted count down BY TAG and names any tag that
produced zero, because a dead tag is not a smaller set — it is a question the benchmark has
stopped asking, and nothing downstream mentions a tag that is simply absent.

`--project` earned a correction in the same place, because two runs of the generator against two
ingests came back byte-identical and that reads like a broken tool. It is not: this script derives
its answers from the PDF and never opens a database, so the flag STAMPS an id onto every case and
changes nothing else. Comparing two ingests means generating ONCE and passing `--project` to
`drawing_eval.mjs` per run — the generator makes the questions, the scorer asks a corpus. The help
text now says so, since the old wording ("projectId the questions are asked against") invited
exactly the reading that wasted the run.

**The two arms finally ran side by side, one ingest each, and the honest reading is not the
score.** `crops+minimal+4000` scored 98% (39/40, columns 21 of 21, footings 18 of 19, every miss
bucket at zero) and `off+minimal+4000` scored 63% (25/40, columns 9 of 21 and BELOW their 52%
baseline, footings 16 of 19, 8 wrong + 4 off-target + 3 invented). That is a 35-point gap against
a 43-point error bar, so as a set-wide comparison it says nothing. One ingest per arm cannot beat
the spread of asking one model twice, and this file has been wrong exactly this way five times.

What does carry is the MISS STRUCTURE, which is the WITHIN-run category that survives a single
sample. The `off` arm reproduced the documented signature line for line: `componentMisreads`
found 10 of 12 column misses carrying the right thickness and missing only the section (`8X8`
read as `6X6` seven times, `8X8` as `9X9` twice), and `systematicOffset` found 3 of 3 footing
misses sharing ONE offset — one column line over. The crop arm produced none of it, because it
produced no misses of any kind.

And the advance prediction now has its contrast arm, which it did not have the first time. The
discriminator written down BEFORE any crop run said: if the `8X8`→`6X6` collapse persists,
confinement to the C and F rows means crop contamination and an even spread across
non-overlapping pairs means resolution. In the `off` arm it is spread across B, C and F and
across six different column lines — 2/B, 2/C, 4/F, 4.6/C, 6/F, 7/C, 8/B, 8/C — so on a
whole-sheet image it is a resolution failure, exactly as predicted, and at 990 DPI it is gone.
The footing tag also moved the way the prediction allowed rather than the way it feared: 95% with
crops against 84% without, so the crop window is not cutting labels out.

Read together: the claim this pair supports is "the failure mode this section spent its history
on is present in the whole-sheet arm and absent in the crop arm, in the shape predicted in
advance". The claim it does NOT support is "cropping is worth 35 points". Three to five ingests
per arm is still the only thing that would turn the second into a measurement, and both arms are
one.

Two reporting faults surfaced in the same output. The progress line printed `correctget` — `\r`
rewinds without erasing, so "correct" written over "off-target" left the tail of the longer word
behind, reading as a seventh outcome this scorer does not have. `progressLine` pads to the
longest name in `OUTCOMES` rather than to a constant, so an outcome added later is covered too.
And `describeCoverage` told both runs to "check it against the chunker's cap" on a one-chunk
description, which is advice that fires on every healthy run: a 604-token description is UNDER
the 800-token cap, so one chunk is what a split would have produced anyway. It now reads the
chunk's `tokenCount` and separates the two — under the cap it says so and stops, over the cap it
says `split_description` did not run and names the consequence. A warning that is usually wrong
is a warning people stop reading, which is the same failure as a refusal nobody can act on.

Both commands were then re-run, and both produced BYTE-IDENTICAL output — same description
chunk ids, same tallies, same miss list. That is what `temperature: 0` promises and the report
said nothing about it: `rescored` only fires when one corpus scores DIFFERENTLY, which is the
loud case where the harness has moved. The quiet case — same corpus, same score, scored again —
had no line at all, so a full page of analysis printed over a run that added nothing.
`sameCorpusAgain` now says so FIRST: these descriptions have been scored N times before, a
re-score is arithmetic, and **a new sample needs a new INGEST** — the worker re-run so
`replace_page_chunks` mints fresh ids. No amount of re-scoring can stand in for one. A benchmark
that cannot tell a measurement from a repeat of one invites exactly the round that produced it.

The improved coverage line paid for itself in the same output, with a fact nothing had ever
printed: the crop description is **216 tokens** against the whole-sheet arm's **601**. The
better-scoring arm writes a THIRD as much. Every length hypothesis in this section — the 1285
and 2231 token runs, the 307-against-601 puzzle, `VLM_MAX_TOKENS` as "a large lever in a
direction nobody predicted" — was chasing a number that does not decide anything. 216 tokens of
`At 4/B: …` lines beat 601 tokens of prose because of WHAT is in them, not how much.

**The conclusion, stated as a decision rather than a score.** `VLM_CROP=intersections` is the
right mode for a structural plan with a detectable grid, and the evidence for that is the miss
structure plus the advance prediction plus a mechanism that explains both — 993 DPI against 73 on
precisely the compound label that was failing. It is NOT "worth 35 points", and no further
re-scoring of these two corpora can make it so.

What the decision does not extend to: it stays OFF by default. One image per page becomes 27,
about 60 seconds of wall clock per page, so a 400-page set is a different order of spend and this
is a per-sheet choice for sheets whose geometry is the question. And the crop arm's OWN
run-to-run spread is unmeasured — the 43-point error bar was measured on two WHOLE-SHEET ingests,
so it bounds that arm and is merely the best available guess for this one. The argument that it
should be narrower is mechanical rather than measured: the whole-sheet pass asks one call to find
the grid, name it, enumerate it and read it, and the variance compounds across all four, while a
crop pass is handed its coordinate and asked 27 nearly identical small questions. The failures
that produced the 43-point spread — a row labelled with its neighbour's letter, an enumeration
walked off by one, a truncated grid — are structurally unavailable to it. That is an argument,
and it is written here as one.

What is left is not more benchmark runs. It is the `sourceModel` column this file has wanted
since the vision pass began, so a description's configuration travels with it and `--label` stops
being the only record; the gating rule for which pages get crops; and per-document cost
reporting. Those make the decision operable. Another score against a spent 40-case set does not.

**A second sheet arrived, and the first thing it said was that the vocabulary belonged to the
first one.** S101P (GARAGE LEVEL FOUNDATION PLAN - OVERALL, ARCH E1, unrotated) is the harder
SET `saturation` demanded, and against the generator as it stood it produced **zero cases out of
329 candidates** — every footing candidate refused with "nearest label F2 is 444pt away", every
column candidate the same. Nothing was broken. The sheet records the identical fact in the other
notation a drafter has: a MARK keyed to a schedule elsewhere in the set (`PC1`, `C3`) instead of
the value printed at the intersection (`F9`, `HSS8X8X3/8`). Both are exactly what the text layer
cannot hold — `page.get_text()` returns every mark on the sheet in one run, attached to nothing,
and what joins a mark to its intersection is drawn rather than written. The per-tag `NO CASES`
line added one commit earlier is what said so, instead of a healthy-looking total over a set that
asked nothing; it is the first time that gate has paid for itself.

So a tag is now ONE TABLE ROW — `LabelClass(extract, shape, question)` in `INTERSECTION_TAGS` —
because the three things a tag needs were living in three places: an extraction pattern, a
scorer-facing shape, and a question written inline in the emission loop. That was survivable
while one sheet defined the vocabulary and stopped being survivable the moment a second one did,
since a tag whose cases carry another tag's shape is a set that scores the wrong vocabulary while
looking perfectly well formed. `TAGS` and `LABEL_PATTERN` are DERIVED from the table, so a tag
cannot exist with a shape the scorer never receives.

Two new tags, and two rather than one for the pooled-baseline reason this file has already paid
for once: a mark and a section are different answer vocabularies with different majority-class
baselines, and a single tag spanning both describes neither.

  * `grid-colmark` — 15 cases, majority baseline **33%** (C1, C2 and C4 at five each). A
    perfectly flat distribution is the best thing a tag can have: it is the hardest baseline in
    this repository, and the marks are short unambiguous glyphs rather than compound labels, so
    it asks the locality question with the resolution question subtracted out.
  * `grid-pilecap` — 36 cases, majority baseline **81%** (PC1 29, PC2 7). Its SCORE is close to
    uninformative: 19 points of headroom against a 43-point error bar, which is the same
    arithmetic `saturation` uses to declare a set spent. What is worth reading on it is the
    minority-hit count over the seven PC2s. It is emitted WITH that said rather than withheld,
    because the per-tag baseline and minority-hit machinery already report exactly this, and a
    tag nobody generates is a tag nobody can check.

Those counts are what the set became AFTER the failure below. The first version of it emitted
205 cases, and the numbers it reported — 66 colmark cases at a 39% baseline, 139 pile caps at
79% — were the symptom.

`names_its_own_intersection` is the refusal this sheet needed and the first one could never have
revealed. S101P marks its columns C1..C4 while naming its row lines A..H and its column lines
1..19 — so at column line 1 and row line C, the mark `C1` is the same two characters as the
shorthand anyone would write for that intersection. An answer of "C1" is then both the truth and
a restatement of the question, and nothing in the reply separates them: the case would score
CORRECT for a model that read the question and never looked at the drawing. It refuses for the
same reason a label equidistant between two intersections does — not because the DRAWING is
ambiguous, which it is not, but because the ANSWER would be. One case dropped here, at 1/C. It is
deliberately not special-cased to column marks: `F2` at column line 2, row line F collides
identically, and a sheet with an F row would have hit it eventually.

The set is its own file, `drawing_eval_set_s101p.json`, rather than an addition to
`drawing_eval_set.json`. The scorer refuses a set naming two projects, the two sheets have
different tags with separate baselines, and a combined file would report one number over two
corpora. `TestTheCheckedInSet` is parametrized over every `drawing_eval_set*.json` instead of
naming one, so a second set is validated by the same four rules as the first rather than being
the unchecked one sitting beside it — including, now, that no case answers with its own
intersection's name.

**And the sheet is a counter-example to the crop decision above, which is worth more than the
cases are.** It has **152 grid intersections against `VLM_CROP_MAX`'s 60**, so
`VLM_CROP=intersections` refuses the page outright and the whole-sheet pass runs instead — the
mode concluded right one section earlier does not engage here at all. Forcing it would be worse
than leaving it off: `--crops --against` reports **83 of the 152 crops do not contain their own
label**, because the bays are tight enough to size a crop at 111 x 122pt while the marks sit
58-91pt out from their intersections, and 144 of 146 intersections have a label that can reach a
neighbouring crop. The crop decision was reached on a sheet with 27 intersections and generous
bays; this is the first measurement of how narrow that geometry was. The gating rule listed as
pending work is therefore not a detail of productionisation — it is the difference between a mode
that helps and a mode that silently does not run.

**And then the set ran, scored 74%, beat its baseline on both tags — and was not a measurement
at all.** 205 cases, 152 correct, `grid-colmark` 52% against a 39% baseline and `grid-pilecap`
85% against 79%, zero invented, zero hedged, 99% coverage. Every gate in the report was content.
The set was broken, and it was broken by the commit that added it.

Sixty-six colmark cases were derived from TWENTY-FOUR distinct physical marks. One `C2` sits
25pt from 9/E, and the set made it the expected answer at 9/D, 10/E **and 10/D — 91pt away**.
`MAX_LABEL_PT` is 100, nothing else was near, so every intersection that could see that mark
claimed it. 164 of the 205 cases asked about a mark belonging somewhere else, and the drawing
leaves those intersections unmarked, so the benchmark asserted a column mark where there is none
and scored the model WRONG for disagreeing. That is the one thing this file says a benchmark may
never do, committed by the file that says it.

`MAX_LABEL_PT`'s own comment names the assumption it broke: "comfortably more than the offset a
drafter uses and comfortably less than the spacing between grid lines". The first half still
holds. The second was a property of ONE SHEET — bays of 130-218pt — and S101P has row lines D and
C 40.4pt apart and nine column pairs 50-64pt apart. A constant cannot express that rule, because
the rule is about the grid and not about the sheet.

The jitter test could not catch it and never could have, which is the part worth keeping. It asks
whether the READING is stable — move the intersection 20pt and does the nearest label change —
and a lone mark with no competitor is perfectly stable seen from every intersection within
100pt of it. Stability is not ownership. The missing question is the CONVERSE, and it is the one
`--against` already learned to ask about crops from the other side: not "which label is nearest
this intersection" but "is this intersection the one that label belongs to".

`owning_intersection` asks it. A label answers a case only when that case is the label's own
nearest intersection, by a margin of one `JITTER_PT`. The margin is a MARGIN and not another
jitter loop, and that distinction is what makes the rule usable rather than total: jittering the
label 20pt in eight directions demands the runner-up be some 40pt further off, which on a grid
with 52pt column spacing condemns every mark on the sheet — a drafter writes the mark 25pt from
its own line and 55pt from the next, and no reader finds that ambiguous. Jitter is right for the
INTERSECTION, whose position is inferred from bubbles and genuinely uncertain; a label's position
is read straight off its own bbox, so the question is only whether the two distances are far
enough apart to mean anything.

The set went from 205 cases to **51** — 36 pile caps and 15 column marks, each from its own mark,
one mark one question, asserted as a test rather than checked by hand. The colmark baseline fell
from 39% to 33% and its distribution came out flat, which is what a tag looks like when the
mis-attributed cases stop stacking onto whichever label happened to be nearby.

The miss list is what should have raised the alarm before any of this analysis, and it is worth
recording how it read. The misses were structured BY ROW: all 26 C2 cases missed and no others of
their kind, every row-D case answered C1, every row-E case answered C3, ten of the row-C pile
caps answered PC1. That is exactly the shape of `systematicOffset` — a whole row walked one line
over — and it is ALSO exactly the shape of a truth attributed to the wrong row. The two are
indistinguishable from the score, and the report has no gate that separates them, because every
gate here assumes the set is right. A row-shaped miss pattern is now the first thing to check the
GENERATOR against, not the model.

**What this costs the rest of this section is not yet known, and that is the honest state.** The
first sheet's set has not been audited under the new rule, and cannot be here: it needs its PDF,
which this repository does not carry. What can be said from the set itself is that it is closer
to the line than is comfortable — `labelDistancePt` runs 43.1 to 83.7pt with a mean of 54.3,
against a closest intersection separation of 129.9pt, so a typical case clears the margin by
about a point and the furthest label is inside the radius of its neighbour. Regenerate it against
`10.pdf` with this commit and compare: if cases drop, then the 98% crop run, the 63% sheet run
and the conclusion drawn from them were scored against a set with mis-attributed answers, and the
miss structure those numbers rest on has to be read again. Until that is done, treat the
comparison as unverified rather than wrong.

**The corrected set then ran and the report called its own fix a scorer bug.** Same corpus
(project `d1d09f2e`, the same three description ids), 74% under the 205-case set and 88% under
the 51-case one, and `runHistory` printed *"ALARM: the same descriptions have scored 74% and 88%.
temperature: 0 means same answer out — so this is the SCORER or the chat path changing under the
set"*. Nothing was wrong with the scorer. The SET had changed, and the report had no way to know,
because a run was keyed on its description chunk ids alone — the identity of the CORPUS — while
every line built on that key spoke about "this set" as though a set were a constant. It is not:
regenerating under the ownership rule dropped 154 cases and re-derived the truth on the
survivors. Right that something moved, wrong about what, which is worse than silence — it sends
someone hunting a bug that is not there, in the one place the report is trusted most.

`setFingerprint` is the missing half of a run's identity: a hash over each case's tag, question
and EXPECTED answer. The truth is in it deliberately, because a set can keep every question and
change what counts as right — which is exactly what the ownership rule did — and a run scored
against the old answers is not a sample of the new set. The `projectId` is NOT in it, because
`--project` repoints a set without changing a question, and two ingests asked the same questions
are the comparison this whole file exists to make. Every history line is now scoped to runs
sharing the fingerprint, the ones that do not are named and excluded in a line of their own, and
a record written before this existed is LEFT OUT rather than assumed to match — an unknown set is
not a matching set, and assuming otherwise is how the false alarm printed.

That is the seventh time a measure here has read one situation as another, and the first time the
misreading was of this file's own repair.

**On the crop arm's 60%, which is not a result either.** It was scored against the 205-case set,
so it is the same broken measurement as the 74%. What the worker log says about it matters more
than the score: `answered 152 of 152 intersections, 90 with a value`. Sixty-two crops returned a
line and NO value — the illegible rule behaving exactly as written, on intersections the drawing
genuinely leaves unmarked. The broken set demanded a mark at 164 of them. So the crop arm said
"nothing is marked here", which is true, and was scored ABSTAINED 68 times for it. A benchmark
that invents a truth does not merely add noise; it penalises precisely the behaviour the rest of
this file asks for.

Re-scoring that corpus against the corrected set costs 51 chat calls and no ingest, and the
prediction worth writing down BEFORE it, with its discriminator: the whole-sheet arm scored the
colmark tag 10 of 15, and its five misses are ALL FIVE of the C2 cases — C1 five of five, C4 five
of five, C2 zero of five, with the substitute (`C3`, four times) coming from a mark no nearer
than 130pt when the truth sits 25pt away. One label class absent from an otherwise clean tag is a
WITHIN-run shape, the category that survives n=1. If the crop arm reads those five, that is the
same signature as the first sheet's `8X8`-read-as-`6X6` disappearing, on a different sheet and a
different vocabulary. If it misses them too, cropping is not the lever for this failure and the
next place to look is whether the description reaches row E at all. Note what would make the
result ambiguous either way: `--crops --against` says 44 of 46 intersections have a label that can
reach a neighbouring crop, and 90 crops returned a value where only 51 intersections own one, so
this sheet's crops should be expected to over-report.

The cost is now measured on a second sheet and it is worse than the first. 152 crops in 8 calls,
**235 seconds for ONE page**, at `VLM_CROP_MAX=160` — raised from its default of 60 to force a
page the gate had already refused. The gate was right on cost alone: 400 pages at this rate is
some 26 hours and 60,800 images. The per-crop DPI is higher here (1820 against the first sheet's
993) only because the bays are tighter, which is the same fact that makes the crops overlap.

**It ran, and the advance prediction held for the second time in this file.** Same 51 questions,
same fingerprint, so for the first time on this sheet the two arms are genuinely comparable:

| | `off` (whole sheet) | `intersections` (crops) |
|---|---|---|
| `grid-colmark` (15) | 10 correct, **5 off-target — all five C2 cases** | **15 correct, nothing else** |
| `grid-pilecap` (36) | 35 correct, 1 wrong | 20 correct, **16 abstained**, 0 wrong |
| set-wide | 45 of 51 (88%) | 35 of 51 (69%) |
| wrong + off-target + invented + hedged | 6 | **0** |
| selective accuracy | 88% | **100%** |

The prediction written before the run said: the sheet arm misses one whole label CLASS, and if
the crop arm reads those five that is the same signature as the first sheet's `8X8`-read-as-`6X6`
disappearing. It read all five. Set-wide the crop arm LOSES by 19 points, and the set-wide number
is again the wrong thing to read: the two arms fail in opposite directions and only one of those
directions is dangerous. The sheet arm asserts a label that is not there; the crop arm says
nothing. Zero wrong answers in 51 is a WITHIN-run observation and it is the same one the first
sheet produced.

**The 16 abstentions are a PROMPT bug, and finding that is what this pair was for.** Geometry was
ruled out first: all 36 pile-cap marks fall inside their own crop (half-extents 55.7 x 60.8pt,
every mark nearer than that), so the model saw them and declined. The crop prompt asked for *"the
footing mark (a short mark in a bubble or box, e.g. F31)"*, and S101P has no footings — it has
PILE CAPS marked `PC1`/`PC2`, printed above an elevation rather than in a bubble. The column
field scored 15 of 15 on the same crops because `column` names an ELEMENT the sheet has, while
`footing` named one SPECIES of foundation it does not. Same asymmetry, one prompt.

That is the generator's lesson arriving at the prompt one sheet later, and it had exactly the
same shape: a vocabulary that belonged to the first sheet, invisible until a second one used
another notation. The foundation field now names the CATEGORY — footing, pile cap, pier, pad,
grade beam — the column field says outright that a schedule mark is as good an answer as a member
size, and a dash is refused as a way out of an unfamiliar notation, because "the drawing does not
show this" and "these instructions did not name my notation" read identically downstream and mean
opposite things.

The FIELD NAMES do not move. `footing` and `column` stay, whatever the drawing calls the
elements, because `grid_coverage` counts those lines, `split_description` splits on them and
`drawing_eval.mjs` scores them — renaming the field would make every run in this file's history
incomparable with the next one, which is the last thing this section needs. The test for that is
not a substring check: it feeds the prompt's OWN example lines to `parse_crop_batch` and requires
them to parse, so renaming the field in either place fails. The first version of that test looked
for the word "footing" somewhere in the prompt and survived a mutation that renamed the field in
the instructions while leaving it in the example — a green test measuring nothing, for the third
time in this file.

What the fix is predicted to do, stated before it runs: the crop arm's 16 abstentions should
become answers, and its selective accuracy should hold, since nothing about what it can READ has
changed — only what it is permitted to report. If the abstentions persist, the cause is not
vocabulary and the next place to look is the pile-cap callout's two-line shape (`PC1` above
`(-1'-0")`) against a prompt that asks for one short mark. If they become WRONG answers rather
than right ones, the widening bought a guess and must be narrowed again.

**The decision this pair supports, which is not a score.** On a sheet whose geometry is the
question, the crop arm is the one that does not fabricate: 0 errors against the sheet arm's 6,
100% selective accuracy, and the one label class the sheet arm cannot see read at 15 of 15. The
sheet arm's advantage on this run is entirely COVERAGE, and coverage is the half that a prompt
fix addresses while fabrication is not. That is the whole argument for fixing the prompt rather
than switching arms — and it stays an argument until the re-ingest lands, because both arms are
still n=1 and the error bar is still 43 points.

**The re-ingest landed, both arms, the fixed prompt, the same 51 questions — and the prediction
held for the third time.** The crop arm's abstentions fell 16 to 11 and its selective accuracy
stayed at 100%, which is exactly what was written down before it ran: nothing about what the
model can READ had changed, only what it was permitted to report.

| | `off` (whole sheet) | `intersections` (crops) |
|---|---|---|
| `grid-colmark` (15) | **5 correct, 10 abstained** — every answer `C4` | **13 correct, 2 abstained** |
| colmark minority hits | **0 of 5** | **8 of 13** |
| `grid-pilecap` (36) | 31 correct, 5 abstained | 27 correct, 9 abstained |
| set-wide | 36 of 51 (71%) | 40 of 51 (78%) |
| wrong + off-target + invented + hedged | **0** | **0** |
| selective accuracy | 100% | 100% |

Seven points set-wide is inside the 43-point error bar and is not the finding. Neither is the
prompt's own effect: the sheet arm moved 88% to 71% and the crop arm 69% to 78% across it, both
well inside the same bar, so **the prompt change is UNMEASURED between runs** and only its
mechanism is established. What decides this is the one tag that can tell reading from guessing,
and it is not close. `grid-colmark` has a flat 33% baseline over three labels: the crop arm
answered 13 of 15 with 8 hits on labels that are not the tag's most common one, and the sheet arm
answered 5 of 15 with none. The pile-cap tag, where the sheet arm wins by four, has an 81%
baseline and both arms are calibrated on it — it is the tag that cannot discriminate, and it is
the only one the sheet arm leads.

**And the report got that tag wrong, which is the eighth time a measure here has read one failure
as another.** It printed *"its hits ride on a frequency rather than on the intersection each
question names… right by coincidence, while reading nothing"* over a tag that answered five times
and was right five times. It cannot be a prior. `C4` is the truth at exactly the five row-F
intersections and nowhere else on this sheet, so naming it there AND ONLY THERE requires having
located row F; a frequency prior has no way to know where its label is true. What that tag did is
describe ONE grid row of columns and decline the other three — a COVERAGE failure, which wants
more of the drawing described rather than better reading of what already is.

The discriminator was sitting in the function the whole time: a fixation is wrong wherever it
goes, so it produces MISSES naming its label. That tag had none. `neverWrong` now refuses the
prior verdict when the over-named label was never once reached for where it does not belong, and
the report says what it is instead. The old wording survived every existing test because they all
fed it a tag that was wrong somewhere, which is the third green test in this file that measured
nothing.

**THE CONCLUSION, and it is a decision rather than a score.**

`VLM_CROP=intersections` is the right mode for a structural plan with a detectable grid. Across
two sheets, two notations and four ingests, the evidence is all of one kind and none of it is a
percentage:

  * **It does not fabricate.** Zero wrong, off-target, invented or hedged answers in every crop
    run ever scored — 40 of 40 on the first sheet, 51 of 51 on the second, across both prompts.
    The whole-sheet arm produced six errors on the same 51 questions one run earlier.
  * **It reads the label classes the sheet pass cannot.** The first sheet's `8X8`-read-as-`6X6`
    collapse, nine occurrences in one direction, absent. The second sheet's C2 class, zero of
    five on the sheet arm, read on the crop arm. Both were written down as advance predictions
    with discriminators, and both held.
  * **Its coverage is what varies, and coverage is fixable.** Every crop failure measured here is
    an abstention traced to a cause — a prompt that named one species of foundation, a grid
    tighter than `VLM_CROP_MAX`. Fabrication has no such fix.
  * **The mechanism explains all of it.** 993 DPI against 73 on the first sheet, 1820 against 73
    on the second, on precisely the compound and schedule-keyed labels that were failing, with
    the coordinate handed over rather than counted to.

What the decision does NOT extend to, stated as firmly:

  * It stays **OFF by default**, and `VLM_CROP_MAX` stays at 60. S101P needed it raised to 160 to
    run at all, and then cost 235 seconds and 152 images for ONE page — about 26 hours and 60,800
    images for a 400-page set. The gate refusing that page was correct.
  * **No score here is a measurement.** The 43-point error bar was measured on two whole-sheet
    ingests at a byte-identical configuration and is wider than every set-wide gap in this
    section. Four ingests across two sheets is not the three-to-five per arm that would change
    that, and nothing above should be read as "crops are worth N points".
  * The first sheet's set is **still unaudited** under the ownership rule, so the 98%/63% pair
    that opened this argument remains unverified rather than wrong.

**The three productionisation items are built, and they are the same lesson three times: a fact
that exists only in a log is a fact nobody can act on.**

`chunks.sourceModel` and `chunks.sourceSettings` end `--label`. `VLM_*` is read by the WORKER at
ingest, so nothing downstream could recover it and the repair was a flag typed by hand off
`_report_settings` — which works exactly as long as someone remembers and types it correctly, and
a wrong label manufactures a measurement rather than merely lacking one. `vlm.settings_snapshot()`
is the same facts as data, stamped onto every piece of a split description by
`chunker.split_description`, and `drawing_eval.labelFromChunks` derives the run's label from the
corpus itself. Two ingests with equal snapshots are the same experiment repeated, so **the error
bar is now computable without anyone passing a flag**. Both columns are NULLABLE and stay that
way: NULL on a text chunk means "words lifted off the sheet" and NULL on a description means "its
settings were not recorded", and those must stay tellable apart — the report says `NOT RECORDED`
rather than guessing. A corpus whose descriptions DISAGREE gets no derived label at all, because
two configurations in one corpus is a page described twice under different settings, and naming
it after either asserts an experiment that did not happen.

`vlm.crop_decision(page)` is the gating rule, in one place, decided before anything is spent. It
was three refusals scattered through `describe_crops`, each logged where it happened — and one of
them missing: a SCAN was cropped like anything else, which is empty pixels at full price for the
same reason `render` refuses to upscale one. It is FEASIBILITY and COST and deliberately nothing
else, and the gate it does NOT have is the instructive one. Crop overlap is the tempting fourth
rule, and the measurements forbid it: on the first sheet ALL 22 intersections had a neighbour's
label reachable inside their crop, and that is the sheet the crop pass scored 98% on with no
wrong answer of any kind. Overlap did not predict failure, so gating on it would refuse the page
the mode works best on — `_report_crop_overlap` stays a warning and never a veto. The cost
refusal carries `loud=True` and logs at WARNING while a sheet with no grid stays at INFO, because
a cap someone may want to raise for this document must not be buried among a thousand info lines.

`processing.DocumentSpend` is the per-document cost. The per-page line has always named the trade
— "27 images where the whole-sheet pass sends 1" — and that is the wrong unit for the decision
anyone actually makes, which is whether to queue a 400-page set; nobody reads four hundred info
lines and adds them up. It counts crop pages, whole-sheet pages, images and calls, tallies WHY
pages were refused, reports once at finalize and rides in the job result as `vlmImages` /
`vlmCalls` / `vlmCropPages`. It is owned per document and passed down rather than kept in a
module global, because `PROCESS_CONCURRENCY` documents run at once and a shared counter would
bill one document for another's pages — the parameter is required, so a new caller has to decide
where its spend is counted instead of silently losing it.

It cost one change in the scorer, and that change was a latent bug rather than new support.
`mentions` escaped every non-alphanumeric character in the expectation INCLUDING the spaces, so the
sheet's own spacing was mandatory: a drafter writes `26' - 2 1/2"` and a model writes `26'-2 1/2"`,
and the two did not match. That scores a correct answer as an ABSTENTION — the same shape as the
`HSS9X9X3/8` run where a vocabulary gap turned 21 answers into refusals, and it would have been
read as a model declining to give dimensions. Whitespace in the needle is now dropped rather than
escaped, which the `\s*` between every character already permits; an expectation of nothing but
whitespace is refused explicitly, because an empty body compiles to two lookarounds that match
wherever two non-alphanumerics meet — `F9, F10.` matches at the comma, so an unfilled expectation
would score every answer CORRECT. The test for that guard first passed against a haystack where
the guard did not matter, which is a green test measuring nothing; it now uses one where it does.

`caseLocation` is the other seam. A spacing case is not AT a point, so `4/B` is the wrong shape and
reading `gridColumn` off it printed `undefined/undefined` against every spacing miss. The field is
an identity in `drift` as well as a label on screen, so it has to be distinct per case: a gap is
`7-8`, a malformed derivation is `?` rather than something that looks like a grid line. `drift`
itself needs no change — it skips a row with no point, and `bayLength` reads only rows that have
one, so the footing and column bays are measured exactly as before.

What that run did say is in the RANK rather than the rate. The dimension chunk came back at #2,
behind the crop description at #1 — one description chunk outranking the sheet's own text on a
question about the sheet's own text. That is the competition `split_description` was written to
make honest rather than to win, and it is visible here in a way no recall number shows.

The run also produced the failure this flag makes possible, which is worth keeping because the
tool's advice was wrong for it. Repointed at the one-sheet project the crop work uses, 7 of 10
cases failed the preflight: the North Carolina building code, the Level 1 floor construction, the
deck span, the temporary bracing, the HSS abbreviation and both Special Inspections tables. Every
one of those is quoted correctly off a sheet in the ORIGINAL package, and none of those sheets is
in a project holding `10.pdf` alone. The expectations are right and the corpus is smaller than the
one they were captured against — so "fix the expectations", which the refusal printed, sends
someone to edit a file that is correct and would quietly reshape the question being asked.
`corpusSize` now reports the project's document and page count, and the advice branches on whether
`--project` was passed: with the flag it says the corpus is the likely fault and names its size,
without it the old wording stands. A benchmark that refuses has to say what to do about it, and
the honest instruction here is to ingest the same documents or build a different set — never to
edit expectations until they pass.

That was still not enough, because the same run happened again. A refusal that explains itself but
leaves no NEXT COMMAND invites a re-run, and re-running cannot change a fact about the corpus. The
message now says that outright and names both ways forward, one of them as a command with the
project id already in it. The escape hatch existed the whole time and the error did not mention it.

And THAT was still not enough, for a reason worth writing down because it is the same shape a
third time: the command worked and the loop continued. `--capture` PRINTED a skeleton and saved
nothing, so the set was unchanged and the next run refused identically — and even a saved skeleton
would not have helped, because the seven stale cases stay in the shipped set and keep refusing. An
instruction that leaves the user holding a JSON fragment and an unchanged file has not unblocked
anything. `--capture ... --set <new file> --append` now WRITES it, `appendCase` refuses to mix two
projects into one file before the file is touched rather than at the next run, the shipped set's
`_comment` block survives the append because it is what someone reads to fill the skeleton in, and
capture without `--append` says outright that nothing was saved and prints the command that would
save it. A skeleton lands with an empty `expectedText`, which the run SKIPS with a warning rather
than scoring as a miss — the one shape an unfinished case must never take.

**A FOURTH time**, and this one is the clearest statement of the pattern because the tool was
refusing the file its own advice had just produced. The capture worked, the append worked, and the
run then said *"no case says what it expects — Build them with: --capture"* — the exact command
that had written the file. Capturing again cannot help: it appends another empty case to a set
whose problem is that its cases are empty. The refusal was TRUE and pointed backwards, which is
worse than pointing nowhere, because following it lengthens the loop rather than ending it. A
skeleton is finished BY HAND, from the drawing, and that is not an inconvenience to route around —
an expectation copied out of the hits the capture just printed would measure agreement with the
behaviour it was captured from, so every later change would score as a regression.
`unmarkedRefusal` therefore names the file, LISTS the questions waiting in it, shows the field and
says where its value comes from, and never mentions `--capture` at all.

The same commit corrected a claim capture had been making about the file it writes. "It will be
SKIPPED until `expectedText` is filled in" is true only while something ELSE in that set can still
be scored; on the FIRST capture into a new file it is false — the run refuses, since a set of
empty cases has nothing to measure — and that sentence is what sent someone straight into the
refusal above. `captureFollowUp` reads the file it just wrote instead of describing what a capture
usually does: alone in a new set it says the run will REFUSE and to fill the case in now, and
beside cases that already score it says the new one is skipped and names how many still run.

The pattern across all four: each fix explained the situation better and left the next step
implicit. The test of a refusal is not whether it is true, it is whether the person reading it can
act without guessing — and a refusal that names a command must be checked against the state that
command produces, because the one it names may be the one that produced the state it is refusing.

Recall is not answer quality, and on a text-heavy set the two come apart in one specific place:
GEOMETRY. A sheet's text layer holds every footing mark and every member size, so retrieval
reports 100% recall honestly — but it holds them in two separate runs, one of sizes and one of
marks, because the pairing between them is drawn as a LEADER LINE and is not text at all. No
chunker recovers a fact that was never written. `benchmarks/drawing_eval.mjs` measures that gap:
it runs the REAL `retrieveChunkIds` + `answerFromChunks` and scores the ANSWER, and it is the
gate the VLM work has to pass through — if the pipeline already answers these, it does not need
vision. Cases are GENERATED, never hand-written and never captured from the app, by
`benchmarks/drawing_truth.py`, which derives each answer from the PDF's own coordinates: grid
bubbles are circles holding exactly one label (a detail callout holds two, and the drawing
frame's zone letters are not circled at all — mistaking those for grid lines is how the footing
at grid 7/C got read as F10 when it is F12), and a candidate case is REFUSED unless its reading
survives jittering the intersection 20pt in eight directions. Finding those bubbles now lives in
`workers/src/grid.py`, which the generator imports, because the vision pass needs the same
coordinates to decide what to CROP and a grid detected twice is a grid that drifts — the lesson
the identifier regex, the combined-numbering rule and the storage switch each paid for once. It
costs something real and the module says so: while the generator was the only reader, the eval
could falsify anything the pipeline believed about the grid, and once both sides read the same
bubbles a misdetection is wrong in both at once — the crop labelled 4/B and the expected answer
for 4/B agree with each other and disagree with the drawing. One definition plus a stated blind
spot beats two definitions and a silent divergence; the blind spot is covered by `--explain`,
read by a person once per sheet. Scoring is SIX-way, not pass/fail:
`correct`, `wrong` (named the nearest neighbouring label), `off-target` (named some other label
of that kind, from elsewhere on the sheet), `invented` (named something SHAPED like a mark of
that kind but written nowhere on the drawing), `hedged` (named the truth and the distractor), and
`abstained` (named no label at all). `invented` needs the label's SHAPE, which no vocabulary
built from the sheet can supply, so `drawing_truth.py` emits a `labelPattern` per case — defined
once, travelling with the cases, never rewritten in JavaScript. It exists because one description
of this sheet answered nearly every column question with `HSS9X9X3/8` — a real AISC square
section, which is what makes it plausible, and one that appears nowhere on THIS sheet, whose
columns are HSS8X8, HSS6X6 and HSS10X10. Matching neither the truth nor the distractor nor
anything else on the drawing, all 21 cases scored ABSTAINED. A size nobody specified, reported as a
refusal to guess. A set generated before `labelPattern` existed still runs, and the report says in
as many words that it cannot tell an invented label from a refusal.
`invented` needs one more thing the set cannot supply: the sheet's WHOLE label vocabulary.
`off-target` means "another mark of this kind, from elsewhere on the drawing", and the scorer
was building that vocabulary out of the cases' own `expected` and `distractor` — i.e. only the
intersections the set asks about. A mark that is really on the sheet, at an intersection no case
covers, therefore scored INVENTED: the one outcome that accuses the model of fabricating. It
happened on the first run to produce any, where two of three were `F6` and `HSS5X5X3/8`, both of
which the description places at 9/C. `drawing_truth.py` already reads every footing mark and
member callout on the page to find the nearest one, so it now emits that inventory as
`sheetLabels` per case and `labelVocabulary` prefers it. A set without the field still runs on
the old vocabulary, and the report says in as many words that `invented` is overstated until it
is regenerated.
`drawing_truth.py --backfill <set.json>` adds the labelPattern field to such a set WITHOUT
re-deriving any answer, which is sound only because the pattern is a function of the TAG alone — it depends on
no geometry, so the result is byte-identical to what a full regeneration would write for that
field. Regenerating from the PDF is still the real fix, since it re-derives the truth too. How
much this matters scales with ABSTENTIONS: at zero or one it is nearly harmless, and the first
run to produce a real description declined 15 of 40, any of which could be an invented mark
filed as a refusal. The first vision output good enough to be worth scoring is exactly the one
that makes the blind spot expensive. A model that declines is not a model that is wrong — on
drawings "the sheet does not show this" sends someone to look, while a confident wrong footing
mark gets poured — and collapsing the two would hide the only failure that is dangerous while
punishing the behaviour FR-14 asks for. But `off-target` has to be its own outcome for that line
to hold. Knowing only the truth and its neighbour, the scorer filed every third-label answer
under `abstained`, i.e. under SAFE: `wrong` requires naming the NEAREST neighbour, so the further
an answer landed from the right intersection the safer it scored. A run really did go from 11
correct / 4 wrong on the column tag to 0 / 0 with all 21 cases "abstained" — both buckets
emptying at once, which no amount of restraint produces. So each tag's whole label vocabulary is
built from the set and any mention of it counts as an answer; the cost is that a refusal listing
candidates scores off-target, which is why every run now writes its answers to
`benchmarks/runs/` (gitignored) instead of computing them and throwing them away unless asked for
`--json`. The scorer has its own tests (`node --test benchmarks/drawing_eval.test.mjs`), because
a matcher that finds "F9" inside "F90" reports a wrong answer as right.

Six outcomes still cannot express the failure that matters most once a description is good: the
RIGHT label at the WRONG intersection. "F10 at 3/B" scores off-target — "named some other label of
that kind" — which reads as a model that could not read the mark. But F10 IS the truth at 4/B,
148pt away, one grid bay across, and five of seven footing misses in one run were exactly that,
alongside five of fourteen column misses. The mark was read correctly and placed one bay off.
`drift` reports it: every miss naming a label whose home intersection is within 1.5 bays is
annotated with where that label really lives and how far, and a tag with two or more says so in a
line of its own. The bay is measured from the cases themselves (the shortest gap between two
intersections), because no constant is right across sheets. It is REPORTED, never scored — a
seventh outcome would silently rebase every tally in this file's history against runs that never
measured it. The distinction decides the next move and the two are opposite: a misread glyph wants
resolution, while a correctly-read label in the wrong place wants LOCALITY, and a
higher-resolution whole-sheet image makes locality WORSE, since the grid bubbles are at the
drawing's edge and the intersections are in the middle, so each tile covers less of the sheet.
That is the lever the crop-per-grid-row idea exists for, and it is why raising DPI on the whole
page cannot be the last word.

The harness runs the API's own `retrieveChunkIds` + `answerFromChunks`, and "the real thing" is
load-bearing to the letter: it must pass `kind` exactly as `routes/chat.ts` does, or the
description is serialized without `kind="description"` and the model reads a vision model's
account as though it were words lifted off the sheet — the one confusion the whole vision pass
exists to prevent, mis-measured in the direction that flatters the result. Each row also records
how many retrieved chunks were descriptions, MEASURED rather than inferred from `VLM_*`: those
are read by the worker at ingest, so the benchmark process's environment says nothing about what
is in the chunks it is scoring.

WHICH CORPUS was asked is recorded too, and had to be. The natural way to test a VLM change is
to ingest the same PDF into a FRESH project per configuration, but a generated set carries the
`projectId` it was generated against, so the harness kept asking a project nobody had touched and
returning a stale answer instead of an error. `--project <uuid>` repoints every case; the run
file and the report name the project and, more usefully, the DESCRIPTION CHUNK IDS that reached
the answers. Those ids are the experiment's identity: `db.replace_page_chunks` deletes a page's
chunks and reinserts them with fresh `uuid4`, so an unchanged id PROVES the descriptions were
never regenerated — three consecutive runs reported byte-identical tallies before anyone noticed,
and `temperature: 0` in `apps/api/src/llm.ts` means that identity is evidence rather than
coincidence: same chunks in, same answer out, always. The preflight refuses two shapes this
workflow produces — a set naming more than one project (it would score two corpora and report one
number), and a sheet living on more than one live page of the target project (a re-upload is a
NEW document; only `replacesDocumentId` makes it a revision, so retrieval draws on both ingests
at once and whichever description wins the fusion decides the answer).

How many description chunks EXIST on the sheet is reported next to how many were reached
(`describeCoverage`), because the per-case count cannot tell the two apart and they have
opposite fixes. A run reported `description in prompt 40/40` — every case saw one, which reads
as full coverage — while naming exactly ONE distinct chunk id. Either the description was stored
whole (so `split_description` never ran on that ingest) or the split worked and retrieval
surfaces the same piece for every question, leaving the rest of the sheet indexed and
unreachable. In the second case the obvious next move is the wrong one: raising
`VLM_MAX_TOKENS` writes more of the drawing into pieces nothing retrieves.

Every tag reports its MAJORITY-CLASS BASELINE, because a bare percentage invites the wrong
reading: a sheet reuses a handful of marks, so "always answer HSS8X8X3/8" scores 52% on the
column tag while reading nothing. Across tags that baseline is each tag's OWN majority summed,
never the pooled mode — pooling proposes answering a member size to "which footing mark is at
7/C", which no guesser would do, and it scored this set's null model at 28% instead of 43%. A run
that scored exactly 43%, tying the real baseline on both tags to the case, was therefore told it
had beaten it: the most encouraging line on the screen, produced by the report's own arithmetic.
Alongside it each tag reports MINORITY-LABEL HITS — correct answers naming something other than
that tag's most common label. It is the only figure here a frequency prior cannot produce, and
the only one that separates two runs with identical scores. The first measured run
(CHAT_PROVIDER=gemini, k=18, no descriptions) scored 23% correct / 10% wrong / 68% abstained and
was BELOW baseline on both tags, with all four wrong answers naming a high-frequency label: zero
comprehension plus a frequency prior, not partial success. With descriptions at
`VLM_MAX_TOKENS=10000` the footing tag reached 53% against its 32% baseline, and at least four of
those ten hits were minority marks — the first result here that a guesser cannot account for.

Minority hits read that instinct from one end only — among CORRECT answers — so a tag can look
clean there while every one of its misses is the same word. Each tag therefore also reports
ANSWER CONCENTRATION: which label it reached for most, on how many of the cases it ANSWERED, and
how often that label is actually the truth. The run that first made this matter beat the baseline
overall (63% against 43%) on the strength of one tag: footings scored 74% against a 32% baseline
with 9 of 14 hits on minority marks and named F9 on 33% of its answers where the sheet shows it
32% of the time — calibrated, i.e. reading. The column tag on the same description scored 52%,
tying its baseline to the case, and said HSS8X8X3/8 to 15 of the 18 questions it answered: 83% of
its answers on a label that is the truth 52% of the time. Every other number on that line looked
like half a result, and the 31-point gap had to be worked out by hand from the miss list. It is
measured PER TAG for the same reason the baseline is — a footing question could never be answered
with a column size, and pooling dilutes the concentration it exists to expose. Over-naming is not
the same claim as being wrong: a tag can over-name and still beat its baseline, and that is
exactly what is worth seeing, because it means the hits may be riding on the sheet's own
frequencies rather than on the intersection each question names. MAY, and the line had to say so
after one run, because "the shape of a guess" is the same claim the set-wide verdict already had
to be gated on: the footing tag reached for one mark 18 points more often than the drawing offers
it while 10 of its 12 hits were minority marks. Both are true — it leaned on a label and read the
rest — so the wording is gated, and the set-wide "watch this tag" line picks the tag that looks
like a PRIOR before the tag with the widest gap. A reading tag can lean harder than a guessing
one, and naming it there would bury the tag that is only guessing.

Gated on WHAT took one more correction, because minority hits cannot carry that defence alone and
the next run proved it within the hour. A tag that fixates on a label which is NOT its majority
scores minority hits BY COINCIDENCE: the column tag answered `HSS6X6X3/8` to 17 of 21 questions,
that size is the truth at three of those intersections, and all three landed in the minority
column — a frequency prior over the WRONG frequency, credited as the one figure a prior cannot
fake, on a tag scoring 24% where guessing scores 52%. The hits that count are therefore the
INDEPENDENT ones, naming neither the tag's majority label nor the label it is over-naming, and
the defence is refused outright to a tag that loses to its own baseline. Both gates come from the
same principle as the pooled-baseline fix: the encouraging sentence must be the one the evidence
supports, not the one the arithmetic happens to produce.

That baseline ANSWERS EVERY CASE, which makes raw accuracy the wrong comparison for a run that
declines: it has forfeited the cases it abstained on, so it cannot win on the total however well
it reads the rest. Each tag therefore also reports COVERAGE (how many it was willing to answer)
and SELECTIVE ACCURACY (how it did on those). Random abstention leaves selective accuracy at the
raw rate; abstaining where it is unsure raises it, and that gap is the claim. The report's own
verdict needed the same correction. "The correct answers are a frequency prior" is a claim about
WHICH labels were named, and minority hits measure exactly that — a prior produces them at a rate
of zero — so printing ZERO COMPREHENSION over a run whose hits were 45% minority labels was the
report contradicting its own evidence, on the most decisive line it prints. It is the pooled
baseline mistake again: the strongest sentence on the screen produced by the report's arithmetic
rather than by the system under test. The verdict is now gated on that fraction and states it.

Two things the report could not see were sitting in the RAW ANSWERS all along, and both were
found by reading one run file rather than by any number the harness prints.

The first is a leak of the prompt into the product. `buildSystemPrompt` sorts questions into
numbered kinds and opened by telling the model to "be explicit about which one you are using" —
but only ONE of those kinds has a line prescribed for it (`Construction reference — not from this
project's drawings.`), so for the other the model did the next most obvious thing and copied the
rule's own heading. 25 of 40 answers in one run began with a bare line reading `QUESTIONS ABOUT
THIS PROJECT`: correct, cited answers with a fragment of their own instructions stapled to the
front, shipped to every reader for as long as the chat has existed. The prompt now says outright
never to name the kind of question, which is the repair; `answer.stripPromptScaffolding` removes a
rule heading standing on its own line, which is the guarantee — the same division `citations.ts`
already makes when it sweeps for a bare `chunk:<uuid>` after rewriting the tags it knows about. A
reader must never see the machinery, whatever shape the model invents on a day the wording does
not cover. The stripper is deliberately narrow: only at the FRONT (a heading mid-answer is the
model having gone strange, and deleting it would hide that), only a whole line, and never the
`Construction reference` line, which IS content.

The second is bigger and is still only measured, not fixed. FR-13 — every statement traceable to
a chunk, a page and a bbox, verifiable in one click — is this project's central promise, and
nothing had ever checked it. The scorer grades WHAT was answered and never what the answer was
hung on, so a correct label cited to an unrelated chunk scores full marks while a reader who
clicks it finds nothing. In the run that showed it, several answers read "Per the Column Footing
Schedule on S-100.0, the footing mark at the intersection of column line 4 and row line B is F10"
and cited only the schedule chunk. A footing schedule maps marks to sizes and reinforcing; the
thing being claimed is a POSITION, which is precisely the fact the text layer does not hold and
the whole reason the vision pass exists. `citationSupport` now records, per case, which chunks the
answer cited and whether the label it gave appears in any of them, and the report says how many
answers cite a chunk that could not account for them. It is REPORTED, never scored, like drift —
a seventh outcome would rebase every tally in this file's history — and the line states its own
weakness: it asks only whether the label appears somewhere in the cited text, so a chunk that
merely lists the mark passes. It cannot prove a citation supports its claim, only catch one that
could not possibly. "Cited nothing at all" is kept separate from "cited the wrong thing", because
a claim with no citation has not broken the chain, it never joined it, and the fix is the prompt
rather than retrieval.

FR-14 is amended in one direction only (`apps/api/src/answer.ts`, `CHAT_SCOPE`): a claim ABOUT
THE PROJECT still comes from retrieved chunks and still carries a `[chunk:<id>]` citation, so
FR-13's chain is intact, and a gap in the drawings is NEVER filled from the model's knowledge —
but a construction-DISCIPLINE question ("what is a column?", "what is a shear wall?") is
answered under an explicit "Construction reference — not from this project's drawings." line.
That is a domain gate, not general knowledge: the prompt carries an explicit in-scope list
(structural/civil/geotechnical/architectural/MEP/fire/telecoms, materials and methods, drawings
and specs and BIM, codes, site safety, surveying, sequencing/estimating/QA) because "related"
stretches under pressure and a list does not, and everything outside it gets one refusal
sentence. `CHAT_SCOPE=documents` removes the allowance entirely. Zero retrieved chunks is
therefore a normal case, not a dead end.

Chat history is a view of the FR-23 records: `GET /projects/:id/chat/sessions?window=` lists
past conversations by LAST activity (1h|24h|7d|30d|3m|all|custom from/to), and the web client
remembers the last session per project in `localStorage` so leaving a project and returning
resumes the thread instead of showing a blank panel.

## Generated RFIs — checks decide, the model only words

**One scan, two steps** (`components/RfiReview.tsx`, mode "Scan all drawings"). Project checks
and the full AI scan were two modes with two buttons for one job, and the client asked why. The
"Find RFIs in drawings" button now starts step 1 — the code checks below — AND plans step 2, the
AI sheet comparison ("Full AI scan" below; its plan is free, `canPlanFullScan`), so its price is on
screen by the time the checks finish; nothing is sent to an AI until the person presses Start.
Both write `rfi_candidates`, one review list, each card badged by origin (Code check / AI
comparison / Targeted review) and "Read by OCR" when its evidence was. The server contracts did
not change; the merge is the UI orchestrating the two existing jobs. Targeted review stays its
own mode — it answers a different question.

**Scoped** (docs/rfi-full-scan.md "Scoped scans"): the scan starts from a choice — Compare
discipline A against B (each may be "all"), the questions to ask (pre-ticked by
`recommendedChecks`: what BOTH sides draw), up to five of the person's own, and whether the
whole-project text checks run. Stored as `rfi_scans.scope` → `rfi_full_scans.scope`; null =
everything. `apps/api/src/rfiScanScope.ts` validates, `workers/src/scan_scope.py` decides pairs
(`pair_in`/`facts_in`), checks (`check_types` via `RFI_QUESTION_CODE_CHECKS`) and questions. A
scoped scan deletes a pending code finding only if its check ran AND its sheets are in the
comparison (`rfi_scan.resolved_ids`) — otherwise S vs A would erase an M/A grid dispute. The first
look answers each question (agree/issues/not_shown/unclear, `tiles.answers` → `summary.byQuestion`);
a typed question is Q1..Q5 in the prompt (fenced in `<person_questions>`), saved as
`checkType = "custom"`, fingerprinted by its words, AI-only so ≤ medium. `suggestWiderScan`
(shared) offers the full scan when a narrow one found nothing — never runs it unasked.

**And one pass** (`rfi_scan._run`, docs/rfi-full-scan.md "One pass"): the code-check job opens each
PDF ONCE (`_opener` → `rfi_review._documents`, shared by OCR, grids, page facts, sheet pairs and
pinpointing), builds the sheet pairs (`fullscan.build_plan`), compares them in code
(`geometry_checks.py`: `grid_spacing`, `column_mismatch` — `rfi_checks.PAIR_CHECK_TYPES`) and writes
step 2's plan (`fullscan.write_plan`) with the areas the code settled stored `skipped` /
`settled_by_code` (one sheet blank, or one an exact copy of the other — ≥85% of ITS wall lines land,
one-sided because the architect's sheet carries furniture the copy omits — with no wall line drawn
3 in–2 ft off) and the rest carrying `known`/`measured` hints into the AI's prompt
(`<already_reported>`, `<measured_by_code>`). A blank side settles every question; a COPY settles
only those whose answer is the wall lines (`geometry_checks.WALLS_SETTLE`: FL01, C02) — when the
scan asks anything else both sheets draw (`scan_scope.drawn_on`: O01, C01, a person's own
question…) the area still goes to the AI, with `<settled_by_code>` naming what the walls answered,
so a copied area costs money again on an architectural/structural pair. The API creates that plan row with the scan
(`rfi_scans.fullScanId`, `prepareStepTwo`, `canPlanAgain`); the UI no longer queues a plan job.
JETRIGHT: one download, 40 AI areas → 22. A grid name that lands on ANOTHER line of the other sheet is
a naming dispute and never a spacing finding (RFI 002's G = F.7 read as "21'-1" vs 28'-10""). A check
that could not LOOK (pairs not built, grids unread, pages awaiting OCR) never deletes its earlier
findings as resolved, and an OCR reading from an older `OCR_VERSION` is not trusted.

**Code and AI agree, and one click** (docs/rfi-full-scan.md Phases 4–5). `workers/src/agreement.py`:
an AI finding that a code finding of the same KIND (`CODE_FAMILIES`: grid → G01, column → C01/C03)
already reported on both sheets at the same place raises THAT finding to high with
`rfi_candidates.corroboration = {by: "ai"}` instead of writing a duplicate; a WALL/edge claim landing where
the code measured a wall drawn apart (`measuredAt` on the tile) is saved high `{by: "code"}` — a column
claim beside it is not the same problem; AI-only is capped
at medium and badged "check on the sheet". A box over a quarter of its window agrees with nothing.
The code scan's upsert keeps a corroborated finding high. `projects.rfiAutoScanUsd` → the plan's
`autoStart`; `apps/api/src/rfiAutoStart.ts` starts step 2 once the code scan has COMPLETED (the run
reads its findings) when the high estimate at the FULL rate fits the limit — the ceiling is converted
at the full rate, so a batch-price comparison could start a run that stops on its own ceiling.
Triggered by the rfi-scan queue's `completed` event and by the screen's GETs; one conditional claim.

Step 1 now also READS what the text layer does not hold (`workers/src/page_ocr.py`, task of
`rfi_scan.ocr_pending` for documents processed before it existed, and of ingest after). CAD text
exported as strokes (SHX) has no text layer: JETRIGHT's M0.02 has 164 words over 10,905 drawings
and its fan and rooftop-unit schedules are strokes; ten pages have no text layer at all. The old
FR-7 path OCR'd only a page with NO text, as ONE image, which PaddleOCR shrinks to 960px — a 36x24
sheet at 27 DPI. `page_ocr.plan` picks pages (no text; ≤ `OCR_SHAPE_TEXT_MAX_WORDS` words, one letter that is
half of them left out (Rockford S401's slab mesh is 393 X's), over ≥
`OCR_SHAPE_TEXT_MIN_DRAWINGS` drawings — checked FIRST, because M0.02 has pictures too and read for
its pictures alone missed its schedules; or a picture ≥ 2in), `read` renders 1600px tiles at 200
DPI with 25% overlap and keeps a line only from the tile whose CORE holds its centre (lines up to
the overlap long are whole there). Pictures that TOUCH are one region (`page_ocr.merge_touching`,
`OCR_VERSION` 4): UT Law's structural sheets are 88 tiles of 216x236pt, read tile by tile every word
across a seam came back in pieces ("BOUN" + "DARY"); merged, sheets 129–131 went from 82–89% of words
found in the set's own text to 92–97% (Google Vision on the whole sheet: 95–97%) at ~35 s a sheet
instead of 79–136 s. A picture is read only if OCR can find something in it the text layer lacks
(`page_ocr.worth_reading`): not when its own image is BLANK (under 50 dark pixels — most of those 88
tiles are empty, and reading them OCR'd the vector lines drawn on top), nor when text-layer words
COVER it (≥3, ≥0.5 a square inch: the drawing's text was exported as text, the raster is linework).
Measured on UT Law S sheets 1/9/41 (text all in the text layer): 40/46/34 s → 3/11/6 s, losing only
the firm logo and the engineer's stamp; on 129–131 (text in the pictures) every line is still read
(120/210/269) at 26/36/39 s instead of 35/41/74. Then each picture region gets a GLANCE first
(`page_ocr._glance`): text DETECTION only (`ocr.image_boxes`, no reading) at `GLANCE_DPI` (120) with
the text layer's words painted white, and only the 200-DPI tiles within `GLANCE_MARGIN_PT` of a box it
found are read. Most remaining time went on sheets whose pictures are linework or 3D views — OCR
re-read the sheet's own (text-layer) labels drawn over them and threw every line away. A glance that
also READ was slower than none on text-dense sheets (59 s against 38), and 100 DPI missed one sideways
"f'c=5,000 PSI" on UT Law S 135. Measured on all 152 UT Law S sheets: 37.5 min → 24 min, the only
lines lost being lone "1"/"TT" marks; UT Law A and Victaulic sample sheets read the same line counts. `read` then maps boxes to UNROTATED space, drops lines the text layer has,
below `MIN_CONFIDENCE` 0.85, and inside an illegible picture. Lines are stored as `kind="text"`
chunks with `sourceModel = "ocr:paddleocr"` (so retrieval and the checks read them) and the full
reading in `pages.ocr` / `pages.ocrVersion` (examined once; a worker WITHOUT an engine leaves the
page unmarked for one with it, and says so in the scan notes rather than "found nothing"). A
finding whose problem was read by OCR is capped at MEDIUM and its question says so
(`rfi_checks.mark_ocr`); OCR context does not cap it. ~40-70s of CPU a page, so the scan reads at
most `OCR_MAX_PAGES_PER_SCAN` new pages each run. A PICTURE is measured too (`Picture.dpi`, long
side to long side, since images are placed rotated): 1-BIT, placed under 100 DPI, ≥10 text lines
found, under half of them readable = ILLEGIBLE, and becomes the `illegible_schedule` finding asking
for a legible copy. The 1-bit condition was paid for: without it the JETRIGHT run flagged six sheets,
four of them grey/colour 72-DPI screenshots (a UL listing, a product sheet, a gate-operator table)
that a person reads easily; only E0.04/E0.05 (1-bit, 67 DPI) are real (`OCR_VERSION` 2). OCR reads a stroke-drawn zero as the letter O: Victaulic's structural sheets gave "SO.1" twenty times, so
no reference reached the sheet holding the footing schedule (a paid review then called that schedule "not in the
project"), plus "1O psf", "3OOO psi", "IBC 17O4". `ocr.zeros_for_os` repairs every line the engine returns, in two
narrow shapes only — a discipline prefix before ".digit", and an O inside a run that starts with digits; on the 60 hits
in Victaulic's stored OCR every repair was right (`OCR_VERSION` 3, so older readings are re-read by the scan). OCR text may
never RAISE a missing sheet or an unscheduled mark — one misread glyph mints a sheet ("FP0.O1",
"1/16 in" read "l/i6" → I6) — it only suppresses them (an OCR-read schedule row counts as listed),
and a finding whose deciding schedule was OCR-read is capped like any other OCR finding. Nothing is guessed off it: E0.05's seven panel schedules (67 DPI, letters missing
strokes) are where a reviewer read CF-2 at 2-1/2 HP, and a value read off that picture would be a
confident wrong RFI. Tested with a stand-in engine (boxes at 0/90/180/270, the core rule); PaddleOCR
itself was exercised locally only through rapidocr (same PP-OCR models, ONNX), because the model
CDN is blocked in the sandbox — production builds the real models into the worker image.
The engine is ONE object shared by every thread in a worker (ingest page threads, scrape threads,
an RFI scan) and a Paddle predictor is not thread-safe: concurrent calls corrupted it and then
EVERY call failed with oneDNN's "could not create a primitive", page after page. `ocr._predict`
serialises all calls under one lock, rebuilds the engine after a failure and retries that image at
960px (`OcrError` if that fails too — never an empty reading). Ingest keeps a page whose OCR
failed (unmarked, so a scan reads it later); `ocr_pending` stops asking after
`OCR_FAILURE_STREAK` (3) failures in a row and writes one note naming the error and the fixes
(memory / `OCR_DET_LIMIT` / a CPU without AVX, e.g. x86 under emulation on Apple silicon).
The rebuild itself then took a laptop down: 42 minutes into a scan's OCR the engine failed with "could
not create a primitive" (oneDNN failing to ALLOCATE), and the recovery built a second engine while the
exception's traceback still held the first — Docker's VM ran out and Docker and the terminal died with
it. Now an out-of-memory-shaped failure is never retried in-process: the engine is released and
collected, OCR is STOPPED in that worker (`ocr.halted()`, restart to resume) and the scan stops asking
at once; any other failure frees the old engine BEFORE building the new one. Before every call
`_guard_memory` refuses it under `OCR_MIN_FREE_MB` free (the page stays unmarked), rebuilds the engine
every `OCR_ENGINE_RECYCLE` images, and stops OCR when the process is still over `OCR_MAX_RSS_MB` after
releasing it (psutil; without it these guards are off). Tiles are padded to one 1600px square
(`image_lines(pad_to=)`) so the detector sees ONE input shape rather than a new one per edge tile.
The memory growth itself is the likely cause, not a measured one: PaddleOCR could not be run here.
The rebuild never released anything, which is why a 16 GB laptop still lost OCR 7 and 22 minutes into
two uploads at `OCR_DET_LIMIT=960`: Paddle keeps what it allocates for the life of the PROCESS, so
`_free_engine` dropped a Python object and kept the memory. The engine now runs in its own spawned
process (`ocr._ProcessEngine`, a pipe; the worker never imports Paddle), which recycling and
`OCR_MAX_RSS_MB` END — measured on that process, not the worker — returning every byte. A memory
failure ends the process and fails only that image; the next starts fresh, and only
`MEMORY_STRIKES` (3) in a row halt OCR. A child that dies (the OS ending it out of memory) reads as a
memory failure. Callers did not change: the class has the engine's own `ocr()`. Inside a container
the free-memory guard also reads the cgroup's room (`_cgroup_free_mb`), since psutil reports the
whole Docker VM. `OCR_MKLDNN=true` (default off) builds that process with Intel's CPU speed-up
(MKL-DNN, ~2-3x); the first engine failure turns it off for the rest of the worker's life.
The engine is chosen PER STAGE: `OCR_ENGINE_UPLOAD` (processing, title blocks) and `OCR_ENGINE_RFI` (scan,
reviews, grid labels) = `paddle | rapid | off`, falling back to `OCR_ENGINE`; callers pass `stage=` to
`ocr.available` / `image_lines` / `ocr_png_bytes` / `page_ocr.read_page`, and each kind keeps its own engine
process so an upload and a scan never rebuild each other's. `rapid` is RapidOCR (`rapidocr_onnxruntime`, the
PP-OCR models on ONNX Runtime, replies reshaped by `_rapid_as_paddle`) and runs ONLY with its English model
(`OCR_RAPID_REC_MODEL`, downloaded by the Dockerfile by hash): the bundled Chinese+English model read
"RTU-3 80 MBH" as "RTU-380MBH" at 6-12pt, which the tag check would read as unit RTU-380. Measured here:
~1.1 s a 1600px tile on 4 cores, 146 lines off one stroke-text sheet.
`rapid` is the DEFAULT (`OCR_ENGINE`, Dec 2026): the same six CAD-style lines rendered at 200 DPI read exactly
5/6, 6/6, 6/6 at 6/8/10pt on RapidOCR and 1/6, 3/6, 6/6 on Paddle (its PP-OCRv3 text model: 0/6, 3/6, 6/6) —
Paddle's English models run words together at small sizes too ("RTU-380 MBHSEE5/S-501"), so switching its model is
no fix. `test_ocr_engine.py` reads those lines through both real engines (skipped where either or its models are
missing). Without its model RapidOCR is not used and the worker logs it; a GPU worker sets `paddle` by hand.
RapidOCR's "max" mode picks its OWN detection size (2000px for a 1600px tile) and ignored `OCR_DET_LIMIT`, so on
a laptop at `OCR_DET_LIMIT=960` it did ~2.8x the detection work Paddle did and ran ~5.3 s an image against Paddle's
~2.7 s. `_child_main` now replaces its `get_preprocess` so both find text at `OCR_DET_LIMIT` (detection only; lines
are still read from the full image). Same sheet here: 1600 = 1.22 s a tile, 267 confident lines; 960 = 0.45 s, 246.
`google` (Google Cloud Vision, `GOOGLE_VISION_API_KEY`, off unless chosen) is the paid third engine: each
page picture is SENT TO GOOGLE as one DOCUMENT_TEXT_DETECTION call, one billed unit (1,000 a month free, then
~$1.50 per 1,000). `page_ocr._google_region` reads the whole page in one call at `OCR_DPI` (capped under Vision's
75 MP), no tiles and no glance; a "pictures" page is read whole too, since a per-region read would bill per
region. Only PAGES go to Google — title blocks, grid labels and the glance stay on RapidOCR (`ocr._local`),
since each is one small image and would be one billed call. The picture goes as a BLACK-AND-WHITE PNG (`ocr._google_image`, 1 bit cut at `GOOGLE_BW_CUT` 160, grey JPEG only past the request limit): measured with Google on ALL 152 UT Law S sheets against the grey PNG it replaced: 25 MB against 147 MB, median call 6.0 s against 9.3, 1,459 distinct real words against 1,472 (-0.9%, with less junk). Lines one reading has and the other lacks run both ways (100 grey-only, 73 bw-only), mostly the same text one glyph apart (F'C= / FC=); real losses were a few callouts (`135° MAX`, `(8) #8 (3/SQ) …`) and real gains a few (`SW THICKNESS = 10"`). Pale grey shading and stamps are lost; text drawn over a grey fill keeps its white box and survives, and once one picture on a page is worth reading the rest are not decoded (Google reads the whole page anyway). The quick pass, the title-block read and the full pass share ONE download of the PDF per worker (`storage.local_pdf` → the RFI review's disk cache); each fetched all of it before (233 MB, ~30 s on a laptop). The viewer's page picture is a 256-colour PNG (`processing._page_png`): 0.45 MB a sheet against 1.39 MB full colour, since with cloud storage the quick pass is paced by the worker's UPLOAD (158 pages at ~0.6 MB/s on an office line) — and raising `PAGE_CONCURRENCY` past that pipe made a laptop SLOWER (4 threads 378 s, 6 threads 475 s). Without the key the stage falls back to RapidOCR,
said once. A refusal, or a timeout/5xx/unreachable on all 3 tries (`ocr.GOOGLE_RETRY_WAITS`: 5 s then 30 s — retrying at
once lost pages 118-119 of a real upload to a ~25 s drop), is an `OcrError` (the page stays unmarked), never an empty
reading; such a page is tried once more when the rest of its document is done (`processing._retry_failed_ocr`, which
stops at the first page that fails again).
Where a full pass spends its time is logged once per document (`processing.StepTimes`: "stage 2/6 time a page: Google Vision wait 6.4s, OCR (our side) 5.8s, tables 1.0s …"; `ocr.take_google_wait` splits Google's answer time from ours). Measured on the UT Law structural set (Dec 2026): the page threads share Python's one lock, so 6 threads do the CPU work one page at a time and the wall time is the SUM of it (~2.5 s a page here, ~5 s on a laptop). 0.9 s of it was `get_image_info(xrefs=True)` decoding and fingerprinting all 90 picture tiles twice just to learn their ids; `page_ocr.image_infos` matches them by MuPDF's placement order instead (exact way as fallback; same ids on 570 pages): 36 pages at 6 threads 117 s → 90 s. What is left is the 200-DPI render for Google (~0.7 s) and the table finder (~1 s); the black-and-white encode went 0.4 → 0.2 s (a lookup table straight to 1 bit). The text-layer overlap check is ~0.02 s a page and was left alone. Pages now run in processes (see Parallelism).
Chunks keep `sourceModel = "ocr:paddleocr"` (what the checks and `replace_page_ocr` key on) with
`sourceSettings.engine = "google"`. Measured earlier on UT Law S 129–131: 95–97% of words, against 92–97% local.
An NVIDIA card runs PaddleOCR through `deploy/docker-compose.gpu.yml` (an add-on to the local file) and
`workers/Dockerfile.gpu`: `paddlepaddle-gpu` 2.6.2 from PyPI is built for CUDA 11.8 + cuDNN 8, so the image is
`nvidia/cuda:11.8.0-cudnn8-runtime` (Python 3.10) with the bare `lib*.so` names linked. PaddleOCR picks the card
itself and silently uses the CPU when none is visible, so the engine reports where it runs at start
(`OCR: PaddleOCR started on GPU`, `ocr._paddle_device`). Not yet built or run on a card.

A scan reports what it is doing (`rfi_scan.ScanProgress` → `rfi_scans.stage/progress/detail/
heartbeatAt`, `RfiReview.tsx` `ScanProgressView`): step n of 8, a bar weighted by wall clock (OCR
gets 1-55%), the worker's own line ("OCR on page 41 of 103: M0.02 …"), run time and last update, and
a warning after 3 quiet minutes. A rescan that read shape text ran an hour behind one spinner before
this. Staleness is now measured from the HEARTBEAT (`rfiScanRules.scanIsActive`): from the start
time, a healthy hour-long OCR scan was "dead" at 30 minutes. Reviews and packages had the queued half of the same mistake: a review WAITING its turn has no
heartbeat and was timed from its plan, so a twelve-element named RFI on one busy worker showed most of
its reviews "the worker stopped responding". A QUEUED review or package now asks BullMQ for its job
(`queueJobs.jobAlive`, `queuedReviewJobs`, `rfiPackageRules.packageStale`: waiting is alive, gone or
failed is dead, a package STARTED over 10 minutes ago is dead); running reviews keep the heartbeat. Writes are throttled to one per 2s per
step and a failed write is a log line, never a failed scan.
A scan can be STOPPED (`POST /scan/stop`, the Stop button beside the scanning one). Before it existed
a scan could not be ended at all, and it came back by itself: a worker that dies mid-job leaves its
BullMQ job "stalled", and once its lock lapses (`WORKER_LOCK_DURATION_MS`) the restarted worker is
handed it again — once (BullMQ's default `maxStalledCount`); a second crash fails the job. That
resume is kept on purpose (OCR'd pages are saved, so it carries on) and now logs RESUMED and says
"Resuming after the worker restarted"; the run time keeps its real start. Stop marks the row
`failed` with an error starting `STOPPED_BY` (`rfiScanRules`, DTO `stopped`, shown as a plain line,
not an error), removes a job no worker holds, and cancels the step-2 plan waiting on it — linked or
orphaned. The worker sees it at its next progress write (`ScanProgress` reads the status;
`ScanStopped` is a BaseException so no per-page `except Exception` swallows it), and the save
transaction re-reads the row `FOR UPDATE` and rolls back, so a stopped scan never ends `completed`
and never saves findings. A job handed back for a stopped or finished scan is skipped.
`prepareStepTwo` also cancels a "with_code_checks" plan whose scan is no longer queued or running,
which otherwise blocked the next scan's plan for ten minutes.
A QUEUED scan says why it waits (`GET /scan` → `queue`, `rfiScanRules.queuePlace`: scans running
and scans ahead, or "no longer in the queue"): the worker runs `RFI_SCAN_CONCURRENCY` (1) scans
at a time across every project, so a scan pressed while another runs sat on "Waiting for a worker"
and read as stuck. The worker writes `status=running` ALONE before any progress column, so a
database missing that migration still sees the scan start; running with no step reads "Running"
with a hint to migrate and restart, never "Waiting for a worker".

Evidence boxes are PINPOINTED (`workers/src/rfi_pinpoint.py`): a check records the printed words
(`_term`, and `_near` for a tag's rating), the scan finds them inside the chunk box and shrinks the
box to them (JETRIGHT RTU-3: 2681x608pt → 36x26), leaving it alone when they are not found; the `_`
keys are always stripped before saving. A cell reading only "TBD" is named and grouped by its
table's heading ("TBD in FIRE RESISTANCE - WALLS & PARTITIONS (14 entries)") rather than one bare
"TBD" for the whole project, and a draft package's Discipline comes from the sheets it is on.

"Find RFIs in drawings" (`POST /projects/:id/rfis/generated/scan` → the `rfi-scan` job →
`workers/src/rfi_scan.py`) proposes RFIs the user did not type. The split of work is the whole
design: `workers/src/rfi_checks.py` DECIDES what is missing from the project's own data, and a
model only WORDS each finding as a question. A model asked "what is missing from these drawings"
writes a fluent, confident list with nothing to tell the real items from the invented ones, and
an RFI that is not real costs an engineer an afternoon.

Seven checks, each built for precision before recall — a missed gap is found the normal way, a
false one is a question someone has to answer:

  * `dangling_reference` — "SEE 5/S-501", "REFER TO SHEET A-301", with no S-501 in the set. Only
    references with a POINTER count (a callout slash or SEE/REFER TO/SHEET); a bare sheet number
    is a sheet naming itself. The reference must match the set's numbering by DIGIT COUNT
    ("5/C3" in a set numbered S-101 is a column mark), its prefix must be a discipline prefix
    (`classify.PREFIX_TO_DISCIPLINE`, not a second table), and it must not appear in any page's
    scraped title-block text (the sheet may be there with its number misread). A callout number
    must stand alone: without that lookbehind `ASTM A36/A572` is detail 36 on sheet A572.
    In a set numbered with letter pairs the prefix table lacks (AE, SF: ≥ 3 sheets, `_own_prefixes`) those pairs count, stacked without a dot too (VA-SCI's AE630).
    A STACKED callout counts too ("1" on one line, "S8.13" on the next — Madison 9358's bidder RFI,
    Add. 2 Q7), never on the index page, and only when the sheet is written with the mark (dot or
    hyphen) the set uses for that letter ("L-4" under "2" is a sink tag in a set of L1, L 100). A sheet named
    on a line with "DWGS/DRAWINGS DATED" belongs to an older set (Parks S001 "TAKEN FROM S301 ANGUS YOUNG DWGS
    DATED …") and is dropped everywhere; a callout within 60 characters of a legend label (DETAIL REFERENCE,
    MATCH LINE…) is a sample (8027 A001 "A1 / A112"). In a set
    writing every sheet of a letter with a dot, a token without one is not a sheet ("RUBBER SHEET /
    S174 SMOKE"). Over every set here it adds S8.13 only. "S0000 SERIES SHEETS" (or "S400x-1 SERIES") names a run of sheets, never
    one (Madison 9361), and in a set numbering its package after the sheet ("A1007-A-1", phase 1) a reference
    with another package digit ("A0010-2") is another package's sheet and is low. A pointer at an OLD sheet number — 3+
    digits, a letter the set uses, numbered unlike its sheets ("PER 15/S410" in a set of S4000-1) — is kept at medium;
    one that is a set sheet with a zero dropped ("S010" = S0010) is that sheet. Over the six bid sets it adds S400,
    S401, S410, S411 and A021, all on 9361. The title-block guard matches a WHOLE sheet number ("S400" is not in "S4000-1"),
    and a sheet LISTED after a pointed one is pointed at too ("ON S400 AND S401", `_LIST_NEXT`).
    Confidence: high when other sheets of that discipline are in the set, medium when some pages
    have no sheet number read (one of them may be it), low when the whole discipline is absent
    (probably not uploaded) or the suffix differs from every sheet ("S-501" in a set numbered
    S-101P — possibly another package). The suffix case was first written to DROP the finding,
    and the first screenshot of the review list is what showed a real reference missing.
    NOT UPLOADED IS NOT NOT ISSUED, and only the second is an RFI: the project's own SHEET INDEX
    (`sheet_index`: a page carrying "SHEET INDEX"/"DRAWING LIST" or titled just "INDEX" and ≥5 sheet numbers that are
    not themselves pointed-at references) decides. A sheet the index lists, and EVERY reference in
    a project with no index uploaded, goes to the notes ("upload the cover sheet") and never
    becomes a candidate. A full scan of eleven client sheets proposed A5.14 and A3.31 — ramp
    sections and an enlarged plan that are part of the set and were simply not in the upload.
    Notes that still use an earlier, shorter numbering ("SEE A/DS1", "SHEET S1 FOR FOOTING SCHEDULE" in a set of S101s: Madison
    9740) are ONE finding (`old_numbering`): three or more different numbers led by a pointer word. No other of 18 sets has more than two.
    A sheet one discipline's own list names and the set's index leaves out between its neighbours is raised when every other sheet of its
    letters was uploaded (`dropped_from_index`, Sioux Falls MH401, bidder question 74). A line out by one amount is one `grid_spacing` finding
    whichever two disciplines show it (`geometry_checks._moved`).
  * `unscheduled_mark` — PC4 on a plan, and a PILE CAP SCHEDULE listing PC1..PC3. Marks come from
    `chunk_identifiers` (the one identifier definition), never a re-derived regex. A family needs
    two scheduled marks before it counts as a schedule; the SCHEDULE PAGE counts, not just the
    chunk carrying the word, because schedules split across chunks; a mark must share the
    schedule's shape (a slab schedule of S1, S2 says nothing about S501) and must not be a sheet
    number (a small set numbered P1..P3 beside a P4..P6 fixture schedule) or the START of one
    (Victaulic's "FP3-1" is a sheet, not fire pump FP3). High when called out
    in two places. The cost of the page rule is blindness on a plan sheet that carries its own
    schedule — a missed finding, the direction an error here is allowed to fall. A schedule is a
    HEADING (`schedule_titles`: "FOR STUD RAIL SCHEDULE … SEE SHEET S5.131" points elsewhere and
    made a forming plan "the" stud rail schedule) named for the mark's FAMILY
    (`title_names_family`: SR is STUD RAIL or STUDRAIL, never LEVEL; S is not DOOR), and a mark
    followed by SCREWS/BOLTS/… is a product type ("TYPE S-8 PAN HEAD STEEL SCREWS"). The client
    rejected SR-25 "missing from the level schedule" and S8 "missing from the door schedule".
    A heading's ROWS may be separate text blocks: rows printed under it (`_under_heading`, 700pt
    down, 400pt either side) count with it — JETRIGHT's S1.02 prints "FOOTING SCHEDULE" 79pt above
    its F5.0 … F11.0B block, and the check reported "no schedule" on a set with one. Only a COMPACT
    heading block gathers rows (`SCHEDULE_HEADING_MAX_PT`): Leland S0.12's KICKER BRACE ANGLE
    SCHEDULE sits in a 2,724 x 649pt chunk, "under" it was half the sheet, and an embed plate's
    PLATE "A1" and a note's ASTM A325 made A8 "missing" from a schedule that lists no marks. A dot BETWEEN
    digits (F6.0) is matched only when the family's schedule writes its own marks that way
    (`_writes_dotted`), and then a plain F10 is not F1.0; a dot after the LETTERS (grid F.7) never
    is. Opening those schedules exposed three more false families, each now a rule: a schedule
    speaks only for its own DISCIPLINE's sheets; a sheet showing ≥2 unlisted marks of a family and
    more unlisted than listed uses the letters for something else (the roof plan's R7..R18 beside
    a railing schedule of R1..R6); and a mark followed by MIN/BATT/INSULATION is an R-value. Marks
    are reported AS PRINTED ("F6.0", "SR-25"), not as indexed. A catalogue part or a material grade is never a mark
    (`catalogue_ids`, applied to the schedule side too): Leland's "SIMPSON A34" angle was reported
    missing from an EPOXY ANCHOR SCHEDULE whose only A tokens were "A307 OR A36 STEEL" and ASTM A615. On JETRIGHT's 103 pages: exactly one
    finding, F6.0 on S2.01 — a reviewer's JR-001.
    A detail callout beside one of the set's UNDOTTED sheet numbers is not a mark either ("E4" over "A503", "E3 C1
    A503": Ops numbers details by sheet zone and sheets without a dot, so `detail_ids`' dotted pattern missed them and
    five callouts read as equipment/doors missing from a schedule), nor is a schedule title right after SEE/REFER TO
    on the line before ("ROLL UP GARAGE DOOR, SEE / DOOR SCHEDULE"). Over the ten local sets only those five go.
    A mark within 200 characters of a legend line "… MARK, REFER TO/SEE …" is the legend's sample (9361's foundation
    legend: F30 beside "ISOLATED FOOTING MARK, REFER TO ISOLATED FOOTING SCHEDULE"), and an ACI exposure class next
    to the word EXPOSURE ("F0, S0, W0, AND C0") is no column C0.
    A mark printed EXISTING beside it anywhere ("P-8 (E)") is existing equipment, which a schedule of new
    work never lists (Warner Park P-8/9/10). A schedule row listing a RANGE ("CH-1 THRU CH-4", THROUGH/TO, at most
    `MAX_RANGE` wide) lists every mark in it (Warner Park M800 chillers CH-2/CH-3).
    A schedule listing ONE mark of a family counts only as a row under a MARK column and only for a family of two
    or more letters (`_MARK_COLUMN`): 9361's masonry wall schedule lists MW-1 alone and MW-2 is drawn on five
    framing plans (bidder Q 02.27). Over the six bid sets it adds that finding only.
  * `unmarked_element` (`workers/src/element_marks.py`) learns a symbol from its OUTLINE strokes; when that finds
    nothing, a FILL colour that sits beside the marks is learned on its own (`_unmarked_of_style(nearest_only=True)`:
    a filled box is 1-3 paths, and a mark labels only the box nearest it, since filled columns sit closer than a
    mark's reach). 9361 S2000-1 fills every column grey and the one on grid H between 2 and 3 has no mark
    (bidder Q 02.31); over the six bid sets it adds that finding only.
  * `tag_value_conflict` — one equipment tag (letters-hyphen-number: RTU-3, CF-2) printed with
    two different ratings of one equipment unit (MBH, HP, CFM, GPM, KW, KVA, TONS, BTUH) on two
    SHEETS: RTU-3 at 80 MBH on P0.02 and P1.03, 100 MBH on P1.04 (a reviewer's JR-002). The tag is
    the entity match — it is what makes two numbers about one unit; a rating is the ONE value of
    that unit within 40 characters after the tag, cut at the next tag (a schedule row carrying
    INPUT and OUTPUT MBH gives neither); one sheet alone is two quantities, never a conflict; pipe
    sizes and dimensions are not ratings. High when two sheets agree against a third. Blind spot:
    a schedule pasted in as a PICTURE has no text — JETRIGHT's M0.02 and E0.05 are images, so
    CF-2's 2 HP against 2-1/2 HP is invisible to it. A tag printed with two values on ONE sheet is a
    type or two quantities and is never compared (Warner Park DL-1 at 220 and 225 CFM in two rooms;
    AHU-1's two coils, 90 and 12 GPM), nor is an air outlet printed with its neck size ("TG-1 14/8",
    "SG-1 12\"Ø") — each is set to its own room. Over the ten local sets that removes WP's six, nothing else.
  * `illegible_schedule` — a schedule pasted as a picture too coarse to read (page_ocr measured:
    under 72 DPI, full of text, mostly unreadable). One finding per sheet asking for a legible copy;
    no value is ever read off it. E0.05 is that case, which is why CF-2 is still not compared.
  * `open_item_note` — TBD / TO BE DETERMINED / TO BE CONFIRMED (high), TBC / ??? / PENDING …
    (medium), `<varies>` on a STRUCTURAL sheet (Revit prints it in place of a value: 9289's tank slab `TSE = <varies>`), and a length left as X's (`XX"`, `X'-XX"`; two X's in the inches at least, since a legend's
    sample symbol is `X'-X"`): over every local set exactly 9361 EP9-1, 9361 S2010-1 dowels and 9502 S800's
    control joints, all real. A POINTER whose sheet was never typed in ("SEE X/SXXX FOR JOINT INFORMATION", "SEE ______"; only after
    SEE/REFER TO/PER, and never one naming the sheet, "X/S3000-1", since looking there answers it) asks for the reference: 9358 S1.1A, S0.02
    and S8.10, 9361 S2010-1 and L1.1, all real. Grouped by the NOTE, so a TBD in the general notes of forty sheets is one finding
    with up to five evidence locations. VERIFY IN FIELD is NOT an open item: field verification is
    the contractor's contractual duty, not a question for the designer. Nor is a note that hands
    the item to another party (`_OTHER_PARTY`, read on the note's own sentence: BY CONTRACTOR,
    FABRICATOR, SUPPLIER, SHOP DRAWINGS, SUBMITTAL, IN FIELD, OWNER, ALLOWANCE…) — that is settled
    through their channel (Victaulic E0.1: fixtures "TO BE DETERMINED BY OWNER", "TBD … $2,500.00
    allowance"; a dot between digits is a decimal, never the sentence's end). Both are counted in the scan's notes.
    A COLOUR left open ("COLOR TBD", "CUSTOM COLOR - TBD") is picked from samples and counted the same way
    (Denver's nine), and TBC/TBD the set defines as a name ("BONDING CONDUCTOR (TBC)") is never a marker.
    "TBD" over "TO BE DETERMINED" on two lines is an abbreviation list (Parks/Ops A001); "COLOR SELECTIONS TO
    BE CONFIRMED" is a colour (8027 E300). Offsets come from `_upper`, a same-length uppercase: "ﬂ" uppercases to two letters and moved every
    quote after it (A-764 quoted a Braille line). A table is named by a line saying SCHEDULE/LEGEND/TABLE
    before any other, never by a copyright line. Denver 16 → 8, Bartillon 10 → 8, Ops 6 → 5.
  First run on three sets no check had seen (8981, 9610, River Bend, Dec 2026): 29 findings, 18 real, 11 false (62%, against 82% on the sets the
    checks were built on), and neither bidder question the drawings could answer. The false ones were legend samples and tokens shaped like sheets, each now a
    rule; `docs/concrete-check-backlog.md` "Unseen sets" has the table. Two more (9289, 8595): 15 real, 15 false (50%); then 9086: 3 real, 4 false, 8587: none, and 7662: 3 real, 5 false. Two concrete sets (7952, an underground garage: 1 real, 13 false; 7528, a fleet shop: 15 real, 10 false) make ten; 9740 (a small pump house: 2 false) eleven; a 383-sheet VA
    hospital wing (VA-SCI) twelve: 3 real, 63 false (5%), 52 of them from two drawing habits (lettered views of a detail, a building
    turned on the sheet). A band hall renovation (B615: 3 false) and a wastewater plant (Gatesville: 2 real, 3 false) make fourteen;
    a park shelter (9359: 1 real) and a bus wash addition (8238: 2 real, 6 false) sixteen, the first two picked because their bidders asked questions (0 of 2 findable
    ones found by the untouched code, 1 after). A Texas school addition (Cooper-ES: 0 real, 7 false) is the seventeenth. Six small sets (Durham, Grand Island, State
    Center, VA Tucson, two Suwannee: 1 real, 10 false) make twenty-three. Five more (Ray-Pec,
    Lake Myra, Blue Ridge, Rockford, VA Lexington: 5 real, 28 false, ten of those one building number stamped over every sheet number) make
    twenty-eight. Two complete new buildings (Solon, Weldon Spring: 0 concrete, 5 other trade, 4 false on 224 sheets) make thirty. A VA office's
    structural set and a school conversion (Gainesville, VIEW: 3 real, 1 other trade, 7 false on 86 sheets) make thirty-two.
    A VA clinic building and a hospital addition (Sioux Falls, Providence: 1 real, 12 other trade (nine of them one grid line), 8 false on 172
    sheets) make thirty-four.
    A VA intensive care addition and a school cafeteria's addendum sheets (Salem, Meridian: 0 concrete, 1 other trade, 2 false on 59 sheets)
    make thirty-six; by eye both hold a real concrete problem no check found (Salem's, a stair wall 11" apart between S100 and AE901, is now `wall_place_conflict`).
    A new two-story school (Jennie Dean: 2 real, 6 other trade, 17 false on 283 sheets) makes thirty-seven. Every sheet of it prints a ruler bar for
    each of 13 scales: `plan_match.scales_of` leaves a row of 6+ scales out, or a 1/8" plan is measured at 1/32".
    Quote 30%, the thirty-seven unseen sets together, for new drawings until another unseen set is run.
    An index listing ONE discipline's sheets speaks for that discipline only (State Center S001).
  * `missing_detail` (`workers/src/detail_map.py`, the PROJECT MAP) — a symbol or note pointing at a
    detail its sheet does not have: Leland S4.10 prints "T.O.C. SEE 24/S4.02" and S4.02 titles 6,
    11, 21 and 26 (a paid review had accepted that pointer as the answer). The map is each page's
    titled details, its section/detail symbols and the largest size each detail-number token is
    printed at, read once per `MAP_VERSION` (~1 s a page) and saved on `pages.detailMap`. A sheet is
    trusted only with ≥ `MIN_TITLED` (3) titles read, and a number printed ≥ `LARGE_SHARE` of its
    detail numbers' size is a title the reader missed, never a missing detail. A sheet not in the set
    is `dangling_reference`'s. Linked to library U-07, and by default to CE-06-03 and CE-04-11 (slab thickenings, thickened
    edges). It also reads a NOTE that says what it wants and points at a detail of something else (`wrong_details`: 9361's
    "THICKENED STAIR FOOTING PER 5/S3002-1", a BASEMENT WALL SECTION; the stair footing is 5/S3003-1): note and title share no
    word, two subject words each, and another detail carries ≥ 2 and over half of the note's. No shared word alone is noise
    (71 of 129 such notes on the garage); with the last rule it fires 3 times over the six bid sets, all real. 9361's
    `S3002-1` numbers and bubble titles without a scale line (`own_titles`) are read since `MAP_VERSION` 3. Its reverse is a review HINT, never a finding
    (`detail_map.unpointed_hint`, `rfi_review.unpointed_detail_aids`): titled details on a reviewed sheet that no
    symbol in the set points to, when the set points to at least half that sheet's details (TYP/plan/elevation/
    schedule titles skipped; only once every live page is in the map — nothing is read for it). Madison S8.10 details
    1 and 2 (bidder Q5, "where do these apply?"); as an RFI it was ~1 real sheet in 20 (Madison 7, UT Law 12, Denver 1).
    Reasoning and verification are told such a problem is WHERE the detail applies: the first paid run (Madison S8.10,
    anchor bolts) used the hint but asked 2/S8.10's rod embedment instead. Measured before shipping: 2 on Leland
    (24/S4.02, "SEE 0/S4.00"), 1 on UT Law. A title bubble naming the sheet its own detail is cut on, and a building's number stamped over
    every sheet number, are no pointers. A callout's padded number is its title's ("01/A-421" is detail 1), "21B/AE644" is view B of a titled detail 21 (VA-SCI), and a number BESIDE the
    sheet in a tag ("7 A-410") beats a room number printed above it (Denver: 7 findings → 3, all real). Tried and rejected at the same time: saving one AI
    reading per picture for reuse — a "note everything" reading held 69% of what element reviews
    needed, ran ~1,350 tokens, and at that length saves 7–10% on a whole-library run and costs more
    on one package.
  * `missing_plan_level` (`workers/src/plan_series.py`) — a level missing from a series of plans,
    the client's RFI 007 ("provide the forming plan at level 6"). A series is a whole title line
    "<…> PLAN - LEVEL n[-m]" (never ENLARGED/PARTIAL/qualified), needs three levels and two sheets,
    and only a level strictly inside its range can be missing. The SHEET INDEX is read as entries
    ("S2.103 Forming Plan - Level 3-4", line pairs or `| S2.106 | … |` table rows) and never as
    drawings: an entry for a sheet IN the set covers its levels (S2.103's own view title says only
    "Level 3"); an entry for the one sheet of the series the set lacks is the finding, naming it
    ("S2.106 … is in the sheet index but not in the set"); several missing is a partial upload and
    a note. With no index entry, another series of the discipline must show the level.
  * `schedule_plan_loop` (`workers/src/schedule_loops.py`) — a schedule row whose cell says SEE
    PLAN for a mark the plan labels "SEE SCHEDULE" (or PER/REF SCHEDULE within `BACK_PT`): each
    drawing defers the value to the other, so neither gives it. Read from WORD POSITIONS, never the
    chunk text: a heading is found per SCHEDULE word from the words printed right beside it (two
    schedules titled on one line keep their own titles), a row runs from a mark to the next mark on
    its line, rows must be contiguous below their heading (a note lower on the sheet starting with a
    mark is not a row), the heading must name the mark's family (`title_names_family`) and list ≥
    `MIN_SCHEDULE_MARKS` of it. Level-prefixed marks (1PB1) count as their family. A review passes
    every project page (`every=`) since the plan side need not be reviewed. Linked to F01, F02, F04,
    C01, B01. On Leland, UT Law, Victaulic and Concourse B (812 pages) it reads 51 deferring rows
    (Leland S9.01's PT beam forces, which the PT plans DO print) and raises nothing; the positive
    case is held by a drawing made in the test, so its real-set precision is unmeasured on a loop.
  * `undefined_tag` (`workers/src/undefined_tags.py`, text) — a tag drawn while ≥3 of its family are NAMED on the
    drawings ("GRAB BARS, TA-02", "TA-02: …", or in a legend) and it is not: Warner Park (Madison 9502) bidder Q42/Q46,
    "what is TA-01?". Never a family with a SCHEDULE (`unscheduled_mark`'s), more bare tags than named (a numbering),
    a sheet number, a SEE/REFER pointer, an R-value beside insulation words, or a bare use read by OCR. Medium: the
    specs may name it. Over every local set (1,723 pages) it raises TA-01/04/08 on A800 and Bartillon's GLT-9/GLT-12,
    which its own glass-type legend leaves out. `benchmarks/rfi_scorecard.py` scores it with the other checks.
    `benchmarks/rfi_precision.py` scores the other side — how many RAISED findings are real — against hand
    verdicts in `rfi_precision_verdicts.json` (set, check, subject → real / real-other-trade / false / unclear),
    re-running the text checks from the current code with the scan's scope filter and reading the rest from the
    last scan; a finding nobody judged is listed UNJUDGED, never counted. Run it before and after a check change.
  * `deferral_loop` (`workers/src/deferral_loops.py`, text) — two disciplines' notes each sending the reader to the
    other for one value: Warner Park S200 "SEE ARCH FOR LEDGE ELEVATIONS, TYP" and A400 "CONCRETE LEDGE - SEE
    STRUCTURAL FOR ELEVATIONS" (the paid element review's one good find there). A pointer names a DISCIPLINE ("SEE
    ARCH", "PER CIVIL"; "SEE PLAN" is another check's), only between two disciplines pointing at EACH OTHER, and
    both notes must share a value word (`FIELD`: elevation, size, location …) AND an element word — Ops' "EQUIPMENT
    SUPPORT FRAME; SEE STRUCTURAL" / "HOSE REEL SUPPORT, SEE ARCH" share words and name no value. Medium. Over all ten
    local sets (~1,700 sheets) it fires once, on that ledge. Not linked to a review question.
  * `pit_depth_conflict` (`workers/src/pit_depths.py`, text) — one sump, elevator pit or dock leveler pit printed with
    two depths by two DISCIPLINES ("36\" DEEP … SUMP BASIN" on P600, "24\"x24\"x3'-0\" DEEP SUMP PIT" on S8.00 — 9358,
    which agree). A depth counts only beside the pit's name in its own sentence and alone there; MIN/MAX never; a
    sheet printing two depths, three depths in all, or pits named for different uses (ELEVATOR/SEWAGE) are several
    pits and say nothing. Medium. Over the five bid sets it fires nowhere (9358's one pair agrees), so its positive
    case is held only by a test. Linked to CE-05-01-Q01, CE-05-02-Q02, CE-05-04-Q01. Nothing is built for embeds
    (CE-12-*): the bid sets hold no embed, anchor or sleeve question to build one against.
  * `slab_thickness_conflict` (`workers/src/sog_thickness.py`, text) — a slab-on-grade thickness an ARCHITECTURAL
    sheet prints ("8\" CONCRETE SLAB ON GRADE") that no structural sheet prints, when structural prints at least one.
    Projects carry several (8027: 4" and 8" at the apparatus bay), so it never asks for one. Only a thickness right
    before the words (never a feet-inch run, "3'-8\" SLAB ON GRADE"), never OCR text, and not when the note's own
    line or the next names an exterior or topping slab (STOOP, SIDEWALK, PAD, WALK-IN …): reading a wider window,
    a "STOOP" label near S101's "TYP 8\" CONCRETE SLAB" hid structural's 8" and raised a false 8027 finding. Medium.
    Silent on all five bid sets (only 8027's architect prints a thickness, and S101 prints both); positive case is
    a test. Linked to CE-06-01-Q01. 9358's walk-in recess (bidder Q3, 8" on FS4 vs 7" on FS7) stays with the AI
    review: FS7's 7" exists only as OCR text, read "T".
  * `trench_drain_missing` (`workers/src/trench_drains.py`, PDF) — a trench drain a PLUMBING plan tags (TD-1) and draws (two capped parallel
    lines, ≥ 8 ft, so never a shower channel) that no structural or architectural slab plan draws at the same place by grid names (`place`: one
    shared line one way is enough when three agree the other way; scales may differ). 9782 Ops Add. 5 Q11: nine runs down the garage aisles on
    P101B1/B2, only a dashed slope line on S101B/A101B. "(E)" and a structural plan naming trench drains are silent. The wash bays' drains agree
    there, as do 8027's and Parks'. Medium. Linked to FL04, CE-05-03, CE-06-06; `every=`. It needs the plumbing sheets in the project.
  * `floor_finish_conflict` (`workers/src/floor_finishes.py`, PDF) — a concrete floor finish at a door transition (two codes either side of one
    symbol) that no room it can see (no wall crossed) has in the room finish schedule's FLOOR column. 9782 Ops Add. 2 Q21-22: rooms 153 and 159.
    One finding per plan and schedule. A room number printed outside its own door is left alone. Exempt from the interiors scope topic, since only
    a finish plan shows where the concrete finish goes. Medium. Linked to CE-11-06. Its only finding over the eight bid sets.
  * `existing_wall_new_footing` (`workers/src/existing_walls.py`, PDF) — a bare EXISTING label whose leader ends at a wall carrying a mark of the
    new wall footing schedule (9502 S200 along EK, W24; bidder Q33), unless its elevations are printed as existing (EX TF). Medium. Linked to
    CE-04-04 and CE-04-08; `every=`. Its only finding over the eight bid sets.
  * `element_value_conflict` (`workers/src/two_values.py`, text) — one concrete element given two values on two sheets,
    the commonest real concrete RFI (Port Authority PAT-784.219's bidders: trench drain 4000 psi on S100 and 5000 on
    C706, housekeeping pads 6" against 4"). Reads three values: concrete STRENGTH right beside an element's name
    ("FOOTINGS 3000 PSI", "SLAB-ON-GROUND (F'C=4,000 PSI)"; INTERIOR/EXTERIOR make another element; masonry, grout and
    MIN/MAX never), housekeeping/equipment PAD thickness, and INSULATION under or at the edge of a slab. A sheet
    printing two values for one element, or three values in all, says nothing; a pad or insulation needs two
    DISCIPLINES (one engineer's 4" vault pad and 6" mezzanine pads on 9782 Ops S101A/S201 are two pads). OCR never.
    The FINISH of exposed block walls too: 9740 S102 glazed, A101 burnished (structural and architectural sheets only; CE-07-06, CE-07-11).
    A site retaining wall's MATERIAL too: CONCRETE RETAINING WALL sent to civil against civil's MODULAR / BLOCK one (9086 A101 / C500, bidder
    question 14; its only one over 15 sets), answering only retaining wall elements (CE-04-12, CE-10-07).
    The SOIL TREATMENT under sidewalks and flatwork too: Cooper ISD A100 lime stabilized, C104 chemical injection (bidder question 13; its only one
    over 24 sets), answering only the sidewalk element (CE-10-01).
    One strength FOR ALL CONCRETE in the structural notes against a lower one on another structural sheet too (`weaker_concrete`: Weldon Spring S-001
    5,000 PSI, 7/S-301's equipment pad 4000; its only one over 37 sets).
    Medium. Silent on all five bid sets; positive cases are tests. Linked to CE-01-04-Q01, CE-02-03-Q02,
    CE-09-03-Q02, CE-10-01-Q02, and by default to the elements CE-01-04 and CE-02-03 (their questions start unticked) and CE-04-06: a MAT's
    strength and thickness are read too (inches or feet). One DISCIPLINE printing two pads, mats or insulations has several, not only one sheet.
    Under the slab it reads the vapor retarder (mil), granular base and mud slab too (CE-02-01, -02, -04), only with the slab on grade named
    beside them, never a roof's or walk's, never a minimum; the six sets agree (Ops: 10 mil on 7 A and 3 S sheets), so it is silent there.
    CE-01-07-Q01 runs `missing_detail`, and vaults / below-grade rooms (CE-05-06) the basement wall checks.
    Slab ON METAL DECK too (CE-08-08-Q01): a note giving the deck and the concrete over it or the TOTAL ("3\" CONCRETE
    ON TOP OF 1.5VL20 FOR A TOTAL OF 4.5\"", 9358 S1.2A); a note whose concrete plus deck is not its own total is raised
    alone, and two disciplines giving one deck two totals is a conflict. "6\" SLAB ON 1 1/2\" DECK" never counts: some
    mean the total, some the concrete over the flutes.
  * `footing_top_at_slab` (`workers/src/footing_tops.py`, text) — a plan printing one footing top (TOF) as high as the slab it prints
    (TOP OF SLAB / T/SLAB), with ≥ 2 other tops, more of them, below it; the section sheet it points to is cited when its tops differ.
    Navy tower bidder Q23 (S-120 "TOF 100'-0\"" against D3/S-320's 97'-2"). Medium. Its only finding over the eight bid sets. Linked to F02
    and CE-04-04.
  * `mark_note_conflict` (`workers/src/mark_notes.py`, text, `SHEET_CODE_CHECKS`) — a plan note naming a mark and its element ("AT 'CF11-0C' FOOTING:
    … EXTEND KEYWAY TO 7'-0" BELOW TOP OF FTG.") against that mark's own schedule entry (7'-6"), when the length stands between the same words in
    both. Notes that differ among themselves, or two entries, say nothing. Medium. Its only finding over thirty sets; a schedule's bare number columns are not read.
  * `level_elevation_conflict` (`workers/src/level_elevations.py`, text; a head whose height is printed ABOVE its name is not read, 7662) — one named floor level marked at two heights
    on two sheets (a level head "SECOND FLOOR" over "114'-0\"" not updated after a floor moved). Only a line holding
    just the level's name (FIRST/2ND FLOOR, LEVEL 3, MEZZANINE, BASEMENT; never ROOF, never "… PLAN") with the height
    alone on the next line or after EL./=; a sheet giving two heights (split level), three heights in all, 10 ft or
    more apart (another datum) or under 1" say nothing. Medium. Two buildings sharing floor names would read as a
    conflict. Reads ~200 level heads over the five bid sets, all agreeing, so silent; positive case is a test. Linked
    to CE-01-02-Q03, CE-08-01-Q03, CE-08-13-Q02.
  * `door_not_on_plan` (`workers/src/door_tags.py`, text) — a door the DOOR / OPENING SCHEDULE lists (105D-4, 114B; a
    room number plus a suffix) that no floor plan tags, while a plan tags another door of the same room and the plans tag
    ≥5 scheduled doors. Warner Park (9502) bidder Q41, "where is opening 105D-4 on A101?". "SEE DOOR SCHEDULE" is not a
    schedule page, quoted or not (9361's plans print SEE "DOOR SCHEDULE - PHASE 1 …", and their keynotes 1187-02 read as doors); a plan page printing the schedule is not a plan; OCR may show a door, never list one. Medium. Over
    every local set it raises 105D-4 and Bartillon's 114B (drawn on A1.1A to the staff patio, untagged), nothing else.
  * `footing_size_conflict` (`workers/src/footing_sizes.py`, PDF) — the plan puts a footing mark right beside a detail
    symbol (≤ `NEAR_PT`, no other mark within `MARGIN_PT` more), a WALL / CONTINUOUS footing schedule with a WIDTH
    column gives that mark one width, and the detail prints one footing size ("20\"x12\" FTG", "2'-0\" WIDE FOOTING",
    attributed by its title) at least 2" different. Warner Park (9502) bidder Q38: W24 = 2'-4" on S002 beside 2/S800,
    whose TYPICAL STOOP prints 20"x12". Linked to F02; a review passes it every project page (`every=`). Over every
    local set it fires once, on that stoop — only Warner Park and Bartillon have a wall footing schedule it can read.
  * `wall_without_section` (`workers/src/section_cuts.py`, PDF) — a foundation wall run no section symbol cuts, on a
    foundation plan that cuts most of its walls. Warner Park (9502) bidder Q35/Q36: S200 cuts nearly every wall but not
    the ones along line 1 between EH and EK and along EK. Walls are read from the RENDERED page (S200 draws them as
    raster tiles): two long parallel lines 4"–24" apart at the printed scale, light between (a filled title-block band
    is not a wall), merged into runs and split where another wall ends against them (a T). A run ≥ 12 ft is cut when a
    symbol sits within 8 ft. Silent unless ≥ 3 symbols, ≥ 4 runs and ≥ 60% of runs cut — a plan relying on typical
    sections owes nothing (Denver S-101A 5/18, Bartillon S1.1A 8/32, 8027 S101 13/35 cut: all silent). A wall with an
    EXISTING label beside it, or at the end of that label's leader line, is skipped. Low confidence. Over every local
    set it fires only on S200: Q35, Q36 and two more uncut runs (the W24 wall at the top, a short W30 return). Linked
    to F02. Not read: 9782's foundation plans, whose titles are not in the text layer.
    Silent on a plan drawn in areas over several sheets ("FOR CONTINUATION SEE SHEET …", a match line: Jennie Dean).
    A section marked TYP also speaks for the next piece of the same straight wall across an opening (8238 S-101), never across a wall that meets it.
  * `wall_material_conflict` (`workers/src/wall_materials.py`, PDF) — a foundation plan cuts a CMU-wall section and a
    concrete-wall section through walls it draws ALIKE. Warner Park (9502) bidder Q26/Q27: S200 cuts 7/S800 "TYP REINF'D
    CMU WALL" through the W28 wall, drawn like the W30 wall 1/S800 "CONCRETE FROST WALL" cuts (concrete up to the floor,
    CMU above, was the answer). A section's material is its title in the project map (ends in WALL, names one of
    CMU/masonry or concrete); the wall it cuts is the nearest `section_cuts.read_runs` run within 8 ft; thickness is
    measured LINE CENTRE to line centre on the render (a hatched wall measures thin, so never matches a plain one; line
    weight does not move it). Same within 2". S200 reads both walls 16", which its own 1'-4" dimensions print. Low
    confidence, linked to F02, `every=` in a review. Over every local set (8 projects) only S200 cuts walls with both
    materials, and it fires once there.
  * `slab_opening_conflict` (`workers/src/slab_openings.py`, PDF) — an opening the architectural plan dimensions that the
    same floor's structural plan leaves out, or draws 3" or more another size (UT Law RFIs 005/006 are this kind). The
    architect's opening is a box with both diagonals AND a length printed with OPNG / OPENING that measures one of its
    sides: a crossed box alone may be a duct, a skylight or a shaft that starts on this floor. The sheets must be one
    floor ("7TH FLR"; a structural "P2 FLR" is the architect's "2ND FLR" only when structure has no level 2), one scale,
    and line up by grid names, and at least one other opening must agree. Pale grey lines on the structural sheet are the
    architect's background and never count as drawn. `_grid` reads ring bubbles even when one curve bubble on the page made
    `grid.styled_systems` skip them (garage A101x). One finding per opening across floors. Linked to O01, `every=` in a
    review. Fires twice over the six bid sets, both on 9361 and real: the shaft beside stair 05, absent from S1002-B ..
    S1006-B, and an opening at 7/D drawn 4'-0" against a dimensioned 3'-5 1/2". Floors are read from the title-block text
    only, so a set whose box holds just the sheet number is silent.
  * `wall_layout_conflict` (`workers/src/wall_layout.py`, PDF) — a wall the structural plan draws that the architect's plan does not:
    two capped lengths of one wall facing each other across a 2.5-12 ft doorway, each running back into a wall both draw, where the
    architect has no wall-weight line. Madison 9782 Parks bidder Q51: S100 draws one across LOCKERS 103, A101 none. One length alone is a
    pilaster and a foundation wall runs on under doors, so neither counts. Sheets are lined up by their WALLS (Parks numbers its grids one
    step apart): walls of one length and thickness vote, 3x the next shift, and 60% of structure's wall length must land. Any architectural
    plan that draws the wall silences it. Medium. Fires once over the six bid sets. Linked to C02, CE-04-08, CE-07-03/06/11; `every=`.
  * `wall_place_conflict` (`workers/src/wall_places.py`, PDF) — one wall dimensioned from the same grid line at two distances, on a structural and an
    architectural plan (VA Salem: S100 5'-9 1/2" from Q, AE901 6'-8 5/8"). Each sheet must PRINT its distance: the length's half either side of its text
    lands on the grid bubble and on the wall's face at the printed scale, so scales may differ and nothing is lined up. Same thickness, side and stretch,
    3"-24" apart; silent when any other plan of either discipline has the wall where the other one puts it, and on framing plans (beam beside deck edge).
    Comparing with walls the other sheet draws but does not dimension gave 52 findings, mostly noise. Bubbles pushed aside are read where their leader lands (`grid.single_bubbles`). Medium. Its only finding over 43 sets. C02 and the wall elements; `every=`.
  * `wall_thickness_conflict` (`workers/src/section_thickness.py`, PDF) — a structural plan draws a wall one thickness and the section cut
    through it dimensions another (≥ 3"). Madison 9502 bidder Q32: 2/S800's stoop wall is 8", S200 draws both stoops 12"; and 4/S802's gym
    wall is 2'-0" on a plan drawing and printing 1'-8". The section's length must sit on a level dimension line whose ticks measure it true
    at the printed scale and whose ends run on as wall faces; the plan is measured along the symbol's own cut line, unbroken lines only,
    any run of neighbours (a ledge) counting. SIM is skipped. Medium. Those two are its only findings over the six bid sets. Linked to C02,
    CE-04-08, CE-07-03/06/11; `every=` (the section's sheet).
  * `footing_without_piles` (`workers/src/footing_piles.py`, PDF) — a column footing with a printed load (KIPS, not KLF) and no pile
    dot in it, on a plan where ≥ 80% of ≥ 5 loaded footings have one. Madison 8027 bidder Q6: S002's footing at 10/A. A footing is a
    dashed outline with four corners round a grid crossing; a load belongs to the nearest one, which leaves stoops out. Read only when the
    sheet's stored text prints a load and PILE/PIER. Medium. Its only finding over the six bid sets, and the only sheet it can read there.
    Linked to F01, F04 and the elements CE-03-01..05, CE-04-01.
  * `footing_removal_narrow` (`workers/src/footing_removal.py`, PDF) — the demolition plan removes a slab strip ≥ 6" narrower than the new
    footing on the same centre line. Madison 9782 Parks bidder Q50: AD101's 2'-8" strips under S100's 4'-0" wall footings. A strip wider
    than its footing is working room and says nothing. Parks numbers its two grids one line apart, so the sheets are never lined up by names
    across disciplines: demolition plan → the architect's floor plan by name, floor plan → structure by walls (`wall_layout.shift`). A
    footing with no removal at all is not read. Medium, one finding per pair of plans, linked to F02 and CE-04-04; `every=` in a review.
    Only Parks has both plans to scale, and it fires once there.
  * `slab_recess_not_structural` (`workers/src/slab_recess.py`, PDF text and grids) — the first floor plan labels a recessed slab inside its
    grid and the foundation plan, at the same place by grid name, prints no recess, step or height within 1 ft of its own slab level.
    Silent when any structural note takes up recesses (unless the label says SEE STRUCTURAL), when the set names a basement, and for a
    keynote list. Upper floors are not read. Medium, linked to FL03, CE-06-02, CE-06-07; `every=` in a review. Silent on all six bid
    sets (9358 A1.1B / S1.1B agree); it fires on them with structure's T/SLAB hidden, and in its test. Precision elsewhere unmeasured.
  * `schedule_blank_cell` (`workers/src/schedule_blanks.py`, PDF) — one structural schedule row leaves blank a column all the other rows (≥ 4)
    fill, a dash counting as filled. 9782 Ops S002: LL4's live and snow load. Cells come from the ruled lines crossing the row, so a merged
    cell is never blank and a stroke fills one; two blanks make a column optional; remarks, detail, location and reinforcing columns are
    skipped. In `SHEET_CODE_CHECKS`, so every By element review runs it. Medium. One finding over the six bid sets (10 tables read).
    `unscheduled_mark` keeps one KIND of schedule per family apart (`_by_kind`: the architect's window W3 hid the Navy tower's masonry wall
    W3), reads a sheet's own schedule row by row when it is one table under a MARK column (`_tagged_beside`, ≥ 3 tags), counts a one-row
    schedule on another sheet (one louver schedule per building), and skips a sheet whose other table lists the letters (wind zones D1-D5).
    `open_item_note` skips a legend's sample, its letters spelled out beside it (`legend_symbol`: "TOF XX'-XX\"").
    `title_names_family` also reads an EMBED SCHEDULE as the schedule of EP marks, and CE-12-01 / CE-12-02 run `unscheduled_mark`.
  * `concrete_item_no_detail` (`workers/src/no_detail.py`, text) — bollards, equipment / generator / dumpster pads, pole, flagpole and sign
    bases a sheet calls for and NO sheet sizes (9358 M301 "REFER TO ARCHITECTURAL PLANS FOR HOUSEKEEPING PAD DETAILS", AS1.1 "SEE MEP AND
    CIVIL"). Any structural mention, a size beside it, a detail title or a pointer to a detail answers it; OCR text answers, never raises; silent
    unless every S and A sheet's text was read. A finding answers only its own item's element (`mark_is_element`). Medium. Four over the
    eight bid sets (9358 two, 8027, 9782 Parks), all real. Transformer pads are the utility's and not read. A slab the architect calls THICKENED and sends to structure is one of them (7528 A-521); a pad sized WITH APPROVED SHOP DRAWINGS is not,
    nor a flagpole or monument sign another sheet calls EXISTING (Weldon Spring).
  * `datum_conflict` (`workers/src/datums.py`, text) — the project's floor tied to two civil elevations: 9502 P201 "ARCHITECTURAL FFE: 0.00' /
    CIVIL FFE: 862.00'" beside A100's 100'-0" = 862.00'. Two SHEETS measuring from 0 and 100 is a convention, one sheet doing both is not. Medium,
    CE-01-03. Its only finding over the eight sets. Both are `SET_CODE_CHECKS`: kept whatever sheets the review read.
    Also NO tie at all (`floor_not_tied`): civil prints ONE finished floor ("FF: 976.00"), three or more A / S sheets measure from 100'-0", and no
    sheet joins them, prints the civil value on a building sheet, or puts 100'-0" on a civil one (9359 bidder question 5; the addendum added the note). Silent
    when a numbered C, A, S or G sheet has no text. Fires on 9359 and 9358 only over the 23 local sets.
  * `stair_gap` (`workers/src/stairs.py`, text) — cast-in-place steps whose construction is not in the set (9358 AS1.2 "CAST IN PLACE CONCRETE
    STEPS - SEE CIVIL", and no civil sheet mentions stairs, steps or stoops; a note pointing nowhere needs structural and civil both
    silent), or a flight that does not add up (A3.5 "16 RISERS @ 7" = 9'-7""; allows 1/8" a riser). Pan and precast stairs are the
    supplier's; a discipline with a sheet under 400 characters of text is never called silent. Medium. Both 9358 findings are real, none
    on the other five sets. CE-09-01 and CE-09-02 run it.
  * Retaining walls (CE-04-12, CE-10-07) and basement walls (CE-04-09) run the wall checks by default; `schedule_blank_cell` also reads a
    schedule with its marks along the top (`across`, gated on a "… MARK" label: 9361 S3002-1), and `_MARK_COLUMN` accepts up to three words
    before MARK. All silent on the six bid sets. Do not compare T/W minus T/FTG with a "max retained height": RW-1 has 7'-0" of wall and
    about 3'-0" of fill.
  * `schedule_missing` (`workers/src/missing_schedules.py`, text, `SHEET_CODE_CHECKS`) — a structural detail leaves a column, footing, pier, pile, beam,
    wall or lintel size to a schedule no sheet has: Madison 8981 S-541 "(SEE COLUMN SCHEDULE)" eleven times, S-501 "FOOTING REINFORCING (SEE SCHEDULE)"
    (added by Addendum 2). A mark legend's sample is skipped; silent without a sheet index, or when a structural sheet it lists is not uploaded or not read.
    A plan's symbol list ("INDICATES CMU LINTEL LOCATION, SEE LINTEL SCHEDULE") is skipped (VA Providence). Medium. Those two are its only findings over eleven sets, so its precision elsewhere is unmeasured.
  * `base_plate_missing` (`workers/src/base_plates.py`, text, `SHEET_CODE_CHECKS`) — a steel column size on a FOUNDATION plan (never one that is also a framing
    plan) that a base plate schedule keyed by column size leaves out: Durham S1.2's HSS8x8 on CF9 against S5.1's HSS4x4 / 5x5 / 7x7 / W8. Outside size or nominal depth
    only. A schedule for one use (BRBF) is skipped; a size tagged BPn or printed beside BASE PLATE anywhere is answered. A COLUMN schedule is never read for
    columns: it lists posts that start on a beam (Gainesville SJ-601). Medium. Its only finding over 44 local projects.
  * `existing_foundation_joint` (`workers/src/existing_joints.py`, text, `SHEET_CODE_CHECKS`) — a structural note matches the new footing's bottom, top or
    step to the existing one (or abuts it) and no structural sheet dowels, drills, isolates or details new foundation to existing. Rockford S101 / S102, which
    Addendum 3 answered with drilled rebar. A slab's dowels are no answer, an EXISTING FOOTING label alone no meeting; an answer counts in any word order (a turned
    sheet's OCR lines come last line first). Medium. Its only finding over 35 sets; three others meet and all detail the joint.
  * `parapet_not_structural` (`workers/src/parapets.py`, PDF) — an architectural detail titled a parapet draws CMU standing on metal deck and
    no structural sheet mentions a parapet beyond typical notes and load tables. Navy tower bidder Q30/Q31 (A-522 A1, C2, C4). One finding per
    detail sheet, citing the framing plans of the floors the details are called out on. Medium. CE-07-08; `every=`.
  * `section_extent_unclear` (`workers/src/section_extents.py`, PDF) — one straight foundation wall cut ≥ 40 ft apart by two different sections
    of one sheet with the SAME title. 9361 bidder Q30 (4 and 5/S3002-1 on S1000-B). The wall must be drawn unbroken from cut to cut with no other
    wall ending against it (`drawn_solid`, read off the picture): `section_cuts.read_runs` breaks a wall into other pieces when one symbol's fill
    renders differently, so its pieces only say where a wall lies. Medium. F02, CE-04-08, CE-04-09, CE-05-06; `every=`.
  * `opening_wider_than_lintels` (`workers/src/wide_openings.py`, PDF) — curtain wall / storefront types wider than the largest range in a
    structural lintel schedule, brick on the exterior elevations, and no structural sheet mentioning glazing. Navy tower bidder Q53 (43'-8 1/2"
    against 12'-0"). LOW. O01, CE-07-05; `every=`.
  * `roof_plan_missing` (`workers/src/roof_plans.py`, text, `SET_CODE_CHECKS`) — roof deck (RD-1) in the deck schedule and marked on a plan, a sheet
    index in the set, and no line anywhere saying ROOF PLAN. 9361 bidder Q8. Medium. CE-08-08, CE-08-14. These four raise one finding each over
    the eight bid sets, all on the bidders' own questions, so their precision on other sets is unmeasured.
  * `empty_tag` (`workers/src/empty_tags.py`, PDF) — a tag symbol on an architectural or structural plan with nothing written in it. The sheet's own tag
    shapes are learned from the white masks a CAD export draws (8+ of one shape, one label with a digit in each); an empty one must have every edge drawn
    and a blank picture inside, since bare masks also hide lines. Madison 7528 bidder Q8 (A-104, rooms 1003/1007). High. It learns a shape on ~420 of 610
    plans over 17 sets and raises that one only. CE-07-03/06/11.
  * `design_delegated_drawn` and `pit_base_missing` (`workers/src/pits.py`, text) — a note leaving a concrete item's design to the contractor beside a detail
    giving its thickness and bars; a pit, tank or vault detailed off the structural sheets with nothing said about what is under its slab. 7528 AS-003's
    fire test pit, bidder Q38 and Q34. CE-05-05. `expansion_joint_no_floor` (`workers/src/expansion_joints.py`, text) — a wall expansion joint detail titled
    at a grid line that no floor detail or structural sheet mentions (7528 A-551, bidder Q44). CE-01-06. All three medium and `SET_CODE_CHECKS`; each fires
    once over 17 sets, on the bidders' own question.
  * `wall_top_missing` (`workers/src/wall_tops.py`, PDF) — a detail sheet sends the top of wall to the grading plan, a civil / landscape plan calls out
    more such walls than all of those plans print TW elevations. Madison 8595 (Add. 4: L500, L100 four walls, L200 two tops). A count, never a match of wall to
    top. Medium. CE-04-12, CE-10-07, CE-10-08; `every=`. Its only finding over 13 sets. Foundation walls with no T/W beside them are NOT checked: tried,
    and a general note, a top round the corner or tops at doors answered them.
  * `topping_conflict` (`workers/src/toppings.py`, text + PDF) — a concrete topping the architect refers to structural, with another
    thickness than every one structure prints, or called gypsum where structure has only concrete. 9361 A0000-1 dimensions its split slab
    topping 4", the framing plans say 3 1/2"; 9782 Ops A308 says 3" GYPCRETE, S002 3" bonded concrete. Without "SEE / REFER TO STRUCTURAL"
    in the architect's note nothing counts: it may be another topping. A thickness that is only a dimension is read by following the note's
    leader to its layer, and must be true at a standard scale. Medium. Those two are its only findings over the six bid sets. Linked to
    CE-08-17 and CE-11-07; `every=` in a review, which keeps a finding when either side's sheet is read. CE-07-09's ledges are `deferral_loop`'s.
  * `tag_missing_length` (`workers/src/tag_lengths.py`) — a plan that tags a mark WITH its length at least
    5 times ("DP24B-96'-0\"") and prints it bare once or twice ("DP24B"): that copy has no length. Denver PD
    RFI 001 Q1 (S-101A, the pier at grid 6). Three or more bare copies is a legend, not a slip. Over 654 sheets
    (Denver S+A, UT Law S+A, Victaulic) it fires once, on that pier. Linked to F04. A BOXED tag (mark over its length, "PC2" / "31'-0\"") with a
    dash there counts too: structural plans, one letter family set-wide, ≥ 20 with a length and ≤ 4 dashes. VA-SCI's PC1/PC2 is its only finding over 19 sets.
  * `pier_off_grid` and `pier_above_grade_beam` (`workers/src/pier_geometry.py`, foundation plans only) — Denver
    RFI 001 Q2 and Q3. Piers are RINGS 1'-6"–5'-0" across at the printed scale (a dashed circle of short pieces or
    curves; each piece votes for a centre one radius along its normal; a ring with a word inside is a section
    symbol or bubble). Q2: a ring 3"–12" off its nearest grid line, with no length written ALONG that direction
    within 9 ft (an elevation is not one) — further off is placed by something else. Q3: a box tag (mark over
    elevation, "DP24B-8'" / 93'-3") names the nearest ring's top; a "B/GB=" note whose leader dot lands on that ring
    gives the beam bottom; a top matching no landing and above the lowest is flagged (S-101A: 3 of 4 such piers
    match exactly). Over 968 pages (Denver S+A, UT Law S+A, Victaulic, two more) each fires once, on the RFI's pier.
    The foundation-plan gate carries Q2's precision: run on every page it also fires on three UT Law framing plans.
    Linked to F04, C03 / B03.
  * `pilaster_width` (`workers/src/pilaster_width.py`) — Denver RFI 002 Q3: S-101B draws the pilaster at 4/D 3'-0"
    wide and its symbol (TYP 6/S-323) sends the reader to a TYPICAL PILASTER view dimensioned 1'-3" + 1'-3" = 2'-6". Plan
    side: a dashed outline 1'-0"–6'-0" across on a wall that runs on past both sides (a corner pilaster has its own view),
    the one nearest the symbol within 8 ft and clearly nearer than the next. Detail side: the cell above the detail's big
    number, only a view titled TYPICAL … PILASTER (never corner/end/section/"AT"), and its one row of lengths along the
    view's wall (one row only; two that disagree say nothing). Flags a difference ≥ 3". Every typical pilaster on S-101A/B
    is drawn 3'-0", so an odd-one-out rule would not see it. Linked to C01 and CE-07-02-Q02. A review passes it every
    project page (`every=`) since the detail sheet need not be reviewed. Over 654 pages (Denver S + A, UT Law S + A,
    Victaulic) it fires once, on the RFI's pilaster.
  * `detail_location` (`workers/src/detail_location.py`) — Denver RFI 002 Q2 ("verify pilaster size at grid 8/C"): the
    symbol at 8/C on S-101B points to 10/S-323, titled "PILASTER AT 8/B.7", and S-101B has no grid B.7 (the detail prints
    no pilaster size either). A detail's title is the text on its big number's row; only "AT <a>/<b>" with grid-shaped
    names counts ("AT 3/S-201" is a sheet). A name must be on NEITHER axis of ANY plan pointing at the detail, each read
    with ≥3 names a way — a partial plan not reaching the line is the false finding this guards. Linked to C01 and
    CE-07-02-Q02; a review passes it every project page (`every=`). Over 654 pages (Denver S + A, UT Law S + A,
    Victaulic) it fires once, on the RFI's detail — but only ONE detail in those sets is titled at a grid pair, so its
    precision on other sets is unmeasured.
  * `deferred_at_grid` (`workers/src/deferred_at_grid.py`) — Denver RFI 002 Q1 (corner pilaster sizes at 1/A and 7/A): 6/S-323
    has a view titled "CORNER PILASTER AT 1/A & 7/A" whose only distances read SEE PLAN, and S-101A/B print no length
    there. A view title is a BOLD line "<element> AT a/b [& c/d]" (notes are not bold; underlines were tried and leaders
    run under notes too); the view is what lies above it with no bold title nearer below, and counts only with a bare
    SEE PLAN and no length ≥ 12". On every plan pointing at the detail whose grid has the names, a crossing with no length
    within 4 ft is unanswered; one plan dimensioning every crossing answers it. Linked to C01 and CE-07-02-Q02. Over 654
    pages (Denver S + A, UT Law S + A, Victaulic) it fires once, on the RFI's corner pilasters — the only such view there.
  * `grid_mismatch` (`workers/src/rfi_grid.py`) — one grid line named differently by two
    drawings: the structural sheet's row 6 is the architectural sheet's row 9. Built from a real
    client RFI ("CONFIRM THE GRID LAYOUT", S2.105 against A3.01) that the three text checks
    scanned and found nothing in, because the fact is not text: a grid bubble is a circle and a
    word, and neither survives into a chunk. So it is the one check that reads the PDFs —
    `rfi_scan.load_grids` downloads each document, `grid.styled_systems` finds every grid on a
    page GROUPED BY DRAWING STYLE (colour + clustered size), and the result is cached in Redis per
    (document, page) under `GRID_CACHE_VERSION`, since a document's bytes never change.
    Style grouping keeps two grids on ONE sheet apart (a structural plan drawn over an
    architectural background, each in its own bubble style) — pooled into one axis, `axes` keys
    by label and the two are indistinguishable. Annotations are stripped first
    (`grid.without_markup`), and that rule was paid for: PyMuPDF reads annotation appearances as
    page content, and the client's marked-up copy of S2.105 carried a pasted "Snapshot" STAMP of
    the architectural grid beside the structural one. The check read it as a second grid the
    engineer had drawn and reported a within-sheet finding that the issued drawing does not
    contain. A finding must come from the drawings as issued — the clients send them unmarked,
    and a marked set and a clean one must give the same answer (they now do: both sheets,
    identical fingerprints). Stripping is on the in-memory copy of a temp download only; it
    bumped `GRID_CACHE_VERSION` to 2. The same leak affects `get_text` at ingest (a FreeText
    markup note lands in the chunks) and is now fixed there too: `processing._process_page` strips every annotation on its in-memory copy (a stamp's words come back from `get_text`, and every note is drawn into the render OCR and the vision pass read); the stored PDF keeps them. `grid.without_markup` deletes `page.first_annot` until none is left, never a list taken up front: deleting a note also deletes its replies (a Bluebeam/Acrobat comment thread), so the list then holds a reply already gone and PyMuPDF raises "Annot is not bound to a page" — every page of such a PDF failed, on every retry (Dec 2026, a 74-page upload; `test_markup_with_a_reply_thread_is_removed_too`). `grid.bubbles` could not have
    been reused — its 30-45pt window was set on one ARCH E1 sheet and saw NO grid on this 36x24
    set, and it refuses secondary labels like `F.7`, which is exactly where one naming put a line
    the other called `G`. Sizes are clustered, not bucketed: 26.9 beside 27.0 is one drafter's
    bubble, and a 2pt bucket edge between them split one grid into two. Two grids are laid over
    each other by TRANSLATION only (no scale search; a different scale is a missed finding), and
    the offset must be unambiguous — a regular bay lines up with a copy of itself shifted one bay
    nearly as well as with the original, and that shift renames every line, so the best offset
    must beat the runner-up by `MIN_MARGIN` lines and cover half the smaller grid. On ONE page
    the offset must be zero. Across pages only DIFFERENT disciplines are compared (or a sheet
    with no discipline read) — two structural levels whose grids differ are usually two parts of
    a building, and the flip side is that ONE sheet alone finds nothing: the structural and the
    architectural plan both have to be in the project. Fingerprinted on the unordered renamed
    pairs, so the same disagreement seen from several sheets is one finding. Pages are compared only when they PRINT A COMMON SCALE
    (each page's `plan_match.page_scales` travels with its grid, `GRID_CACHE_VERSION` 4), and a grid
    whose label is bubbled at two places along its axis (two views on one sheet) never across pages:
    S1.102 (1/8") against A3.36 (two 1/4" details) was reported as grid 4 = grid 1. ONE naming
    dispute between two disciplines is ONE RFI (`_merge_by_discipline`): the full-scan audit
    turned the client's RFI 002 into five findings (two sheet pairs, both axes) where the team
    wrote one. Cross-page findings between the same two disciplines merge when their renamings
    agree; one that contradicts the merged mapping is a separate dispute — unless it agrees on at least `MIN_AGREE` (6)
    pairs and under a quarter clash (a near-coincident secondary line read a step off: UT Law S0.302's "5 = 8.2" beside
    fourteen agreeing pairs split RFI 002 into four findings once the scope fix stopped hiding them); a lone finding keeps its
    old fingerprint so an RFI already accepted from it is not proposed again. The highlight is ONE END of the
    renamed lines, never their union, which spans the sheet. `RFI_GRID_CHECK=false` skips it.
    A grid is kept per SHEET, so `MAX_SYSTEMS` (600) counts gridded sheets: at 80 the UT Law set
    (103 grids) dropped its architectural sheets when the structural set was uploaded first, and
    RFI 002 depended on upload order (e2e, Dec 2026).
    A sheet drawn at another size than its title block prints is not compared either: when the lines two sheets
    name ALIKE sit in one proportion at a ratio other than 1 (`rfi_grid.another_size`, ≥ 4 lines), the naming agrees.
    9782 Ops S300 is 1" = 20' under a printed 1/8", and read "8 = 9, 11 = 16, 13 = 23.7" against P101B1.
    `leader_target` takes one index of line ends built per PAGE (it was rebuilt for every bubble: over 6 minutes of
    grid reading on Ops' plumbing sheets and not done, now under a minute, same answers on 818 bubbles).
    `align` refines the winning vote bin by trying the median of EACH of its three bins and
    keeping the best: one median over all three was pulled off a true offset sitting just past a
    bin edge (A1.01 against S2.01 at -27.3pt landed at -22.8, matched 2 lines instead of 17) and
    JETRIGHT's whole lettered axis, renamed one step (U = T, T = S …), went unreported.
    BUILDING LINES ("BL-1", "BL-A", in a rounded box, `grid._building_line_boxes`; `GRID_CACHE_VERSION` /
    `STYLED_VERSION` 10) settle an even grid named one step off: 9782 Parks A101 numbers the lines between BL-1 and
    BL-11 2 .. 10 and S200 1 .. 9, and on a regular bay both namings fit equally. Only on a TIE does `align` retry
    every half point across each candidate's bins (`_scan`) — on a clear win a scan reaches the tolerance's edge for
    coincidences (JETRIGHT's F read as D). A building line against an ordinary line is never a renaming (Ops BL-5 on
    13/6). `page_grid_with_bubbles` leaves them out, so `transposed` and every crossing reader see what they did. A
    sheet of several views keeps an axis whose every line is bubbled more than once at one position
    (`GridSystem.usable_axes`: A101's first-floor and mezzanine plans share the numbered lines). Five local sets: only
    the new A101/S200 finding (bidder Q51's likely cause); Parks' mechanical sheets join the plumbing dispute.
    DIAMOND bubbles (`grid._diamond_bubbles`, `GRID_CACHE_VERSION` / `STYLED_VERSION` 11, `FACTS_VERSION` 10): Madison
    9086's S sheets draw each as four 45-degree strokes. Wall and note tags are diamonds too, so a row counts only when
    its names run in order and most have a line running ≥ 3 widths ACROSS it (`_line_runs`; grids 7-45, tag leaders
    0.8-1.6). `1*` / `B.5*` are names (a second building's grid), never `1`. Over 15 sets only 9086 gains grids; its one
    new finding is real (line 13 sits 4" apart on A101 and S101), and `grid_spacing` files the same distances on a
    second pair of the same two disciplines as ONE finding.

**The whole UT Law set (351 sheets, Oct 2025 issue) against the client's 17 RFIs.** Seven of the
17 cite sheets this issue does not contain (A3.27–A3.35, issued later) and RFI 010 quotes a later
column schedule; of the rest, code can only reach 002 (grid naming) and 007 (Level 6 forming plan)
— the others are geometry (slopes, openings, a column moved) for the AI comparison or a person.
The first scan found both, as 3 + 2 findings, beside 11 false ones; the scan now returns exactly
TWO findings, both real. Each false one is a rule and a `rejected` entry in `utlaw-false-findings`:
the drawing INDEX is not a schedule ("A1.26 STOREFRONT SCHEDULE" made unit types S1A… storefronts;
`without_index_entries`, index-sheet marks are never drawn marks); UL/ULC design numbers and ASTM
standards are not marks (`in_listing`: "D900 Series", "Design Nos. L501", "ASTM C578"); a mark
followed by a size is a steel section ("L2 1/4X2 1/4"); a ONE-letter family must be the schedule's
head noun, spelled out ("CLASS B TENSION SPLICE" is not a Column schedule, nor is CMU); "COVER
SHEET L000" is a name, not a pointer; "BY FIELD TESTING" and "to be determined on the basis of …"
are not open items; sheet numbers may carry THREE decimals (S2.106 — the old two-digit pattern
made every UT Law structural sheet invisible to the index and to references, and let the wording
guard pass an invented one); "INDEX TO DRAWINGS" is an index heading; and a line with two names
(structural 2.3/2.4) agrees with either in the grid merge (`rfi_grid.line_aliases`), which had
split RFI 002 into three. Such a line is now written with BOTH names ("3.2 = 2.3/2.4") from the moment
a sheet pair is compared: which name a pair matched depended on fractions of a point, so the offline
sweep filed the one dispute under a different fingerprint each run (found in one pass, "new" in the
next, and once without A3.01). Every sheet is collected; `MAX_EVIDENCE` is applied when the finding
is written, one piece per sheet first, alternating namings, most renamed lines first
(`_pick_evidence`). A lone fingerprint seen on 3+ sheets is written as the merged dispute, and a
merged dispute is fingerprinted by its two DISCIPLINES only — with the renamed lines in it, every
review (which compares its own sheets) and the scan (all sheets) filed the same dispute as new. A template question is refreshed to the current template on re-scan.

**Dismissals can be remembered** (`rfi_dismissal_rules`, `workers/src/dismissals.py`). Dismiss asks
WHY (`DISMISS_REASONS`, stored as `rfi_candidates.dismissReason`/`dismissNote`) and offers "never
raise <item> again" (scope `item`: the mark, tag or missing sheet, saved per finding as
`rfi_candidates.itemKey` from `dismissals.ITEM_FACT`) or "never raise any <F> mark again" (scope
`family`, mark checks only — R7..R18 that are insulation values). The scan and the review drop a
covered finding BEFORE wording and saving, so a rescan from scratch, a new fingerprint for the same
item, or a review does not bring it back, and the notes count what was left out. Creating a rule
also dismisses the other PENDING findings it covers, in the same transaction — otherwise the
scan's "no longer produced, so resolved" deletion would silently remove them. Restoring the
finding deletes the rules made from it; Settings lists every rule with Forget. The family rule
lives twice (`dismissalFamily` in `@cdip/shared`, `dismissals.family`) and both read
`packages/shared/fixtures/dismissal-keys.json`. Rules are per project and per check: a family
dismissed for `unscheduled_mark` still reaches `schedule_plan_loop`. An item is one item however it is printed
(`same_item` / `sameDismissalItem`: PC4 on one sheet is PC-4 on the next, and which form a finding carries
depends on the sheet it met first; a dot is part of the mark).

Only `kind="text"` chunks are read — a description is a vision model's account, and a finding
built on one would be a model's claim wearing a check's confidence. Each check caps at 100
findings strongest-first and SAYS so in the scan's `notes`, which also record every check that
could not run and why ("no sheet numbers read yet"), because "found nothing" and "could not look"
are otherwise the same empty list.

The model (`RFI_PROVIDER` / `RFI_MODEL`, cheap tier by default; `RFI_AI_WORDING=false` for none)
sees a batch of findings with their facts and quotes and returns `{"items":[{index, subject,
question}]}`. `parse_wording` drops an index outside the batch and BOTH answers to an index given
twice, and `wording_is_grounded` then rejects any item that names an identifier or a number found
in neither the finding's facts nor the drawing's own words — falling back to the check's template,
never through to the RFI. Page numbers are allowed ONLY as "page N" for a page the evidence is on:
the first version allowed them bare, and since the evidence sat on page 12, "the 12 inch pile cap"
passed — on a 400-page set nearly every small number is somebody's page number. The end-to-end
run proved the guard with a stub that invented a sheet: that finding kept its template wording.

What lands is a CANDIDATE (`rfi_candidates`), not an RFI: no number, not issued. UNIQUE on
`(projectId, fingerprint)` — built from the check and the identifiers, never the wording — makes
a re-scan idempotent: a dismissed finding stays dismissed, an accepted one is not re-proposed,
only NEW findings are worded (a re-scan of an unchanged set makes zero model calls), and a pending
finding the scan no longer produces is deleted because a revision resolved it. Accept
(`routes/rfiGenerated.ts`) CLAIMS the candidate with a conditional `pending → accepted` update in
the same transaction that allocates the number, so two people accepting one finding get one RFI
and one 409. It becomes an OPEN RFI pinned by page and bbox at every evidence location, filed
under its sheet's discipline, `source = "generated"`. The review step stays even though the goal
is "the system writes the RFIs": a check cannot know a sheet was left out of the upload on
purpose, and an issued number is quoted in correspondence. "Accept all high" is the one-click path.

Both creation paths — typed and accepted — go through `apps/api/src/rfiStore.ts`: one number
allocator, one `resolvePins`. Writing it found the drift it exists to prevent: the add-location
route refused a document from another project, and the CREATE route did not, so a member of one
project could pin a page of another and read its filename back out of the export.

The export's third sheet, "Unreviewed findings", carries pending candidates with the drawing's
own words and whether AI or the template wrote each question — never mixed into the log, since a
finding was not issued to anyone. The usage kind `rfi` exists in the three places `vlm` taught:
`usage.KINDS`, the `UsageKind` enum and the `@cdip/shared` union (whose `Record<UsageKind, …>`
dashboard label makes the third a compile error). A scan stuck `queued`/`running` for 30 minutes
is presumed dead (`rfiScanRules.scanIsActive`) — otherwise a worker that died mid-scan would
disable the button for the life of the project.

`RFI_THINKING=off|minimal|low|medium|high` is the stage's own reasoning switch, read per scan by
`llm.stage_thinking` and passed as `llm.complete(thinking=…)`; unset leaves the global
`CLAUDE_THINKING` / `GEMINI_THINKING_LEVEL` in charge, which is exactly what every other call
site still sends. One vocabulary maps onto four API shapes: a Gemini 3 LEVEL (`off` is `minimal`,
the bottom rung — there is no zero), a Gemini 2.5 BUDGET, adaptive thinking + `output_config.effort`
on Claude 4.6 and later, and `budget_tokens` on Haiku 4.5 and older (both version-sniffed, never
a model list). A budget or a raised level is spent from the SAME output cap as the JSON, so an
explicit setting ADDS its headroom to `max_tokens` — otherwise turning thinking up truncates the
reply it was meant to improve. A refused setting walks the same ladder the global one does
(gemini-3.1-pro-preview has no `minimal` and runs at `low`; Opus 5.5 cannot disable and runs at
low effort), but is latched per (model, setting) in `_stage_thinking_latched`, never in the global
latch: one stage's choice must not change what the summaries on the same model send.

Every `Reply` now carries its own tokens, model and the thinking config actually SENT, plus
`thinking_adjusted` — which cannot be derived by comparing strings, since a 2048-token budget IS
what `low` means on Haiku and reads nothing like it. `rfi_scan.WordingUsage` sums them onto
`rfi_scans.usage` (JSON: provider, model, asked vs sent thinking, calls, failed calls, input,
output, thinking tokens, cache reads), and the RFIs tab shows it under the scan button with the
API's price (`rfiScanRules.scanUsage` + `usage.estimateCostUsd`) and the project's all-scan total
from `usage_events` (`GET /rfis/generated/usage`). Thinking tokens are `null`, not 0, on Claude:
Anthropic folds reasoning into `output_tokens`, and 0 would claim the model did not think. A
re-scan with nothing new records `calls: 0` — "this cost nothing" is the answer being asked for.

"Rescan from scratch" (`POST /scan {fresh: true}` → `rfi_scans.fresh`, read by the worker off the
scan row rather than added to the job contract) exists because the ordinary scan is idempotent by
design and therefore looks broken once every finding is decided: nothing to review, 0 AI calls.
`rfi_scan.plan_wording` decides it in one pure function. It re-words every finding the drawings
still produce, REOPENS a dismissed one and an accepted one whose RFI was VOIDED (a withdrawn
question, not an answered one), and never touches a finding that is a live RFI in the log — that
RFI has a number someone may already have quoted, so proposing it again issues a duplicate. A
finding the drawings no longer produce is not reopened: there is nothing left to ask. The
upsert replaces wording only where THIS scan actually worded the finding, so a failed model call
on a full rescan keeps the previous AI question instead of downgrading it to the template.

## Targeted RFI review — one sheet, one element, or sheets that should agree

The RFIs tab's other mode (docs/rfi-targeted-review.md; README "RFI status" is the canonical
what-is-built table). The 16 original RFI questions live VERBATIM in ONE catalogue, plus O01 (floor and wall
openings) — added at the user's request, NOT one of the client's originals, and marked `added` in the
fixture, because the client's RFIs 005 and 006 ask about openings and none of the 16 does,
`RFI_REVIEW_CHECKS` in `@cdip/shared` (codegen'd to `generated.py`, golden-checked against
`packages/shared/fixtures/rfi-original-questions.json` by both suites; version stored per run).
Routing, prompts and UI all read it. Modes: `auto` (G01+G02 always, families from the target's
words as whole WORDS or an element mark's shape; a target naming no family runs all 17),
`all_original`, `custom`. Every run ends with an outcome for every question — `not_selected` is never a
pass, and a run that left evidence unread can never say `complete_no_issue`.

The API PLANS with no review-model call (`rfiReviewPlanner.ts` + the pure `rfiReviewRules.ts`):
resolves the target (sheet; element mark through `cdip_identifiers()` with level/area narrowing
and ambiguity; compare sides), FORCES in the sheets the target refers to and same-level plans of
another discipline, retrieves related pages with the chat's own `retrieveChunkIds` (its
embedding/rerank spend tagged to the run via `withUsageContext`, so planning cost is read from the
ledger), ranks and caps by depth, gives every page a reason and lists what the cap left out, and
prices a RANGE on the provider/model the person chose (`reviewThinkingCapability` — a numeric
thinking limit is refused on a model that takes only an effort, never silently re-mapped; unknown
prices stay `null`). `scopeHash` canonicalises settings because JSONB reorders keys. Start is
IDEMPOTENT (Idempotency-Key + conditional planned→queued claim; concurrent same-key requests get
200/202, one job) and refuses a stale plan (revision number, supersede, exclusion, re-ingest).

The worker (`workers/src/rfi_review.py`) reads that STORED scope and nothing else, re-checks
staleness and that the starter can still see the project (between stages too — a revoked run is
cancelled), renders pages with annotations stripped, stores every picture and an
`evidenceManifest`, adds measured AIDS (`review_aids.py`: C03 column-to-grid offsets at the
printed scale, G02 level index — never sole support, never grounding for a number), splits
discovery by `maxInputTokens` into at most `maxBatches` calls (the rest is written to
`coverage.omissions` and the run ends `partial`), then reasoning (text only, with a
`needs_evidence` disposition that triggers a bounded project search logged in
`coverage.searchLog`) and verification (only cited + searched evidence). The code's rules follow:
a problem filed under no question of the run goes to the question of the observation it rests on (`_question_of`: Sonnet 5.6 copied the prompt's example id and numbered its problems C01..C05, and all five were dropped; the example is now one of the run's own ids, and a dropped problem is named in the notes with why),
an evidence id the server did not issue is dropped, description-only or aid-only support is
rejected, an evidence id the model wrote into prose is shown as its SHEET (`readable`: subject, question,
why-flagged, set-asides, notes — lowercase `ev12` only, so a drawing's tag EV1 stays), a conflict needs two pages, and a question may not contain an identifier or ANY digit
run the cited evidence does not (`W14x90` slipped past the scan's free-standing-number pattern) — except the
sheet number of a page the run read (`_without_run_sheets`: Victaulic's kept "which bearing value governs the
footings on S1.1A?" was refused for naming the sheet under review).
`maxTotalTokens` is checked BEFORE each call and stops the run `partial` with what it found saved.
Usage rows carry `reviewRunId`/`stage`/`attempt` (`usage.tagged`, a ContextVar). G01 runs the
scan's exact `rfi_grid` comparison and keeps its fingerprint. A failed call fails the run at a
named stage — never "no RFIs found". A finding already on file (UNIQUE fingerprint) is reported
as "found again" with where it lives, never as "no problems". Reports: `report.pdf|json?kind=draft|accepted`
(`rfiReviewReport.ts`, pdf-lib), draft marks every candidate NOT issued.

**The output is a marked-up RFI, not a text report** (`workers/src/rfi_package.py`, the
`rfi-package` job, `rfi_packages` table, `POST /rfis/packages`): a cover form in the team's own
layout (project, `RFI: 002` or `DRAFT RFI`, date, author initials, discipline, description,
plan/sheet, the `Q.1)` question box, cropped pictures captioned by sheet) followed by the ORIGINAL
sheets copied as vector pages with a red cloud per piece of evidence, a yellow callout and a leader
— real Polygon/FreeText/Line annotations, editable in Bluebeam. PyMuPDF 1.25 draws a FreeText only
when its colours are passed AGAIN to `update()`, and `set_info()` blanks it. The cover's VALUES (date, author, discipline, description,
plan/sheet, issue, the Q.1 question) are PDF text FIELDS (`rfi_package._field`, named `rfi<page>_<field>` so two covers
in one package never share one), editable in any reader: the client could not change printed text (Nov 2026).

BOX SPACE is a rule now, and it was being broken: every stored box (chunk, evidence, pin) is in the
page's UNROTATED space — what `get_text` reports and PDF annotations take. The grid check stored
DISPLAY-space boxes (fixed: `GridSystem.to_unrotated`, `GRID_CACHE_VERSION` 3; gridmarks likewise),
and the viewer drew unrotated boxes as displayed ones on every /Rotate 90 sheet (fixed:
`displayBox` in `@cdip/shared` + `pages.rotation`, fixture regenerated from PyMuPDF). Test box
placement by clipping the page's words out of the stored box — comparing a box with the box it was
made from is the green test that hid this.

Historical RFIs are the answer key, never input: `documents.includeInRfiAnalysis=false` is set at
upload by filename (`rfiSources.ts`, same pattern as the migration's backfill, test-held) and at
ingest by form text (`rfi_sources.py`, which never overrules a person's Docs-tab choice), and every
review path filters on it. All review tests use STUB models: they prove what the code does with
any reply and nothing about accuracy — only `benchmarks/rfi_eval.py` on real RFIs measures that.
RFI-B (whole-project review) is not built until RFI-A meets its acceptance criteria on real evals.

C01's exact half is the COLUMN OVERLAY (`workers/src/plan_match.py` + `rfi_columns.py`, docs/rfi-
targeted-review.md), built from the client's RFI 015 (A3.27 vs A3.35), which the first slice found
nothing in: both sheets architectural, no grid on A3.35, 1/8" against 1/4". It lines two rendered
sheets up by the columns BOTH draw (scale ratio from the printed `1/4" = 1'-0"` lines, concrete
elements = column-sized filled boxes with stipple, one alignment per detail of the enlarged sheet,
3 votes and a margin of 2 like rfi_grid), then reports columns missing, moved or resized
(`column_mismatch`, review-only, so `rfi_checks.REVIEW_CHECK_TYPES`), and cuts the same area out of
both as labelled "Pair N" images for the model (`pairWindows`, priced in the estimate). Each filter
exists because the real sheets produced that false finding: a dimension's text mask, a wall corner's
two legs, a grey pad, a column cut off at a detail's edge, and a 1/8" column with only two stipple
dots. On RFI 015 itself the two sheets AGREE — the RFI's green boxes are the author's annotations of
the level below. Two DIFFERENT levels are never compared (`rfi_columns.comparable_alignments`, the
level read off each sheet's drawing titles by `sheet_level`; same-scale pairs need both titles to
name one level): the client rejected A3.03 Level 4 over A3.05 Level 6, whose setback columns were
reported "missing". `levelOf` (API) and `rfi_columns.level_of` share
`packages/shared/fixtures/sheet-level.json`. So RFI 015 stays a known gap on purpose.
Two same-scale sheets of ONE discipline are never overlaid either: on the full UT Law set, A3.04
(Level 5 floor plan) over A1.42 / A1.52 / A3.20 (that level's life-safety, exhibit and ceiling
plans) reported planters and light fixtures as 17 "missing" columns. Same scale needs two
disciplines; an enlarged plan over its overall plan is unaffected. Columns are compared only between
architectural, structural and interiors sheets (`geometry_checks._column_pair`), an enlarged pair
included: a consultant's columns are copied background — Victaulic M2-1 over M1-3 read a ceiling-fan
hub as a column moved 2'-0". A ceiling, life-safety, egress, finish, furniture or signage plan (its title or
title-block text) is never overlaid for columns: 9361's A1010-B slab edge plan over its A1100-1 ceiling plan.
`plan_match.differences` reports a difference only where it can be true, and each rule is a false
finding from the offline sweep of every library element (Leland S2.30-A/B and A2.30-A/B over
S2.20/A2.20): inside the area the matched columns span plus one typical spacing (`COVER_BAYS`; a
detail's ink took in another area whose columns the enlarged plan does not draw, 45-60 ft from any
match); never "does not show" where the other sheet draws a column-sized box in ANY style, filled or
only outlined (`_drawn_at`); boxes that overlap are one column, and a box inside the other is not a
resize when the rest is another piece of its fill (a line cutting a pier's fill in two) or the bigger
fill holds an outline of the other's size (a fill taking in a strip beside the column, `_outlined`).
A filled POLYGON is a drawn box (a building turned on the sheet), and "does not show" needs a box of a size some lined-up column has.
"Moved" keeps its own evidence and is not area-limited. Every disagreement is still returned
(`reported=False`) and counted for `MAX_DIFF_SHARE` — filtering them first let A3.01 over A1.01,
27 disagreements on 13 matches, through as a finding. Identical lines merge ("(at 2 places)").

Each question also says which sheet KINDS besides plans carry its answer (`views` in the catalogue:
F04 a schedule, FL04 a section, O01 an elevation). The planner forces in one the review would
otherwise lack (referred to by the target, else found by that question's search) or writes an
`evidenceGaps` entry naming it, which the worker turns into a gap: that question ends
`insufficient_evidence`, never `complete_no_issue`. Notes that defer to a drawing by TITLE
("REFER TO ARCHITECTURAL SLAB DIMENSIONAL CONTROL PLAN FOR ALL … OPENING DIMENSIONS" — the RFI 006
miss) are followed too (`titleReferences`): the page carrying that title, same level first, else the
sheet a sheet index lists for it, else a gap saying exactly why, which reasoning may raise as a
`missing` problem. A discipline's whole SET is not a title ("SEE ELECTRICAL PLANS", "SEE ENGINEERING PLANS" are
skipped like "SEE KEY PLAN"), and a titled drawing of a discipline with NO sheet in the project is a
note, never a gap (`disciplineNotUploaded`): gaps reach verification as `<not_in_project>`, which says
never to reject a problem deferred to one, so "not uploaded" was turning into RFIs. The full scan compares plans only and its plan says which chosen questions need
other kinds (`scan_scope.views_note`).
A sheet NUMBER a reviewed page points to for what the element is about is followed too (`pointedSheets`, By element
only): a line "SEE <sheet>" sharing two of the element's own words (name, variants, attributes, triggers) forces that
sheet in as a reference with pictures, and its text pieces carrying those words are cropped first. Victaulic S1.1D's
"COLUMN BASE PLATE, SEE S3.2" — `referencedSheets` follows only the TARGET's words, so the piers review read S3.2 as
text only, none of its BASE PLATE pieces, and RFI 005 (base plate sizes) was raised in 3 of 10 runs. Re-planned, it
changes two of eight Victaulic elements (piers → S3.2, footing steps → S3.1) and none on Leland or UT Law.
`unclaimed_absences` now drops an observed absence only when a proposal shares two words with THAT gap, not when its
question has any proposal (the base plate gap sat under a question that raised only the piers' HOLD status); "not
legible" is never an absence. A detail nothing points to (`_NO_CALLOUT`: "No callout on A-424 to the A-541 pan stair details", navy-tower
bidder Q25, had ended "no issue") goes too, in one extra slot after the absences, unless a proposal asks about THAT detail's callout
(three quarters of its words and sheets: 9502's box curb was dropped because another proposal said the standard curb had no detail reference). A mark with no row in a
schedule is never rebar because the schedule is titled "… REINFORCING SCHEDULE" (`_NO_ROW`), and a W mark on a MASONRY schedule is also the block wall
elements' (`mark_is_element`). `_ask` checks for a cancel before EVERY call: a cancelled review paid for discovery's follow-up.
A review also reads the sheet that ANSWERS it (Dec 2026: four of nine false Navy tower findings came from sheets never opened). The planner
adds, By element, up to 2 sheets that call out a picked sheet's details about the element when no picked sheet does (`detailCallers`: A-403 for
A-541's stair landing detail; 1 of 17 stored element reviews changes, +3% price). And a "needs evidence" search (`resolving_search`) reads pieces
ON a sheet the search names first (it used to return the notes saying "SEE A-603", or the garage's sheet index), then ranks by how many DIFFERENT,
rarer words a piece holds, two printed near each other counting again (`search_score`), never by how often one repeats: "fire-rated hatch size on
architectural drawings" now finds A-123. A dimension is not in the text beside what it measures, so the best 2 sheets a search finds are looked at
close up round the found words (`searched_closeups`, ≤ 6 a review, never a sheet already shown close up); on A-123 that picture holds the hatch's
5'-1" x 3'-9". The first paid run (25 Dec) still missed four answers: the sheets a search NAMES are guesses (A-111, A-622 for A-123's hatch) and filled every place. Now they get two and other sheets the rest (four in all), words in brackets and the numbers of the project's sheets are never matched ("SEE A-105" is not A-105), the best spot is looked at first, a piece only discovery read is shown again (S-512's lintel schedule), and a re-check searches its `lookFor` even when the rejection names a sheet, often the problem's own. Replayed on that run's replies, all four reached verification. Re-run (one run, $0.31): 3 false findings instead of 5. The fire-rated hatch and lintel went; the N6 hatch stayed because its own note tag (an identifier match) took the free places before A-102, the roof hatch because A-102 draws its place and prints no length, and R10 because it points to mechanical drawings nobody uploaded. Both fixed since (re-run, $0.24: 1 false finding instead of 3; R10 went to "Drawings to add", the roof hatch was set aside, the N6 hatch stayed: a new wording of the search ranked the finish plans' "HATCH PATTERN" sheets A-801 / A-802 before A-102): a mark counts as one more rare word in the search, never as a pass to the front, and `left_to_missing_discipline` sets aside, before any search or verification, a missing value the cited notes leave to a discipline with no processed sheet in the project ("COORDINATE SIZE … WITH MECHANICAL"), as "Drawings to add" (Keep still files it). Over 108 stored problems it changes R10's three only. Then, for the N6 hatch: "key", "mark" and "tag" are not matched, "A4/A-546" is no mark A4, and a search looks first on the discipline the PROBLEM says its answer is left to (`left_to_disciplines`), since the AI words each search differently: 14 of 15 wordings of three such searches find the answering sheet (11 before the last two rules). Test a search change on several wordings, never the one that failed. Not re-run on a model.
Whether that callout is noticed no longer depends on the AI: `rfi_review.detail_use_aids` (By element) lists a reviewed sheet's details about the
element with the sheets that call each out, read from every page's STORED text (`detail_map.called_from`), and names the picked sheets of the same
discipline that call out none (`use_hint`). Details numbered by sheet zone ("A4", Navy sets) are read by `zone_titles`, for this hint only. A hint, never a
finding; quiet unless some sheet does call one out. Over 14 stored element reviews it speaks on 2 (navy-tower Q25 and one harmless).
The verifier then set it aside as "called out on A-403, so not orphaned": a callout on ANOTHER sheet does not say which detail applies on this one, so
`called_elsewhere` keeps such a rejection LOW, asking which details apply (`kept_for_callout`), unless the reason says where the sheet itself points.
The next paid run set it aside in other words ("A-424 calls out details on A-543 and A-544", which are wall and slab edges), so where the app MEASURED
the gap (`detail_use_aids`' silent sheets, `uncalled`) the wording no longer decides: only a callout to that detail sheet, a sheet that does not draw
the element, a duplicate, the specs or the field settles it. A picked sheet calling out the element's details on another reviewed sheet is not silent.
The fifth paid run dropped it earlier: discovery's wording ("called out on A-403 and not on A-424 or A-543") matched no pattern, so nothing was
proposed. `measured_gap`: an observation naming a measured detail sheet and a silent sheet, about callouts and with a negation, is the gap
whatever its words, stated in the app's own sentence. The measurement ALONE never raises (it also speaks of 9502's mezzanine plan S201, which
draws no frost wall). And a detail nothing points to, on sheets read from pictures, is asked WHERE IT APPLIES (`applies_where`, LOW), never for
grid dimensions (`placement_only` had rewritten 9502's box curb question).
`review_aids._display_lines` reads text only: "dict" also decoded every picture (same lines on 54 pages, 2.7x faster).

The planner reads a page's level with `pageLevel` (`rfiReviewRules.ts`): the title-block box first,
then the scan's own `pages.level`. A box drawn tight round the sheet number (UT Law's structural box
reads "Checked By S2.105 Checker") names no level, so a structural plan was never given the same
level's architectural plan — RFI 009 (C-30 and the grid naming on S2.105) went unanswered. The
same-level sheets are then ranked by `rankCorrespondence` (draws a grid, then shares the target's
scale, then page order), because page order filled the cap with exhibit plans and dropped A3.04.
With both, the S2.105 review hits RFI 009 twice (grid naming vs A3.04, "Locate column C-30").
Still missed on that set: RFI 001 (slope low points — FL04 read the S4.136 sections instead), RFI
008 (untagged pile caps — reported only as a gap), and RFI 006 (floor openings on S0.302 — O01
answered "insufficient evidence": the forming notes defer opening sizes to an architectural slab plan
it was not shown). O01's first real run hit RFI 005 on S5.210 ("LB-B1/B2/B3 on SW-1.1: width, height
and sill height?"); RFI 005's form names S5.200, but the marked sheet is S5.210.

**What a review costs, measured** (74 real runs + their diagnostic exports, Nov 2026). The reading call
is ~75% of a review, and inside it the TEXT pieces are ~60% of the tokens (82k of 138k on a real Columns
review), whole-sheet pictures ~18% (≈2,500 tokens each, not the estimate's 1,600), close-ups ~14%. A
smaller sheet or chunk limit is NOT the lever: the evidence behind saved findings is spread evenly through
the ranking (top 12 of 48 chunks hold 42% of it, ranks 36–47 still 15%), and whole-sheet pictures are cited
as often as close-ups (30%). What is: drawing text is ALL CAPS and capitals tokenize at 1.42 characters a
token. `rfi_review.plain_case` shows `text` evidence with its free-standing words of 3+ letters in lower
case (`RFI_REVIEW_LOWERCASE_WORDS`, default on; marks, sheet numbers, grid names, sizes and anything
touching a digit, dot, slash or quote stay as printed; `Evidence.text`, quotes and the wording guard keep the
drawing's own letters). Counted with the free count_tokens endpoint on recorded requests: reading text −25%,
verification −20%. Three paid Leland reviews with it used 18–25% fewer reading tokens than the same elements'
earlier runs, found RFI 007 (earlier runs 1 of 3) and had no wording refused — n=1 an element, so "no worse",
not "better". Batch mode (`limits.useBatch`, from `rfiSettings.review.useBatch`, Settings → "How to send", the default since Nov 2026) sends
each call of a review as a ONE-entry batch (`rfi_review._send` → `llm.complete_batch(replies=…)`) at half
price; spend is recorded as "<model>-batch", which `usage.rateFor` prices at half its model. One batch per
call, so a review waits for each (a tiny batch took 89 s) and a cancel is noticed when its batch lands.

A review's first run on a project spent 22 SILENT minutes in preparation (one PC, UT Law): `missing_detail` read the project map of all 351 sheets (`every=`, ~1-3 s a sheet) to look up symbols on the ~40 reviewed. `detail_map.findings` now reads the reviewed sheets first and then only the sheets their symbols name (39 stored reviews: identical findings, 351 → 95 sheets read on average, and only on the first run — the map is saved). `_prepare` logs every step as it ends (`_Steps`: "prepared the code checks in 12.8s (13s so far)") and `library_code_findings` each check's time. A review's PREPARATION, not the model, was most of its time: a Columns review spent ~100 s of CPU
before its first call, reading the grid of its 9 sheets 23 times. `page_memo` keeps per-sheet
results keyed by (documentId, page) — a document's bytes never change — once `_documents` tags the
page: grid bubbles, `styled_systems` (also in Redis, versioned by `grid.STYLED_VERSION`, which a test
holds equal to `rfi_scan.GRID_CACHE_VERSION`), column elements, `column_locate.locate` and unmarked
elements; every hit is a deep copy because callers fill fields in. Aids that look for particular words open only the pages whose STORED text has them
(`_pages_whose_text`: "Column Locations" for the column-schedule rule, SEE PLAN/CIVIL/ARCH for the
deferred dimensions) — opening every reviewed page for them was two thirds of preparation; checked on
all 648 Leland + UT Law pages to drop no aid. `cached_pdf` keeps the original
PDFs on the worker's disk (`RFI_PDF_CACHE_MB`). Measured: 70 s cold, 11 s on the next review of the
same sheets, identical results. By element planning also searches in the library's OWN words
(`libraryQueries`, one search per question category): 28 of 62 elements link to none of the 17
original questions and searched nothing, reading only the picked sheets (Elevator pits: 7 pages →
32, now including S4.00, the sheet of RFI 007). The element's ATTRIBUTES stay out of those searches: added, they
moved Retaining walls and Levels off S2.31-A, the sheet of Leland RFI 009 (measured offline, plan only). The AI is told which code checks ran and what they
found (`checked_by_code_block`) — never that their silence settles a question. A rejection saying
the specifications or a standard govern stands (`_SPEC_GOVERNED`), and an overruled rejection is
saved Low. `rfi_eval.py --project-reviews <project>` scores every element's latest run against the
cases' `elements`, links "found again" findings by the fingerprint each run now records
(`checkResults[q].foundAgain`), and says where an element answered "no issue" and missed.
What verification or a rule SET ASIDE is no longer only a note: `set_aside_entry` stores each in
`checkResults[q].setAside` (≤ 5 per question: issue, reason, rule, fingerprint, non-weak evidence,
the verifier's wording only if it is `grounded` and no guard refused it, else the template), shown
under the question as "Considered, not raised", and `POST /reviews/:runId/set-aside/keep` files one
as a LOW pending candidate (409 if its fingerprint is on file). On Leland the AI proposed RFIs 008
and 009 when asked directly and verification rejected both — this is where a person overrules it.
A PLAN OF ANOTHER FLOOR IS NOT EVIDENCE ABOUT THIS ONE (`off_floor`, run in `accept` before `guard`): the related-pages search ignores floors, so a UT Law review of S2.105 (Level 5) read A3.01-A3.08 and raised "S2.105's overall 190'-0\" differs from A3.05's 165'-11\"" — A3.05 is Level 6. When a named sheet is a plan with a floor read (`target_floors`), a cited plan whose `pages.levels` share none of those floors is dropped from an AI finding; the finding is rejected when nothing else supports it, when its subject/question names that sheet, or when a conflict is left one source. Sections, details and multi-floor plans that include this floor never count; code findings (grid naming, missing detail) are saved by their own path and untouched. On the 73 stored local review findings it changes one AI finding (trimmed, kept). A kept CONFLICT must quote lengths its sheets print (`unprinted_lengths`, after `off_floor`): a Denver PD review read A-101's whole-sheet picture as 26'-0" for the 5-4 bay against S-101A's 26'-6", and A-101's own text (text layer + OCR chunks, `page_words`) prints 26'-6" and never 26'-0". A length printed without its inch mark, or an inch value printed as a bare number, counts as printed; a sheet drawn as lines or with no words read is never checked. Over every stored review finding quoting a length it drops that one only. A FOUNDATION plan with no floor read (title FOUNDATION/PIER/PILE/FOOTING/GRADE BEAM) counts as the lowest floor any plan in its documents names (`floors_of_rows`): UT Law's S1.102 "Foundation Pier Layout Plan" has no level, and a Level 5 review raised two "column sizes differ between S2.105 and S1.102" drafts from it. On all 351 UT Law sheets only S1.102, S1.110 and S1.111 gain a floor (Level 1). The search stays on the floor too (`rankScope` + `offFloorPage`/`targetFloors` in `rfiReviewRules.ts`, `floorsOf` from `pages.levels`): a plan the related-pages search found that draws none of the named plans' floors is left out and listed in `omitted` ("a plan of LEVEL 6, not LEVEL 5"); named and forced sheets (references) are kept whatever their floor. The floor comes from the SHEETS picked, not the Level picker. Re-planned, the S2.105 + S4.135 RFI drops 22 other-floor plans and keeps A3.04 (Level 5); a project-wide code finding on a left-out sheet (2A/S0.132 on S1.101, Level 1) no longer reaches that review. A REFERENCE IS NOT A VALUE. Leland 002, 008 and 009 were each judged answered because the drawing
points elsewhere ("T.O.C. SEE PLAN", "SEE 24/S4.02", "SEE CIVIL") — never checking the place it points
to. Discovery records such a field `unknown` with the reference quoted; reasoning proposes the problem
`needs_evidence` with the referenced sheet in `searchFor`; and `contested` now also catches a rejection
resting on a callout (`_DEFERS`: "references plan sheets", "refers T.O.C. to plan", "directs … to Civil",
any basis but not_visible) with no evidence cited that PRINTS the value — it goes to the existing
search + re-check and, unshown, is kept Low. Neither 009 rejection reached `_ELSEWHERE` before.
A dimension can defer too: 6/S4.01 prints the wall-face-to-grid dimension as "SEE PLAN" (once filed here as Leland
RFI 002; the form says 002 is the SW3 core piers on S2.30-B, below), and one Argon run read it while the next did not. `review_aids.deferred_dimensions` lists every bare "SEE PLAN" on a
dimension line of every reviewed page (an elevation's, under T.O.C., and a note's "-SEE PLAN" are not), grouped by the
detail title UNDER it, as an aid — so whether the plan gives that length no longer depends on the model noticing.
BY OTHERS settles who designs an element, not its size or place: `delegated` turns a verifier rejection resting on
"by others" / "by … subcontractor" / delegated design, of a problem about thickness, size, location or elevation, into a
LOW finding asking for the geometry to coordinate with or the other party's submittal (`kept_for_coordination`).
Leland RFI 008 was set aside twice on that reason and the client issued it. A field-verification reason still stands. The KEEP side gets the same rule (`by_others_kept`): a kept problem about the size or place of an element its own wording assigns to another party is saved LOW with the coordination question and its sheets — kept by verification, Leland's "~20\" THICK … (BY OTHERS)" cistern wall came out MEDIUM asking "who provides it", which S4.10 answers. A DETAIL or a SIZE does not say where an element is: `place_unanswered` keeps LOW a rejection of a location problem (`_LOCATES`) resting on a detail reference ("note 13 sends the step itself to detail 8/S3.1", unless it quotes a length) or quoting a size with no word of place ("wall footing width is given on S3.1: 2'-6\" wide" against "no dimensions to grids" — Victaulic RFI 001), unless it calls it a duplicate or names the specs or the field — Victaulic RFI 003 (footing steps on S1.1A, no dimension to the grids) was set aside twice that way on Claude while Argon raised it; replayed from the run's four recorded replies, it is now kept. A place said in WORDS is no distance either (`_PLACE_IN_WORDS`: "locate on each side of the overhead door … a locating rule is given", Victaulic RFI 013, set aside 3 of 3), and where a run starts and ends (`extents`) is a place (RFI 001). A rejection resting on what it was not shown ("cannot be settled from the evidence shown", "on S3.2, which is not among the evidence shown" — RFI 005 after its re-check) is `contested` like an unproven absence, as is a guess that the answer sits "on sheets not shown" (9502 C600 box curb, bidder Q13), and "covered by" a drawing is answered-elsewhere ("covered by problem 1" is a duplicate and stands). Replayed on all 1,264 stored set-asides: 8 change, all Victaulic. "Located by the grid" / "sits at grid intersections" (`_BY_GRID`) does not answer a problem saying the element sits at a wall, a wall corner or an offset (`_OFF_GRID`) when no distance is quoted — Leland RFI 002 (piers under the SW3 core walls) was set aside twice on exactly that; replayed on 1,319 set-asides it changes those 3 only. `_ABSENT` allows one -ly word ("is not separately dimensioned"), which had kept RFI 002's own observation out of `unclaimed_absences` (4 more candidates over 129 real runs). A gap is covered only by a proposal sharing two word STEMS with it, generic verbs (show, drawn) not counted: "pier" + "piers" made "top of pier" cover "the pier centre under the wall is not dimensioned" in a third run (5 more candidates over 132 real runs).
Verification is shown the aids of the pages it reads (`with_page_aids`; never as answering evidence), and a rejection of a
problem ABOUT a deferred value is `contested` unless it cites evidence — `contested(decision, shown, candidate)`. A verdict
with no `decision` field is read from its shape (`_implied_decision`: a written question and no basis is a keep): Sonnet 5.5
omitted the field for a whole batch, and the parser's default had turned RFI 008 — question written — into a rejection.
A pointer is settled when the code has READ its target: "details say SEE PLAN, plan says SEE COL SCHEDULE, so no source gives the column size" was kept on a Leland review that had S8.02 among its sheets — discovery could not read the schedule's boxes at the rendered resolution, and the deferral rule above reopened the rejection. `answered_by_column_schedule` rejects such a `missing` claim before verification when a reviewed sheet carries a column schedule `column_schedule.sizes_columns` reads as sizing columns; a column it leaves unsized is `unsized_column`'s finding, by location (on S8.02: B6/B7-BA/BB, Leland RFI 005, and B3(2'-4 3/4")-BB). The same holds for wall thickness (`wall_thickness.py`, `wall_thickness_on_plan`): a paid 9502 review kept "1/S800 says SEE PLAN and S200 prints no wall thickness" while S200 dimensions it across the walls (1'-4" at W28, 1'-8" at W90). A sheet-wide missing-thickness claim (naming no grid or line) is set aside before verification when a cited plan dimensions its walls as a habit: a short length within 2" of the wall's drawn width, beside it (3 ft, at most 40pt on paper), on ≥3 walls and ≥ a third of those measured. Over the 101 A/S plans of five bid sets only S200 qualifies (10 of 23); the next highest is 9358 S1.1A at 9 of 47. Still open: the 002 re-check cited S2.31-A for showing the piers, and a citation makes a rejection stand even when the
cited text prints no offset; the code cannot yet tell a citation of the value from a citation of the element.

Values are compared by CODE, not the model (`value_conflicts`). On Leland RFI 007 two models read
detail 4's 1'-4" pit slab correctly and then compared detail 4 with detail 5 (which agree) instead
of detail 3 (8") — and the inventory could not have shown it, because it held one MERGED row per
element. Discovery now writes one inventory row per element PER SOURCE (`source`: "detail 3/S4.00"),
and the code proposes a conflict where two sources print different LENGTHS for one element and field
(`parse_length` takes exactly one length — never a bar spacing or a note; rows at different locations
are two elements — but a location that only names the detail or sheet it was read from ("S4.00 detail 3")
is no place (`_place`): a real Sonnet 5.5 run filed 8" under detail 3 and 1'-4" under details 4 and 5, each
"located" at its own detail, and the code read three pits; rows citing the same evidence are one source). The
same run's AI saw 8" against 1'-4" itself and verification set it aside as "different conditions" — shown only
S4.00, it could not know both sections are cut through one pit. `one_place` answers that from the plans: a
`fromValues` conflict rejected as a different condition is kept MEDIUM when a plan draws both details' section
symbols (`section_callouts`: the number directly above its sheet, in display space) within `SAME_PLACE_PT` of each
other, citing that plan — Leland's S8.13 cuts 3/S4.00 and 4/S4.00 81pt apart at BH/B7. `values` on the candidate
keeps every source, because the pair the plan cuts together (3 and 4) need not be the pair compared first (3 and 5).
A symbol not found, or any read failure, leaves the rejection as it was.
Section symbols are read by `workers/src/callouts.py` (stacked "3" over "S4.00", and inline "10/ S4.10"), and a detail
titled only by its own reference ("10/S4.10") is a title (`review_aids.detail_titles`).

Three more Leland misses (002, 004, 009), each a different failure, none fixed by asking the model harder:
  * RFI 009 (10/S4.10's wall T.O.C. "SEE PLAN", nothing on S2.31-A where it is cut) was proposed and set aside twice,
    the second time CITING pier tops while conceding "the evidence does not show that the plans lack these values, so
    no gap is demonstrated". That asks a problem to prove an absence: `contested` now treats a reason of that shape
    (`_UNPROVEN_ABSENCE`) as no answer, citation or not. Either order counts: "rests on the plan not dimensioning the extents, which the evidence does not establish" (UT Law RFI 001, set aside by a guide-on run) names the absence first. And a reason that DOUBTS a missing value ("the claim that no run is given is not clearly supported") while bringing nothing new — no shown evidence beyond the problem's own, no number the problem did not already quote — is contested too (`brings_nothing_new`): RFI 001 came back in that second wording. The doubt alone or "nothing new" alone is not enough; "nothing new" alone reopened 23 of 59 stored rejections, most of them right, and both together reopen 2. A kept deferral finding also gets, as `kind="callout"`
    CONTEXT evidence, where the plans call out the details whose "SEE PLAN" lies in its cited boxes
    (`with_callout_context`, reviewed plans first, ≤3) — where the value belongs and a person looks. A callout is in
    WEAK_KINDS: never a finding's only support. A plain "T.O.C. SEE PLAN, nothing printed near the callout" CHECK was
    measured and rejected: on Leland nearly every detail defers T.O.C. and the plans answer most with area slab
    notes hundreds of points away — dozens of false RFIs.
    The next paid run was rejected a third way: re-checked, the verifier cited S2.31-A's T/CONC and T/STRUC SLAB
    elevations (`answered_elsewhere`) and ended "The wall top elevations are not stated for any specific wall".
    `concedes_the_value` makes such a rejection contested: it claims the value is elsewhere while a sentence of
    absence in its own reason shares two words with the problem's element. Kept on overrule, a question naming no
    sheet gets the problem's location appended (`overruled`).
    The 2 Nov paid run (S4.10 + S4.02 + S2.31-A) lost it a fourth way: reasoning BUNDLED three claims (heel/toe
    not printed; "T.O.C. is 'SEE PLAN' but the plan gives only slab elevations"; detail 13 has no thickness) and
    the re-check rejected the bundle citing ev50/ev51 — the very details that print "SEE PLAN" — for their
    thickness. For a deferral problem `contested` no longer counts a citation of the problem's OWN evidence
    (pointing back at the pointer shows no value), and `overruled` words the kept finding from the deferral
    sentence alone (`deferral_claim`, abbreviation-safe), never the verifier's question about another claim.
    Replayed offline from the run's export with the four recorded replies: the old code reproduces the miss
    exactly, the new keeps it LOW with S2.31-A/S2.32-A callouts of 8 and 13/S4.10 as context, and
    `rfi_eval.py --run` scores 008 and 009 as hits (it now credits the case's `elements`, as
    `--project-reviews` already did).
    Detail 10 itself was never IN VIEW: close-up slots went to details whose title names the element, top
    to bottom (13 and 8), and 10 is titled only "10/S4.10". `detail_regions(…, cut)` now puts first the
    details the review's own sheets call out (`details_cut`, read from the project map), and a bare-reference
    title counts when one is cut — same number of images. The next paid run showed detail 10 (its text:
    "T.O.C. SEE 24/S4.02", "T.O.C. SEE PLAN", "T.O. WEIR SEE CIVIL" — the `missing_detail` finding is the
    same callout) and still raised nothing on it: the discovery reply that described it ("T.O.C. as 'SEE
    PLAN' … pointers to plan, not values") broke on `-4'-0", 8" CMU` — an inch mark before a comma reads as
    a string's end to any pattern — and the retry that replaced it (a second 160k-token call) dropped it.
    `_escape_inches_where_it_breaks` escapes the last quote before each parse error when a digit precedes it.
    A reply the local repairs still cannot read is now sent ALONE to a small repair call (`_fix_json`: no
    pictures, thinking off, "change nothing but the punctuation") before the stage is asked again: a UT Law grid
    review's broken discovery reply re-sent ~68k tokens of drawings (~$0.08 batch) to fix a ~4k-token answer. The
    repaired object must carry the reply's own words and length (`_same_content`) and pass the stage's parser;
    otherwise the old whole-stage retry runs.
  * RFI 002 (piers under the SW3 core walls, centre not dimensioned) was SEEN: discovery wrote "the crops show no
    dimension for the pier centre" four times, reasoning proposed testing, sockets and casing, and the location
    questions ended "no issue". `unclaimed_absences` now turns discovery's own observation that a value needed to
    place or size an element is not given into a LOW candidate for verification when reasoning proposed nothing for
    that question (placement first, ≤3). Measuring piers against the grid was not an option there: the A-series
    grid is slanted, and `grid.page_grid` reads only axis-aligned lines. The next paid run proposed it directly and
    verification called it "speculative": the candidate cited four 108pt close-ups elsewhere, and the run's close-up
    of the clouded core (S2.30-B, 1152x864pt) was cited by nothing. `with_sheet_closeups` now adds the run's two
    largest uncited close-ups of every sheet a missing/ambiguity PLACEMENT claim cites, before verification — so an
    absence is judged on what the run saw of that sheet, and a kept finding carries the core as evidence.
  * RFI 004 (cap sizes where the single-column typical cap on S0.03 does not apply) is the code check
    `twin_column_cap` (`workers/src/pier_caps.py`): two grey column fills touching, of a column's size at the printed
    scale, on a FOUNDATION plan (title block or the sheet's big titles), with no detail symbol within 8 ft. Run over
    every page of Leland and UT Law it fires on exactly the two sheets the RFI clouds (5 pairs each along the
    expansion joint, whose cap detail 9/S4.00 the plans never reference) and nowhere else. Linked to F04 and
    CE-03-05-Q02. The eval case for 002 now accepts either sheet its form names (`sheets: ["S2.30-B|S2.31-A"]`). It goes through verification like
any candidate, and is the only conflict allowed on ONE sheet (`fromValues`: two details of S4.00 are
two sources); its `printed` text grounds the wording, as discovery's observations do.
The UT Law paid round (30 Oct: RFI 001 found, 006 near, 008 missed, one false conflict) added three things.
`value_conflicts` never treats two field names ONE source records side by side as one field (`alike`): S4.135's
sections print "Level 5 Plaza Deck" 48'-4" AND "Level 5" 48'-0", the forgiving `same_field` (names differing by the
element's own words, "Plaza deck slab") merged them, and section 3 — "Level 5" only — became a medium "48'-4" vs
48'-0"" RFI the one-place rule then kept. `untagged_pile_cap` (`workers/src/cap_tags.py`, linked to F04 and
CE-03-05-Q02) is UT Law RFI 008: on a foundation plan that tags its caps (PC-A…), a section symbol whose target
detail is TITLED as a pile or pier cap ("3/S3.100 Section at Pile Cap") with no cap tag within 15 ft is a cap drawn
with no tag or size, named by the pier label beside it and the column next to that label. The caps there are RASTER
tiles, so geometry could not see them; over all 648 Leland + UT Law pages it fires once, on S1.101, naming exactly
the three caps the client clouded (P-30/C-27, P-36/C-10, P-36/C-13). A review passes it every project page
(`every=`) because the detail sheet need not be reviewed. For that `review_aids.detail_titles` reads Revit titles —
title case, over a bare `3/4" = 1'-0"` with no word SCALE — but a bare ratio marks a title only beside its detail
number, since one also sits under notes inside a detail. RFI 006's answer key accepts S2.102: S0.302 is the Level 2
LOADING plan and prints nothing about openings, while S2.102 (Level 2 forming) defers every opening dimension to an
"architectural slab dimensional control plan" that is not in the set — the finding the run made.
The model merges details anyway, or skips their lengths: two real Sonnet 5.5 runs of the same review
missed RFI 007 two ways — once "details 3 and 4/S4.00" as ONE entry with detail 3's 8", once details 4 and
5 with only depth and waterproofing and detail 3 not at all. Discovery is now told to record EVERY length a
source prints for the element's parts, plus the library element's own attributes, and the code enforces it:
`complete_inventory` makes ONE follow-up discovery call for every entry it cannot compare — a source naming
several details (`merged_details`) or a detail recording no length (`lengthless`) — showing only the
evidence they cited and the pictures of those pages, asking one entry per detail, their printed lengths,
and any detail of the element on those sheets left out. Split rows replace the merged one, a re-read
replaces a lengthless row with its source, a new source is added; an entry with lengths is never replaced,
and anything not improved stays and is named in the notes. A failed or budget-stopped call never fails
the run. The text layer cannot do this instead: S4.00 prints those thicknesses as bare dimension strings.
Matching was too literal and is now forgiving only where a mismatch cannot hide a difference (an outside
patch proposed the loosening; three of its rules produced false conflicts and were rebuilt): a field name
matches another that is it plus words of the element's own name ("pit slab thickness" = "thickness" on
"Elevator pit slab", `same_field`) but never on an entity naming two things ("wall and slab"), a grid pair
is one place either way round (`_location_key`: BH/B7 = B7-BH), and `parse_length` reads datums, ′/″ and
1'-4-1/2" while `length_qualifier` keeps what a value is OF — a MIN never meets a MAX, a T.O.F. never a B.O.F.
`grounded` accepts a length written in the other unit (18" for a printed 1'-6") only as a whole printed
LENGTH (`_dimensions`), never digit by digit: "16"" on a sheet must not ground "#4 bars at level 1".
Those values must be IN VIEW to be compared, and the planned close-ups were not: they are aimed at
text pieces, and on a detail sheet one piece spans several details (Leland S4.00: 2,400pt wide), so
S4.00's three close-ups showed a shear wall, waterproofing and dowels while the AI never read detail
3's 8" slab. In a By element review the worker now aims the page's close-up SLOTS first at the
details whose TITLE names the element (`detail_regions`: a title line with its SCALE line right below —
a "SEE ELEVATOR PIT" note is not one — cut as the cell above it, in display space and mapped back) and
fills the rest from the plan. Same number of images, so the plan's price stands.
That aiming only works on a page the PLAN renders, and the plan's picture budget went to the named and
referenced sheets first: S4.00, whose three details are titled ELEVATOR PIT DETAIL, reached both paid
Elevator pits runs as text only, so 8" against 1'-4" — bare dimension strings — could never be attributed
to a detail. `rankScope` (By element, `elementName`) now keeps the text pieces carrying a short DETAIL or
SECTION title naming the element (`titlesElement`, never a "SEE …" pointer) and renders up to
`TITLED_EXTRA_PAGES` (2) such pages even past the budget, their titles first among the crops. The title
words are `elementTitleWords`, a mirror of the worker's `element_title_words` + `TITLE_SYNONYMS`; both read
`packages/shared/fixtures/element-title-words.json`.
A title is matched by the element's words OR a drafter's name for it (`TITLE_SYNONYMS`: Leland titles
pile caps PIER CAP, retaining walls BASEMENT WALL, drilled piers DRILLED FOOTING — the library's words
found none of them), and its SCALE line may overlap it by 15pt (S0.03's "COLUMN PIER CAP PLANS").
A PLAN gets the same treatment by its tags (`plan_regions`, By element only): its close-up slots go to a
window (a third of the sheet a side, ~190 DPI on 36x48) over the tags whose tag+value combination the sheet
prints RARELY — "P42-10 (-29'-10\")" among 39 "P30-18 (-26'-2\")" — since RFIs sit where a plan departs
from its own pattern. Leland RFIs 002 and 004 are both in S2.30-B's shear-wall core and neither review
ever saw it legibly: its one close-up was a 2983x2214pt text piece, the whole sheet again at ~64 DPI. The
value is matched UNDER its tag in display space (a rotated sheet's stored frame turns "under" sideways);
under `PLAN_MIN_TAGS` tagged values, or none rare, the planned text pieces are used as before.
A sheet whose words are DRAWN AS LINES has neither text tags nor text pieces to aim at: Victaulic S1.1A got
one close-up, of a notes chunk 80% of the sheet wide (~47 DPI), and verification called the client's RFI 003
footing step "speculative" because it never saw the step. The planner now marks such a page `drawnText` (its OCR
reading says no text layer / text drawn as shapes, or it holds no text) and fills its free close-up slots with
`drawing` slots, priced like any other (`withDrawingSlots`); the worker turns each into a window a third of the
sheet a side over the most drawn linework (`drawing_regions`: line PIECES ≥ 20pt, so stroke lettering and one
path holding a whole layer both count right), overlapping what is shown by at most a quarter — and a planned box
over twice a window's area is no close-up, so it blocks nothing. On S1.1A the two windows cover the clouded dock
corner and top band at ~117 DPI. Not yet re-run on a model.
A grid question (G01) is answered by the dimension strings beside the grid bubbles, which a whole sheet shows at
~45 DPI: Victaulic RFI 007 (A1.3's 13'-11 1/4" and 11'-0 3/4" against S1.1D's 14'-0" and 11'-0") was missed because
A1.3's one close-up went to its bottom string and the strings that disagree run down its right edge. When a review
asks G01, the planner gives the NAMED sheets' free slots to `grid` slots (`withGridSlots`, priced), and the worker
aims them at the band inside each row of bubbles (`grid_strip_regions`: `grid.styled_systems` bubbles split by side,
6 bubble diameters inward, cut AT bubbles with neighbouring pieces sharing one so every string between two lines lies
whole in a piece, most bubbles per length first; ~220 DPI on A1.3). The disagreeing strings were in fact on S1.1G
(13'-11 1/4", 11'-0 3/4"), whose labels are drawn as lines, so no grid can be read there: its strips come from ROWS of
equal circles (`drawn_circles` samples each bezier's midpoint, since S1.1G draws a bubble as two half-curves whose
control points overshoot; `bubble_rows`: 3+ sharing an x or a y). With neither, drawing windows. Grid slots are never
re-aimed at titled details or rare tags.
The paid run with those strips READ both values (S1.1G 13'-11 1/4", S1.1D and A1.3 14'-0") and compared neither: they
sat in separate observations as runs of numbers, and the inventory held three lumped rows. So a grid review's
discovery is told (`GRID_SPANS_RULE`, only when G01 is asked) to record every span between NEIGHBOURING lines on every
sheet as its own inventory entry — "grid 15 to 15.6", lower label first, one `spacing` value, the sheet as source —
and `value_conflicts` compares them like any other field. The next paid run recorded twelve such spans, all from A1.3 and S1.1D (which
agree) and none from S1.1G, while noting S1.1G's bubbles in the same reply: one call reading 26 pages leaves gaps. So
when G01 is asked, `complete_grid_spans` makes ONE follow-up shown only the strip close-ups (captioned
`GRID_STRIP_CAPTION`), asking for every span on every sheet; its reading replaces the first pass's for that sheet.

C03 is judged per column OCCURRENCE, not per mark (`workers/src/column_locate.py`,
`rfi_review.occurrence_check`; docs/rfi-targeted-review.md "C03: one column occurrence at a
time"). The first real forming-plan review grouped five marks into one "missing offsets" RFI, two
of them centred on their crossings, and clouded the whole plan: the old aid looked for VECTOR
stippled columns and the client's structural column fills are RASTER tiles, so nothing was
measured. Now each label's BODY is found in a ~200 DPI render beside it (size checked against the
"(14 x 48)" under the mark), its centre is measured against the grid in BOTH directions, minor
lines included, with tolerances in drawn inches (3 in / 6 in, floors 2 / 4 pt); centred one way
settles only that way, and the band between, a face on a line, a dimension within 3 ft, no body
or no scale are all `unknown`, never forced. A C03 missing/ambiguity claim whose occurrences are
all centred is rejected before verification is paid for; otherwise it is narrowed to the off-grid
occurrences, reworded by template from grid names and marks (never a measured distance), and
evidenced by one tight `kind: occurrence` box each; unsettled ones are context marked
`not_verified` and C03 gaps, so C03 is never `complete_no_issue` over them. The package clouds
FINDING boxes only when they are under `PRECISE_SHARE` of the sheet (larger: dashed "not
pinpointed" outline, flagged on the cover), outlines context in blue, never merges clouds past
that size, prints Revision "Unknown" and never truncates the "Why flagged" audit. Stub-model tests
only — no real replay has measured it.

How a valid RFI looks (industry practice — AIA G716-style forms, contractor guides) is now the
standard the checks are held to: raised only when the documents cannot answer it (so "not
uploaded", "verify in field" and "by contractor" are not RFIs), one issue per RFI, citing sheet,
detail and grid, stating what the drawings show and what is missing or in conflict, then one
direct question. The wording prompt (`rfi_scan._SYSTEM`) asks for exactly that order. A full scan
of the eleven client sheets in this workspace went from 8 findings (1 real) to 2 (the merged RFI
002 grid finding, and an open-item note that exists only because those sheets were cut from a
marked-up RFI).

The client's first test rejected all four drafts it was shown; each is now a `rejected` entry in
`benchmarks/rfi_eval_cases.json` (a run that raises one again fails, `--scan` scores the project
checks) and a regression test.

Every rate-limit tier has its OWN Redis prefix (`rl:<tier>:`). They shared `rl:` and every tier
keys on the user id, so they were one counter: loading a project spent the 30-an-hour summary
tier, and a user who had never pressed a button got "too many summary runs" from the first
summary, scan or review.

**The question library** (docs/rfi-structured-review-requirements.md, Phase 2). The client's
"Concrete Scope Element Library" workbook is imported ONCE by a developer —
`npx tsx apps/api/src/rfiLibraryImport.ts <file.xlsx>` writes `packages/shared/data/rfi-library.json`,
which ships with the app; users never upload it. Package → element → question, the client's ids
kept (`CE-04-01-Q03`), every row imported ON — red-filled rows (the client's "not for now") included, at the
user's request (21 Oct: 120 elements, 572 questions); `active` stays in the format for an element switched off,
universal questions (U-01..) expanded per element as `<element>-U-01`. `LINKS` in the importer (ours,
not the client's) ties items to the original 17 questions and to code checks, and an import that
drops a linked id fails. `ADDED` in the importer holds questions of OURS the workbook does not ask,
appended to an element with ids `-X01..` and `added: true` (a re-import keeps them): CE-01-02-X01 and
CE-08-01-X01 ask whether every level has its plan and run `missing_plan_level`, whose finding is about
the SET and is kept whatever sheets the review read (`rfi_review.SET_CODE_CHECKS`) — no element review
could find UT Law RFI 007 before. A project's own questions are rows in `rfi_custom_questions`, under an
element or as follow-ups under any question of it, to any depth (`GET/POST/PATCH/DELETE
/projects/:id/rfis/library`, `apps/api/src/rfiLibrary.ts` builds the tree). Nothing runs these
questions yet — that is Phase 4. Phase 3 is the picker (`components/LibraryPicker.tsx`, the
targeted review's first mode "By element"): element → questions (+ the project's own, follow-ups) →
1–4 sheets, suggested by `suggestSheets` in `@cdip/shared` from the element's Compare Across words
(`compareAcrossNeeds`; a kind alone like "pile cap schedule" belongs to the discipline before it,
anything naming no discipline — Geotech, Specs, vendors — is reported as not a drawing), preferring
a plan that names a level and keeping one level; the manifest now carries `sheetKind`/`level` for it. Within a kind, a sheet whose TITLE (the title-block reading, `titleScore`) shares words with the
Compare Across entry, the element or its stage ("Deep Foundations" → FOUNDATION PLAN) comes first,
and a code or finishes plan (life safety, egress, RCP, finishes, furniture, signage) last: page order
alone handed every Leland foundation element the composite floor plan and the life safety plan.
Create RFI suggests a SET per element and floor (`suggestForElement`, `@cdip/shared`): the plan of each Compare Across
discipline on the floor, that plan's enlarged plans (≤2), and the details/sections/schedules it points to (`sheetRefs`)
whose title names the element (≤3), each with a reason ("Structural plan · Level 5", "S1.101 points to it") in a tickable
list. The floor is each one ticked in the dialog (suggested once per ticked floor, merged), else the element's own (`elementLevel`: foundations, piles, pits → the
lowest planned level; roof items → ROOF), else the first plan's; a chosen floor outranks a title match, and exhibit,
loading and ceiling plans rank with the code plans (UT Law: Level 5 gave the loading plan and the fire extinguisher exhibit).
That early floor slot splits only on-floor from the rest (another floor and no floor tie), or a notes sheet tagged ROOF
beat the pile cap schedule. An enlarged plan with no floor read is suggested only when its title names the work
(stage words count: "Enlarged Foundation Plans" for pile caps). Before pricing, the dialog warns about each schedule,
section or detail an element's Compare Across asks for that no sheet to read is (`missingSheetKinds`), with "Add <sheet>"
when the project has one. TYPICAL FLOORS (`typicalFloors`): the levels one coordination plan is drawn for ("Forming Plan -
Level 7-13"; never an exhibit, loading, ceiling or enlarged plan) are one choice in the level picker, reading the sheets
drawn for every one of them plus the lowest level's own; the other levels' own sheets are named, not read (UT Law:
Levels 3–4 and 7–13, A3.07–A3.12 left out).
Until Phase 4 a choice is planned as an ordinary targeted review (one sheet, or the sheets compared)
asked through `libraryCatalogueIds` — the chosen questions' own links, plus the element's when a
chosen question has none. Phase 4 (`rfi_review.library_checks`): the plan request carries
`library: {elementId, questionIds}`, the planner resolves the words server-side
(`rfiLibrary.resolveLibraryChoice`, follow-ups with their parents' words) into `scope.library` (in
`scopeHash` only when present), and the worker asks each as a review question beside the linked
catalogue ones, then runs the code checks the asked questions link to on the reviewed sheets
(`library_code_findings`: text checks project-wide kept only on reviewed pages, `element_marks` /
`column_schedule` on the pages) and credits each finding to every question it answers
(`code_checks_for`). Catalogue questions get their `RFI_QUESTION_CODE_CHECKS` the same way, so a
targeted review of S2.30-B with F04 now runs the type-mark check. `dangling_reference` joined the SHEET_CODE_CHECKS (92 of 120 elements skipped it by default, it hangs on U-07): on structural sheets only, unless a ticked U-07 asks for every sheet's (`asked`); and `unmarked_element` hangs on CE-07-01-Q01, Columns' primary question. On the six bid sets' structural sheets they find S8.13, S400, S401, S410, S411 and the unmarked garage column, all real. MW (masonry wall) is a MARK_ELEMENTS family, answering block and bearing walls only, and those two elements (CE-07-06, CE-07-11) carry `unscheduled_mark`: the garage's MW-2 (bidder Q27) is the one finding over the six sets. Tilt-up panels (CE-07-07) run the same three wall checks, unproven: no set holds a tilt-up panel; a mark missing from a PANEL schedule is a panel's, never a pile's (both are marked P-1). An ELEMENT can carry code checks of its own (`codeChecks` in LINKS → `scope.library.element`, `rfi_review.linked_checks`): every review of it runs them whichever questions are ticked, and they answer no question's outcome. CE-04-08 (foundation / stem / frost walls) runs `wall_without_section`, `wall_material_conflict` and `footing_size_conflict`, since its default ticks are the universal questions, which link to none of them; over the six bid sets that is 6 findings, all on 9502 (Q26/Q27, Q35, Q36, Q38 among them). Three more
(`SHEET_CODE_CHECKS`: `open_item_note`, `deferral_loop`, `schedule_not_used`; since then also `missing_detail`) are about a SHEET, not a question, so every
By element review runs them (credited to `SHEET_CREDIT`, never to a question's outcome) and keeps a finding only when it
touches a structural sheet and is not about an out-of-scope topic (9361's `#5 DOWELS AT xx"` is rebar). Until Dec 2026 only
the hidden project scan ran them. `schedule_not_used` trusts the absence when any schedule of the same DISCIPLINE is called
out (9361's thickened slab schedule, TS20, stands alone on S3003-1 and no plan prints TS20). Over the six bid sets that is 9 findings, all judged real; `undefined_tag` and
`door_not_on_plan` (architectural), `tag_value_conflict` and `illegible_schedule` stay scan-only. AI-only library answers cap at
medium; a project's own question saves as checkType `custom`. Phase 5: chat → review. SHARED_RULES
asks for one final `RFI: …` line when the cited chunks show a problem; `takeRfiSuggestion` takes it
off the displayed answer into `messages.content.rfiSuggestion`, and `POST /rfis/generated/from-chat`
files a medium candidate (`origin = chat`, `chatMessageId`, fingerprint `chat:<message id>`) pinned
to the answer's own cited sources in documents still in RFI analysis.

**Named RFIs ("Create RFI", `components/RfiSets.tsx`, `rfi_sets`).** A project holds any number of
named RFIs, each = a name, the sheets to read, and `items: [{elementId, questionIds}]`. Create RFI is ONE PAGE per stage (client request, Dec 2026, replacing a 3-step stepper): the library's 12 stages as a grid of chips (two rows of six, no scrolling); picking one shows, together, the name (the stage's, `stageRfiName`), levels and sheets, and the elements with their questions, each element's PRIMARY questions ticked and nothing else (client, 18 Dec; `primaryPicks` in `RfiSets.tsx`; an element with no primary question starts unticked — before that request everything started unticked). Ticking an element ticks only its PRIMARY questions (client, 18 Dec: green rows of the workbook; red = tertiary, any other colour secondary — `tier` on each library question, read from the row fill by `rfiLibraryImport.tierOf`; universal questions are secondary, a project's own primary; an element with no primary starts with its secondary ones, else all — `defaultQuestionIds` in `@cdip/shared`, also used by the By element picker); a second click clears it, and the rest are ticked by opening the element. Each element row shows a rough price (`POST /rfis/sets/estimate`: no plan, no search, no AI call; the review priced at the depth's caps, `rfiSets.typicalScope`, at the project's average chunk size) as what including it costs plus what each question adds — ~$0.21 against ~$0.0004 on the default settings, so the price is per ELEMENT; the exact price is the plan's, made on Create. Create makes the stage's RFI and moves to the next undecided stage; Skip stage skips it; a single RFI made opens its price-and-Start window. The same page EDITS a saved RFI (`edit` prop, "Edit" on its page, `PATCH /rfis/sets/:id`: refused 409 while a review of it is queued or running, cancels its unstarted plans, then plans again; only the elements whose questions changed are planned again, `changedElements` + `POST …/plan {onlyMissing}`). The price window (`RfiSetDialog`) has the same look (numbered `Step` cards: sheets, questions, findings; Start, Price again and Delete in the footer) and opens each element to tick or untick its questions: ~0.8 s after the last click it saves and re-prices for real, and refuses to leave the RFI with no question. Every sheet thumbnail in the sheet picker opens the sheet large (`SheetThumb`), the viewer's thumbnails carry the sheet number (the page number only when none was read), the page's sections are numbered cards (`Step`) under stage chips with an icon each, and every element row (here and in the price window) has one picked from its name (`components/elementIcons.ts`: keyword rules, first match wins; no match, a project's own element included, takes its stage's), and the RFIs tab is locked like the chat (`useChatReady`) until the first processing run finishes. An RFI's page has a "Back to RFIs" button (the breadcrumb was missed), the sheets it reads as `SheetLink` chips that jump the viewer, and "See the price and start". The dialog
shows the library's 12 packages as cards; choosing one selects every element and question under
it and opens a second dialog to untick, add questions/follow-ups (the existing `QuestionTree`) or
add an element of the project's own (`rfi_custom_elements`, `POST /rfis/library/elements`; it gets
the universal questions and nothing else). `POST /rfis/sets/:id/plan` plans ONE ordinary By element
review per element (`rfiSets.setPlanRequest` from the project's review settings,
`rfi_review_runs.setId`) — no model call — and `/start` starts every planned one through the same
`startReview` the single route uses. A set's findings are its runs' candidates. `planReview` only
cancels a user's earlier unstarted plans when it is NOT planning for a set, or pricing a 12-element
RFI would cancel 11 of its own plans. A named RFI's elements can READ TOGETHER (`RFI_SHARED_SET_READING`, default OFF since the paid test below, worker + API): the
reading was ~75% of a review and every element read the same sheets again. The first of a set's reviews to start claims
every waiting review of the set with the same person, model and settings, itself included, in ONE statement
(`rfi_review._claim_set`; a sibling's own job finds its row running with a live heartbeat and steps aside). `_run` is split
into `_prepare` (geometry, code checks, evidence) → reading → `_finish` (reasoning, verification, saving, unchanged); a group
prepares each review, `_discover_together` reads the union ONCE (`shared_pool`: a chunk once, a picture once by its bytes,
each distinct close-up once; `elements_block` says which question belongs to which element; output room and caps scale
with the element count), and `split_reading` gives each review the observations, inventory, gaps and not-applicable
claims of ITS questions with its own evidence ids (evidence another element held and this one's observation cites is
copied in). The reading is billed on the lead review (each other's notes say so); a failed reading fails every review it
served, the lead's cancel ends only the lead. The set's price is `estimateSharedReading` (each element's own estimate, less
its own reading, plus one reading of the union), shown with the read-alone price; verification still re-reads per element,
so the estimate is ~40-60% of reading alone, not 1/N. `npx tsx apps/api/src/rfiSetCompare.ts <setId> <setId>` prints two
sets' real calls, tokens, cost (usage_events) and findings side by side. The paid comparison (UT Law, Grid lines + Pile caps +
Elevator pits over S1.101/S1.111/S0.121, Sonnet 5.5 batch, one run each): alone $0.445 / 12 calls / 9 findings, together $0.324 / 9
calls / 7 findings, both hitting RFI 008 and 002 — but Elevator pits got a third of its usual notes and two findings went with them.
So `elements_block` now asks for every element's questions to be covered as fully as the first's, and `thin_shares` re-reads ON ITS
OWN any element answered on under `RFI_SHARED_THIN_SHARE` (0.6) of the share its best-served sibling got (`answered_share`: a
question counts once any observation, inventory entry, gap or not-applicable names it). Relative, since some elements honestly have
little to answer; on the stored runs it flags exactly that Elevator pits and nothing in the read-alone set. A failed re-read keeps the
thin share. Two jobs of one RFI starting at the same instant could each claim part of it; the one whose OWN review the other
took used to step aside, leaving the siblings IT had claimed "running" with no reader (the re-test lost Elevator pits so). It now
reviews what it claimed. And the claim is serialised per RFI (`pg_advisory_xact_lock` on `rfi-set:<id>` inside `_claim_set`), so the first job takes
every waiting review and the second none — unserialised, the re-test after that fix still read two elements together and one alone.
**Measured, it did not pay: `RFI_SET_PICTURE_CACHE` is now default OFF** (Dec 2026, 19-element batch run: 0 of 19 x 103k written tokens read back, $4.00 of $7.81). `discovery_batches` packs each element's pages into its own 2-3 calls, so after `share_whole_sheets` every element held the same 41 sheets SPLIT DIFFERENTLY — no two calls opened alike, and the shared sheets were extra pictures stored at 2x. Off, a set's reviews are still claimed together and read side by side (`_discover_in_turn(cache=False)`), each sending only its own sheets. Cache reads are priced per model (`usage.cacheReadShare`: 0.05x Sonnet/Opus 5.5, 0.025x Fable 5.1/5.2). What follows describes the switch when set to true. Read alone (the default), the elements still send the SAME whole-sheet pictures, so `RFI_SET_PICTURE_CACHE` (default on) keeps
the group claim and `_discover_in_turn` reads them IN TURN: the review with the most whole sheets first, then the rest together
(`RFI_SET_READ_PARALLEL`), each its own reading, and every set reading marks its whole sheets for the prompt cache
(`llm.complete(cache_images=n, cache_ttl=…)`: 1h in batch mode, since a batch can wait minutes). A cache is a PREFIX match, so the
discovery opening had to stop varying: `discovery_system()` takes no questions (they travel at the END of the message,
`discovery_questions`), and `sheets_first` puts whole sheets first in (document, page) order, labelled with no evidence id
("Whole sheet 1 of 3: S1.101"), with a preface mapping each to its id. A single review sends no cache mark (a write costs 1.25x,
2x for an hour). 1-hour writes are recorded as 1.6 write tokens (`usage.cache_write_tokens`) so every 1.25x price stays right.
Every element of the RFI gets the SAME whole sheets (`share_whole_sheets`: any sheet a sibling holds is added to its first call
under its own id), and each picture is rendered ONCE for the RFI (`set_picture`, a store that lives for `_run_group` and is
cleared when its last review ends, finished or failed). On the UT Law test RFI the three elements held 8, 8 and 9 sheets, and the
9th (S0.101) sorted first, so that review shared no cached opening at all; after, all three open with the same 9 and the RFI's 24
distinct pictures are rendered once (checked offline, no model call). After the reading, a set's elements FINISH SIDE BY SIDE (`_run_group_with_pictures`, `RFI_SET_READ_PARALLEL` threads, each in a copy of the job's context): reasoning, verification and the re-check need nothing from a sibling, and one after another three elements waited ~22 minutes of batch queues; a failure ends only its own review. The "SEE PLAN" dimension aid is memoised per sheet (`page_memo`, `deferred_dimensions@1:<sheet>`, memory only), since every element read it again (~30 s each on one PC); 13 of 13 lists matched a fresh reading. The provider's cache cannot be deleted: it expires by itself
(5 min after last use, 1 h in batch mode) and storing it costs nothing. Not yet measured on a model; the estimate still prices
reading alone. The dialog, each stage's window and the sheet picker all SEARCH: elements and questions by their
words, sheets by number, discipline, kind, level and the title-block reading (`GET /rfis/library/titles`,
`sheetTitleFrom` in `@cdip/shared`), every hit tickable in place.
**Project scope** (Settings, `rfiSettings.scope.outOfScope`, client request Nov 2026: "rebar detailing is not in our scope"): work the
contractor does not build is never offered, asked or raised. `RFI_SCOPE_TOPICS` (`@cdip/shared`, codegen'd to the worker) has one
topic, `rebar` — out by DEFAULT — matching library questions by the client's own CATEGORY ("Reinforcement": 66 questions, and U-05
expanded over all 120 elements) and its rebar ELEMENTS (CE-01-05, CE-12-03), and a project's own question or a finding by `pattern`
("reinforcing"/"reinforcement", never "reinforced"). `withinScope` removes them from Create RFI's library (207 questions, said in a
line); the planner drops them from a saved set's questions too and stores `scope.outOfScope` (in `scopeHash` only when present); the
worker's reasoning and verification prompts carry an `<out_of_scope>` block, and a candidate whose element or FIRST issue sentence is
about the topic is set aside before verification ("out of scope", under Considered, not raised, where a person can still keep it).
The code-check scan applies the sheet half too (`rfi_review.project_out_of_scope`: `projects.rfiSettings` over `RFI_DEFAULT_OUT_OF_SCOPE`, codegen'd from `RFI_SETTINGS_DEFAULTS`): a finding touching an out-of-scope sheet is left out and its pending row goes. The full AI scan leaves those sheets out before pairing (`fullscan_plan.in_project_scope`, counted as `excludedBy.outOfScope`), so no AI call compares them. A second topic, `interiors` (out by default too), is matched by SHEET TITLE (`sheets`: interior elevations, casework, millwork,
finish/furniture plans, signage — narrow on purpose: a finish schedule shares A1.05 with the rated assembly matrix, interior details can
hold a shower's slab recess; on UT Law's 351 sheets it matches A7.80 only): a code finding with any evidence on such a sheet is left out
of the review (`without_out_of_scope_sheets`, counted in the notes) and an AI problem citing only such sheets is set aside — the
Victaulic test raised 1A/1B/A5.1 (A1.5's elevation tags into A5.1's interior casework elevations). Sheets the plan marks `drawnText`
reach reasoning and verification as `<drawn_text_sheets>` (never claim a symbol is absent there), and `kept_for_placement` never
repeats an absence-of-symbol claim (`_ABSENT_MARK`): it said "No step symbol … could be found" over S1.1A, whose note 13 draws it. A sentence saying what a symbol MEANS whose pointer is to its detail ("note 13: the step symbol indicates a footing step, SEE 8/S3.1") is not a deferral (`_defers`): read as one, the verifier's correct "the plans show the step symbols and elevation tags" was overruled and the kept question asked to "provide" the note. On Victaulic S1.1A every step has its top-of-footing elevation in a boxed tag either side (note 5), so `drawn_text_block` also says a value a legend gives by a tag is given wherever the tag is drawn. A run that leaves a code finding out of scope also DELETES that fingerprint's PENDING row (one row per fingerprint per project, so the 1A/1B findings an earlier run saved kept showing and being packaged). A KEPT problem claiming a symbol/tag is not shown, citing only `drawnText` sheets (`absent_on_picture_sheets`), becomes the grid-dimension question LOW when it is about place (`placement_only`, which also drops a bundled ask for values the tags give) and is set aside otherwise: verification kept "Footing step locations not shown … no step symbol visible" over S1.1A-C, which draw one at every step. The 26 Nov paid re-test (row 003) then showed three more gaps, each fixed: A5.1's stored title was one of its drawings ("ELEV @ LOBBY 101"), so a topic's `sheets` pattern now also reads the title the page PRINTS (`title_runs`: 1-3 consecutive whole lines ≤ 40 chars, none with a pointer word or a sheet number, never on a sheet-index page) — on Victaulic it matches A5.1 only, on UT Law A7.80 only, on Leland nothing. That claim had stopped being true (Dec 2026): any printed run CONTAINING the words counted, so UT Law left out 24 sheets (its unit plans, for a line "INTERIOR ELEVATIONS"; the site plan for "SIGNAGE."), Denver 36, 8027 20 (floor plans A101 for "35 BUILDING SIGNAGE"), and Warner Park A400 — the EXTERIOR elevations, for a view label "INTERIOR ELEVATION FOR GLAZING TYPES" — which hid its `deferral_loop` and its toilet-accessory `undefined_tag`. Now a stored title naming the sheet's kind (PLAN, SCHEDULE, SYMBOLS, INDEX…) is trusted alone, a printed run must END with the topic words and not follow a pointer or name another plan, the line before included (`_printed_title`: "RE:" / "ENLARGED PLANS &" over "INTERIOR ELEVATIONS"), and CASEWORK/MILLWORK/SIGNAGE count only beside a sheet noun ("SIGNAGE SCHEDULE", "DETAILS - MILLWORK"). UT Law: A7.80 only again; what is left elsewhere is interior elevation, finish, furniture and casework sheets, plus a few cover and symbol sheets (G0.1, A001) that print "INTERIOR ELEVATIONS" as a legend item; once OCR'd notes are chunks, a `drawnText` page's close-ups went to notes strips 2,000pt+ wide, so `withDrawingSlots` drops any piece over half the sheet's long side and gives the slot to the drawing; and "a missing step dimension cannot be seen" is an unproven absence (`_UNPROVEN_ABSENCE`), whose overruled question asks where ("Please locate each one from the grids") rather than to "provide it". Deleting a set (trash on its card, Delete on its page, confirmed) cancels its planned/queued/running reviews and deletes its PENDING findings in one transaction (they would be visible nowhere); accepted and dismissed ones stay. A set's findings are listed ONLY under that set: a card opens the set as its own page, breadcrumb "RFIs / <name>"
(`store.openRfiSetId`, a browser history entry so Back closes it; the log and the chat list hide until "RFIs" is clicked; an open id the project has no set for — deleted, or another project's set brought back by Back — is cleared by `RfiSetsSection`, or the log stayed hidden behind the list) showing `SetFindings`, the same
cached `rfi-set` query the full-view popup reads. A finding card shows its subject; the question, reasons and
sources sit under "Show details". The work column's section header is sticky and the RFIs tab's "Needs your review" lists only
findings sent from the chat (`origin = chat`). Its "Accept all high" therefore accepts the visible ones
one by one, never the server's project-wide accept-all, which would take every set's hidden findings.
An RFI accepted by mistake goes back with "Back to review" (`POST /rfis/generated/from-rfi/:rfiId/return`):
only an RFI made from a finding, draft or open, unanswered; the RFI is VOIDED (its number is never
freed, it may already be quoted) and the finding is pending again, in one transaction.
The work column opens on RFIs (`store.workTab`). The RFI log's default filter is "All but voided": an RFI sent "Back to review" is VOIDED by design (its number may be quoted) and its finding is pending again under its Create RFI card or the chat list, so voided rows sit behind a "N voided hidden. Show" link instead of cluttering the log. "Add manually" pins as many sheets as wanted through the same `SheetPicker` (search + checkboxes) the Create RFI dialog uses; only pages with a read sheet number can be picked there.
The marked-up PDF preview is a Radix Dialog: it opens from inside other dialogs, and the old overlay,
portalled outside them, made a click or scroll in the PDF close the parent dialog and itself with it.

## Full AI scan — code pairs and lines up, the model only compares

Step 2 of "Find RFIs in drawings" (docs/rfi-full-scan.md; `rfi-full-scan` queue, job `{scanId, mode:
plan|run}`, tables `rfi_full_scans` + `rfi_full_scan_tiles`, candidates `origin = full_scan`).
PLAN spends no model call: `sheet_facts.catalogue` reads every live page once (kind, level,
printed scales, grid; cached on `pages` by `factsVersion`), `fullscan_plan.candidate_pairs` pairs
same-level plans of two disciplines at a common scale and enlarged plans with their overall plan,
lines them up by grid line POSITIONS or shared columns (never grid NAMES — RFI 002 is two
disciplines naming one line differently), and cuts matching windows. Every left-out page is listed
with its reason. RUN (`fullscan_run.py`): a first look per tile pair (two images + the PDF words
inside each; direct pool or batch waves) and a close look per possible problem; a kept finding is
still rejected unless both sheets are one level and its wording is `rfi_review.grounded` in the
close-ups' words (never in the model's own first-look description). Tiles and verdicts are saved
as they land, so a stopped scan resumes without asking twice. The token ceiling comes from a
dollar budget at the FULL rate, is read from `usage_events."reviewRunId"` (= scan id) and counts
calls in flight; batch rows carry stage `discovery_batch` and the API halves their price
(`rfiFullScanRules.spentOf`). `llm.complete_batch` takes per-entry `images`/`image_labels`.
`rfi_eval.py --fullscan <id> --case a,b` scores it; the `rfi-015` case is loose (any C01 on
A3.27+A3.35 hits — a stub did), so read a hit there.

The first real run (423 client pages) returned eight AI findings and about ONE held up
(docs/rfi-full-scan.md has the table). Two of the wrong ones were numbers, so a rule now measures
them: `grid_spacing_agrees` rejects "the dimension between grid X and Y differs" when both sheets
DRAW X and Y the same distance apart at their printed scales — A3.34's 6'-1" ended 2 1/2" past
grid 3.5, a dimension to something else. The same run exposed two grid-READING bugs that also
fed Project checks: a bubble pushed sideways on a kinked LEADER was placed where it is printed
(S2.106's G.9/H 18pt off → "G.9 = H"); `grid.leader_target` now follows the drafter's leader
shape (stub, one diagonal, parallel piece; across the stub only, ≤ 2 bubble widths). Only when no
diagonal fits may the middle piece be a square JOG, across a stub shorter than the bubble and never
where the bubble's own line carries on past the bend (`carries_on`: a dimension line meeting a grid
line 5pt below Ops S2's "BL" bubble is not a jog). 8027 S102's A, 8.1 and 13 sat 2-4 ft off their
lines and A-B read 4'-11" against the 2'-11 1/2" both sheets print — a false `grid_spacing` finding.
Over 1,287 local pages it moves lines on 7 sheets (8027 S101-S104, Ops S2 x2, Victaulic A-series
14.6/14.7), each checked on the picture to be a bubble jogged onto its own line (`GRID_CACHE_VERSION` 9,
`STYLED_VERSION` 9, `FACTS_VERSION` 8, so stored grids are read again). A leader also points at its bubble's CENTRE (`LEADER_OFF_CENTRE`: a wall's edge under Cooper ISD A200.1's D9 moved that line 3'-9"; `STYLED_VERSION` 13, `GRID_CACHE_VERSION` 13, `FACTS_VERSION` 12). A leader leads AWAY from its bubble: the white mask behind a label (its box and one diagonal) moved line 10 of 7952 by 1'-9" (`STYLED_VERSION` 12, `FACTS_VERSION` 11). Whole numbers on BOTH axes are detail numbers, no grid (`GridSystem.usable_axes`). Bubbles are
still GROUPED by printed position — grouping by the moved one chained A3.01's dense secondaries
into false axes and hid RFI 002. And a line with two names (S2.105/S2.106 bubble one line 2.3 at
one end and 2.4 at the other) matched the architectural 2.3 to "2.4"; `rfi_grid._match` now lets
the same name win inside tolerance. The schedule check read grid line F.7 as mark "F7" (the
identifier index strips the dot): a dotted label is never a mark, and a schedule title never runs
across a line break. All are `rejected` benchmark entries.

The second real run (5 Oct) returned three findings that a second AI's review called mostly right;
measured, none held. Two were the model boxing DIFFERENT things on images A and B (B/1.4 against
C/2.3; C-13 against an empty patch 10 ft away) and the close look then rendering a close-up round
each box, i.e. two places shown as one. Now `boxes_apart` rejects boxes more than 3 ft apart on the
drawing before any call (the windows are one area, so one element is at one FRACTION of both), the
close-ups use the UNION of the two boxes (`shared_box`), and `column_position_agrees` measures a
"column moved" claim on both sheets (`column_locate.body_at`: vector fill, then raster; offsets
against each sheet's grid, lines matched by position) and rejects it when both are within 3". The
third compared a 4'-0" pier with a 24 x 24 column; only the prompt guards that (`fp-full-scan-ai-2`).

The third run was read from its diagnostic export, and "0 findings" was the application's doing.
A box in MIXED units (`[0.785, 575, 0.835, 606]`) was divided by 1000 whole and the close look
checked the wrong place — `read_box` refuses mixed units and the first look is asked once to restate
(`repair_boxes`); an unplaceable problem lands in the tile's `dropped`, never lost. "0 findings" hid
a kept finding matching a dismissed one — `rfi_full_scans.summary` (`scan_summary`) counts new,
already on file, rejected, undecided, unplaceable, areas by verdict and pages compared, and the tab
shows it. "Not sure → no issue" and "never second-guess the alignment" made gaps read as agreement —
the first look now answers `agree|issues|unclear|misaligned` (tile `outcome`; none stated is
`unstated`, never agree) and the close look may say `unclear`. `boxes_apart` skips dimension claims
(their strings sit on offset dimension lines), and `grid_spacing_agrees` needs EVERY pair named
(`named_pairs`, dash segments too) measured and agreeing — an agreeing span settled its segments.
The run was `gemini-3.6-flash`, whose trained box order is `[ymin, xmin, ymax, xmax]`: two C-1
candidates had one box written x-first on image A and y-first on B and were rejected as "38/40 ft
apart". Boxes are now asked for as named edges `{left, top, right, bottom}`, and a pair that is its
own transpose (`transposed_pair`) is dropped and asked again. Replaying the export's 498 replies
catches exactly the three bad locations and reads the other 17 issues unchanged.
A drawing the worker could not DOWNLOAD or open is never reported as a disagreement: `_documents`
records the error (`open_page.errors`), the pair is skipped as "the drawing file could not be
downloaded or opened" and the plan's note names the file and the error (`fullscan.unopened_note`).
Before, every such pair read "the walls do not line up either" — a user's plan showed 0 pairs and 6
wall failures on a set whose walls line up 5 times out of 6 here. The OCR pass reports it the same way.
A 103-page client set then paired NOTHING (33 plans, 11 levels read): `sheet_facts.level_in` only knew
"LEVEL n". Numbered floors in words ("FIRST FLOOR", "2ND FLOOR", "FLOOR 2") now read as "LEVEL n";
named floors (ground, basement n, mezzanine, roof) read as their name and pair only with the same
name, since GROUND is level 1 in the US and 0 in the UK (`FACTS_VERSION` 3). A NUMBERED basement is one level however it is written — "BASEMENT 2", "BASEMENT LEVEL 2" and
"LEVEL B2" all read `LEVEL B2` in all three readers (`sheet_facts.level_in`, `rfi_columns.level_of`,
the API's `levelOf`; the last two share `fixtures/sheet-level.json`), and "LOWER LEVEL 1" is not
"LEVEL 1". The scan reads the TITLE BLOCK's level first (`title_block_level`, the words after "SHEET
TITLE"), as the planner's `pageLevel` already did: Leland's S2.30-B is "BASEMENT 2 - FOUNDATION PLAN"
in its title block over a drawing titled "LEVEL 2 - FOUNDATION PLAN" (`FACTS_VERSION` 6). The catalogue then
`settle`s each page from the title-block step's reading, in memory only: a sheet read "other" whose stored title
names a plan is that plan (Parks S100 "FOUNDATION PLAN" printed only in the title block), a plan with no single
level takes the ONE floor `pages.levels` names, and a FOUNDATION plan naming none is the lowest numbered floor
(`floor_rank`/`FOUNDATION_TITLE`, shared with `rfi_review.floors_of_rows`). Two floors on one sheet stay unknown.
Over 8 local sets: Parks 0 → 5 pairs, UT Law 75 → 84, the rest unchanged, no pair lost, code findings identical. The no-pairs note names
the top reasons with counts, and an unpaired plan says whether it lacked a discipline, a partner
discipline on its level, or a common scale.
The same set's first plan said "Read 0 pages … 103 kept out": `live_pages` drops old revisions,
documents switched off for RFI analysis AND documents still processing, and the note did not say
which. `summary().excludedBy` + `fullscan_plan.kept_out_note` now say which and what to do. Two
reading bugs hid the rest. `title_lines` took a big detail number or logo letter as the title
size, so no title counted; text under `REFERENCE_MIN_CHARS` no longer sets it. The bubbles were
rings of ~24 short straight segments, not curves; `grid.ring_around` reads them (equal pieces,
one radius, ≥10 of 12 sectors, empty inside; used only when a page has no curve bubbles)
(`FACTS_VERSION` 4, `GRID_CACHE_VERSION` 6). That gave 15 pairs, and none lined up: the E and G plans draw no grid (the frame's 1–12/A–K
are zone markers). `wall_match.py` now lines such a pair up by the walls both sheets draw — an
engineer's plan copies the architect's floor plan exactly, so equal-length horizontal/vertical
lines vote for one shift, accepted at ≥60 lines within 0.6pt, ≥15% of the smaller sheet, 4× the
best OTHER shift (the shared title block is 29 lines at zero shift). Measured: 12 of 13 real pairs
lined up (670–965 lines, next best 31–148), 7 of 7 wrong pairs refused; the plan went from 0 pairs
to 18. Ink matching and room-label anchors were tried first and gave WRONG shifts — room labels
move between disciplines, walls do not. The several-views rule now needs a real grid: stray
bubbles left E4.01 out.
A second reviewer (ChatGPT Astra) then compared a scan package with its own coordination review of
the same set and rejected the package's one RFI — "mezzanine floor edge uniform on E2.02, stepped
on P1.03" — as two consultants' pale background copies compared as design, an element nobody
labelled, and an "elevation" read off a plan. Astra's own RFIs were ENTITY matches (one tag, two
values; a tag with no schedule row; one grid, two names), which is code's work: three of its six
are now Project checks (above). On the scan side: a pair needs a GOVERNING sheet
(`fullscan_plan.governs` — architectural/structural/interiors, or one discipline's enlarged plan
with its own overall), so E vs P vs G are never compared with each other; both prompts say pale
background linework is not design and a plan shows no heights, and name an element only when a
label says what it is; `level_claim_unsupported` rejects a kept height/elevation claim unless a
close-up prints EL./T.O./SLOPE/STEP/SECTION. The package cover's "Issue:" field is now read off
each finding sheet's title block (`rfi_package.title_block_issue`: issue line + date in the right
or bottom quarter, the plot stamp ignored, NOT FOR CONSTRUCTION a status and never an issue,
each sheet listed when they differ) instead of "Revision: Unknown". A title block DRAWN AS SHAPES (Victaulic's structural
sheets) is read from its stored OCR lines (`db.page_ocr_lines`, passed into `render` by the job), and one with no
issue wording gives its labelled DATE and REV fields ("Rev 0, dated 03-03-26", `_labelled_fields`); a hyphenated
date counts only inside a DATE field, since "6-19-68" beside an issue line once picked the wrong issue. The real job on all 103
pages returned 10 findings (the three above, the numbered grid 8 = 7 between S2.01 and P1.03,
G1.22 referenced and absent from the index, five TBDs) — and found three bugs the per-check tests
had not: the grid merge raised KeyError: 'plumbing' (a consultant sheet drawn on the architect's
grid is evidence too; it is now listed under the naming it carries, `rfi_grid._naming_side`);
A1.01 bubbles one line E and F, and position-order matching said "E = F" (`_match` pairs same
names FIRST); and "MECHANICAL DRAWING E2" was a missing sheet because the cover is T1 (a
reference must be numbered like the set's sheets of its own prefix).
A sheet whose grid LABELS are drawn as lines (Victaulic's structural S1.0, S1.1A-G: no text layer) had no grid at
all for any check. `grid.styled_systems` now falls back, only on such a sheet (`drawn_text`: page_ocr's shape-text
thresholds) and only where OCR can run, to `ocr_systems`: bubble-sized closed circles (`drawn_circles`, each bezier
sampled at its midpoint) in rows of 3+ (`bubble_rows`) with a straight line leaving them ACROSS the row
(`_line_leaves` — S3.4's detail-title circles 4-7 carry only an underline along it), each label read by OCR with the
ring erased (it clipped "16.5" to "6.5") — once, then three copies side by side for a lone letter the detector skips
(`label_from_reading`: one copy must be one unbroken label, so "16 5" is never grid 165; copies must agree, so "BE"
is nothing) — and a row kept only when its labels run in order (`in_order`). An unread line is left out, never named
from its neighbours. Systems carry `ocr`, `GridSystem.ocr` puts `source: "ocr"` on the evidence, and `mark_ocr`
caps the finding at medium. Over Victaulic's 114 pages: 8 structural grids read (14, 14.6, 14.7 … 17; E, E.2, F.2 …),
~90 s of OCR, zero false findings (the disciplines name the grid alike); G and J and some single digits do not read.
A "no grid" result is no longer cached by the scan (it depends on this worker having OCR) (`GRID_CACHE_VERSION` 8,
`STYLED_VERSION` 8, `FACTS_VERSION` 7).

## Claude prompting pattern for grounded answers

- Send only relevant markdown chunks, never full PDFs.
- Include each chunk's metadata inline (document, page, chunk ID).
- Instruct Claude to cite chunk IDs for every claim (or use the API's native Citations feature
  with custom-content chunks).
- Map cited chunk IDs back to bounding boxes for the UI.

## PostgreSQL schema (Prisma)

```
projects(id, name, description, roles[], createdAt, rfiAutoScanUsd)
sheet_regions(id, projectId UNIQUE, relX/relY/relW/relH, version, scrapeStatus, counters)
documents(id, projectId, filename, spacesKey, pages, revision, status)
rfi_packages(id, projectId, createdById, items JSON, status, key, pages, notes, error)  // marked-up PDFs
rfi_full_scans(id, projectId, createdById, status, stage, provider, model, useBatch, catalogue, pairs,
     skipped, estimate (tokens), autoStart {limitUsd, decision}, limits {maxTotalTokens, budgetUsd}, sourceRevisions, notes, findings, summary,
     idempotencyKey, heartbeatAt, ...)   // + rfi_full_scan_tiles(scanId, pairIndex, tileIndex,
     windows, status, issues[+verdict], outcome, outcomeNote, dropped); pages.sheetKind/level/scales/gridSummary/factsVersion
pages(id, documentId, pageNumber, combinedPageNumber, imageUrl, text, pdfWidth, pdfHeight, rotation,
      discipline, sheetRegionText, sheetNumber, regionMethod, regionVersion, disciplineSource,
      detailMap, detailMapVersion)   // detailMap: the project map's entry (detail_map.py)
      // + titleLines, sheetRefs[], indexEntries, sheetTitle, levels[] (sheet_info.py)
portions(id, projectId, name, discipline, startPage, endPage, pageCount, summary,
         summaryStatus, summaryHeartbeatAt, summaryDetail, ...)
         // UNIQUE(projectId, discipline) — UPSERT, never delete+reinsert
chunks(id, pageId, portionId, text, bbox, tokenCount, embeddingId, kind,
       sourceModel, sourceSettings)  // embeddingId = Qdrant point ID; kind = text|description;
                                     // source* NULL on text chunks and on anything written
                                     // before the column existed
summaries(id, projectId, portionId, level[page|section|portion|project], summary JSON, sources)
chat_sessions(id, projectId, createdAt)
messages(id, sessionId, role, content JSON incl. citations, sources, createdAt)
rfis(id, projectId, number, subject, question, status, priority, discipline,
     dueAt, createdById, assignedToId, answer, answeredById, answeredAt, closedAt)
     // UNIQUE(projectId, number); numbers come from projects.rfiCounter,
     // incremented INSIDE the create transaction — count()+1 races, and a
     // duplicate RFI number is quoted in someone's email before anyone notices
rfi_locations(id, rfiId, documentId, pageNumber, combinedPageNumber, bbox,
     sheetNumber, drawingRevised, supersededById)
     // pinned to (documentId, pageNumber, bbox) and NEVER a chunkId:
     // replace_page_chunks re-mints chunk uuids on every ingest. sheetNumber
     // and combinedPageNumber are SNAPSHOTS; the document FK is SetNull so an
     // RFI outlives the drawing it was asked about
rfi_events(id, rfiId, actorId, kind, detail JSON, createdAt)  // kind is TEXT,
     // not an enum: the vocabulary grows per phase and nothing branches on it
rfis.source (manual|generated), rfis.checkType   // who proposed the QUESTION
rfi_scans(id, projectId, status, findings, modelWorded, byCheck, notes, usage, fresh, error, ...)
     // usage: JSON cost of THIS scan's wording (tokens, asked vs sent thinking)
rfi_candidates(id, projectId, scanId, fingerprint, checkType, confidence, subject,
     question, questionSource, evidence JSON, status, rfiId, corroboration JSON,
     origin (deterministic_scan|targeted_review), reviewRunId, reasoning, priority)
     // UNIQUE(projectId, fingerprint): a finding, NOT an RFI — no number until a
     // person accepts it, so a dismissed finding never burns one
rfi_review_runs(id, projectId, target, checkIds, depth, status (+partial), stage, scope JSON,
     scopeHash, estimate, observations, reasoningOutput, usage, heartbeatAt, catalogueVersion,
     checkPlan, checkResults, inventory, coverage, limits, planningUsage, sourceRevisions,
     evidenceManifest, idempotencyKey UNIQUE(projectId, idempotencyKey), ...)
     // scope is immutable once planned; start refuses a stale or altered one
usage_events.reviewRunId / stage / attempt   // no FK: spend outlives the run row
documents.includeInRfiAnalysis, rfiExclusionReason   // false keeps a document out of every review path
```

PostgreSQL is the single source of truth for references; Qdrant holds vectors only.

`pages.discipline ↔ portions.discipline` is a LOGICAL join, not an FK — a page's discipline comes
from its own sheet number, the portion is the derived grouping. `assign_chunk_portions`
materializes it onto `chunks.portionId` (FK, SetNull) for the chat portion filter, so re-run it —
and refresh the Qdrant payloads — after every regroup. Page-level summaries keep `portionId = NULL`
so they survive a page changing discipline; only section/portion rollups hang off `portionId`.

## UI layout

A new project opens in a three-step setup stepper (`components/ProjectSetup.tsx`): upload PDFs
→ mark the title-block region → check the disciplines, then "Open the workspace". Step 2 is done only
once the title-block read has SORTED every sheet (a spinner and "n of N sheets" until then; Next and the step-3
header stay locked): reached mid-sort, step 3 listed every sheet as "Unsorted", that was the only row to tick,
and starting it processed a discipline that emptied as sorting finished.

**Discipline-first processing** (client request, Nov 2026). An upload gets only the QUICK pass
(`processing._quick_page`: picture, thumbnail, text layer) so it can be viewed and its title block
read; the FULL pass (OCR, chunks, grid marks, vision, `pages.fullyProcessed`) runs only for the
disciplines in `projects.processDisciplines` ("unsorted" = pages with no discipline), or for every
page when `projects.processAll` — which the migration set for every project that existed before,
so they behave exactly as they did. The setup's step 3 ticks General, Architectural and Structural
(`DEFAULT_PROCESS_DISCIPLINES`) and "Start processing" adds them; skipping setup processes NOTHING.
Every other discipline gets "Process now" beside "Generate summary" (`components/Processing.tsx`),
plus "Process all remaining"; a summary is refused (409) until its discipline is processed, chat
names the unprocessed disciplines, and the RFI sheet picker badges their sheets. A choice is only
ever ADDED (`disciplineProcessingRules.chosenAfter`). The worker decides per page (`db.is_due`,
`processing._page_modes`) and re-checks before it finishes, so a discipline chosen mid-run is
picked up; the API queues documents with due pages (`disciplineProcessing.queueDueProcessing`,
BullMQ deduplication per document) on the button, on a hand move (`PATCH /pages/:n/discipline`,
disciplineSource "manual", which re-runs the title-block read to regroup), and when a title-block
read completes (`listenForSortedPages`) — so new uploads and moved pages of a chosen discipline
are processed with no click. The RFI scan's OCR skips unprocessed pages (`pages_needing_ocr`). An RFI review reads a page once ITS full pass is done (`pages.fullyProcessed`), never by the document's status: a PDF stays "processing" while its other disciplines are read, and a named RFI created mid-setup (client, Dec 2026) had every element refused "no processed drawings". A sheet not processed yet is named in the refusal, and Create RFI warns on step 2. A REVISION ("New revision", FR-4) keeps the set it replaces live until its own pages are sorted (`db.waiting_for_sort`, processing stage 3): its first run is only the quick pass, and retiring the old set then emptied chat and search for those sheets and deleted the vectors reuse copies from. `queueDueProcessing` queues a sorted revision whose old set is still live, even with no chosen page, and that run retires it. Until then the manifest leaves the waiting revision out (numbers still count it, so stored ones match) and Docs marks it "replacing the older version" and offers no second "New revision" on the set it replaces (the API answers 409). Chat source chips follow the live page with `livePin` too, badged revised. RFI pins and finding evidence open the page they are on NOW (`livePin`, `@cdip/shared`): their stored combined number is a snapshot that a replaced earlier set shifts, and a pin on a replaced set opens the same sheet number in the revision, badged revised. The worker does the full pass on one PDF at a time, so Docs and Categories both read `useProcessingQueue` (`Processing.tsx`). A discipline counts as "Processing" only while the worker is on ITS pages — the earliest page still waiting in a PDF being read, since pages go in order and two disciplines in one PDF are read one after the other; otherwise it shows "Waiting to process" (and says when its PDF is being read but its pages come later). A finished quick pass with full-pass pages still waiting shows the same badge on the document, never "Completed". When one PDF holds all of a discipline's waiting pages and nothing else is waiting in it, Categories shows that PDF's own Docs percent (`percentFor`), so the two bars agree; a PDF holding several disciplines is measured per discipline (Victaulic's one PDF showed 32% on Architectural and on an unstarted Structural). Progress
is read from server state (documents / region / scrapeStatus), so it resumes after a reload;
the decision to show it is LATCHED per mount so finishing step 3 does not yank the stepper
away mid-click. "Skip setup" (and the finished hand-off) writes `cdip-setup-skipped:{id}`; the
project header offers "Finish setup" while the project is still incomplete. First arrival in
the workspace runs a spotlight tour (`components/Tour.tsx`, targets marked with `data-tour`),
shown once per browser and replayable from the ? button in the project header.

Signed-in chrome is shadcn's inset sidebar shell (`apps/web/src/components/AppShell.tsx`):
collapsible sidebar (brand, grouped nav, user menu) + a sticky header carrying the sidebar
trigger, the page name, the light/dark toggle and the account menu. The header has a SLOT right
of the breadcrumb (`useHeaderSlot`, a context holding the element); the project view portals its
status, facts, roles and quick actions (Finish setup, Define/Edit region via `RegionBanner
inline`, the tour) into it. That replaced a project card above the panes, which spent ~130px of
workspace height repeating a name the breadcrumb already showed. Navigation is store state
(`view` + `selectedProjectId`), not a router.

Inside a project, two panes: the work column (Docs | Categories | RFIs | Settings) | the combined
PDF viewer with jump + highlight. Clicking a portion (e.g. "Structural") jumps the viewer to the
portion's start page and optionally filters chat retrieval to that portion.

**Drawing Compare** (client request, Nov 2026, step 1 of folding it in) is the separate ArcAligned Drawing Compare app
(repo `arcaligned-drawing-compare`, FastAPI + the desktop engine), run beside this one by the add-on
`deploy/docker-compose.compare.yml` on port 8100 and opened from the sidebar's "Drawing Compare" link (`COMPARE_URL` in
`AppShell.tsx`: `VITE_COMPARE_URL`, else port 8100 of the host the app is on). A separate port, not a path, because its
pages fetch absolute `/api/...` paths that would hit this API. Step 2, ONE SIGN-IN: the link opens a blank tab, asks
`POST /auth/compare-ticket` (60 s, single use, Redis `compare-ticket:*`, `auth.createCompareTicket`) and sends the tab to
`<compare>/sso?ticket=…`; the compare server redeems it server-to-server (`POST /auth/compare-ticket/redeem`, auth
rate tier, GETDEL) and sets its own signed 12 h cookie (its `web/sso.py`, on when `DRC_MAIN_API_URL` is set). Signing
out here does not end that cookie. Step 3, COMPARE DRAWINGS (Docs tab, `components/CompareDrawings.tsx`): pick an old
and a new set; `drawingCompare.pairSheets` pairs their pages by `pages.sheetNumber` (trimmed, case and spaces ignored, first
page of a repeated number, new set's order); `POST /documents/compare-ticket` puts {projectId, old, new} in the ticket, and
redeem answers `compare: {name, old/new: {url}, pairs}` with 15-minute SERVER presigns (`presignGetObjectInternal`). Drawing
Compare (`web/importer.py`) downloads both, writes one-page `<sheet>-old.pdf`/`-new.pdf` per pair into a new project and
opens it (`/?import=<job>`). Any two sets can be compared, not only revisions; the "New revision" button (Docs tab, completed documents) is back, and a superseded set is still offered as the old side. "Choose sheets" sends only the ticked sheet numbers (`sheets` on the ticket; one sheet = its old and new page): such a comparison is its own (named "(S2.115)" / "(3 sheets)"), reopened only by the same choice (`importer.find` matches the sheet keys; the list's `sheetNames` is what Open sends back), and asking again while it builds joins that build (`jobs.busy`).
Steps 4-5, SHARED + RESULTS IN THE PROJECT: each imported comparison carries `arcaligned.json` (uid, projectId, the two document ids
and filenames, each sheet's old/new page); the same two sets REOPEN it (`importer.find`, `/?project=`); a linked comparison is
visible only to people of its project (`store.MAIN_PROJECTS`, from the `projects` list redeem now returns, saved per user at
sign-in, so access changes land at the next sign-in; hand-made projects stay shared). This API reads them through
`compareClient.ts` → Drawing Compare's `/internal/comparisons` (list, changes, delete), each call carrying a one-time ticket for
ONE project (`createInternalCompareTicket` → redeem answers `{internal}`), so no key is shared; `COMPARE_INTERNAL_URL` (default
http://localhost:8100, Docker add-on http://compare:8000). `routes/comparisons.ts`: list, changes (each sheet's
`combinedPageNumber`, each change's box in the new sheet's UNROTATED points via the engine's own `region_boxes` + derotation),
and `POST …/rfi` (APPROVED changes only, verdict and text re-read from Drawing Compare, a draft RFI `checkType drawing_change`
pinned at the box, one per change: the `created` event's `changeRef` = uid:sheet:key). Deleting a project or a set deletes its
comparisons (never blocking). Shown under the Docs tab's documents (`ComparisonsList`). The changes live ONLY in Drawing Compare, whose working folder (`compare_data`) is mirrored into this app's bucket under `compare/` (its `web/bucket.py`, `DRC_S3_*`, set by the add-on from `LOCAL_S3_*` or `COMPARE_S3_*`): uploads ~30 s after a change, downloads everything into an empty volume before serving, deletes a remote file only when it was synced and is gone locally; everything but its sign-in key (`session.key`, `sso/`) is copied, finished quick compares included (their `job.json` reopens them after a restart); ONE server per prefix, enforced by an `.owner` lock in the bucket (a second refuses to start). Its own database `compare` on this app's Postgres (`web/db.py`, `DRC_DATABASE_URL`, created if missing): `comparisons` + `comparison_changes` (every change and verdict), re-indexed from the files by fingerprint after writes and finished jobs, read by `/internal/comparisons`; this app never reads those tables. Drawing Compare LOOKS like this app: its `static/css/theme.css` is a COPY of the blueprint palette (light + dark),
IBM Plex and the logo mark, and its `app.css` mimics the shadcn controls; a palette change here must be copied there.

Chat is a FLOATING window (`components/ChatDock.tsx`, client request Nov 2026): a round button at the
bottom-left of the work column by default (`data-tour="chat-toggle"`, draggable anywhere; only a DRAGGED position is saved, per browser as `cdip-chat-pos-v2`; the window opens beside it on whichever side has room) opens it like a website chatbot, with a bigger size
and a close button, on desktop and phone alike; expanded on a phone is full screen, and on a phone it steps aside when a citation jumps the viewer.
It is hidden with CSS when closed, so a thread survives. It is LOCKED (greyed, "ready when processing
finishes, N of M pages") while the disciplines chosen for full processing are still being read, and
unlocks by itself with a "Processing finished: chat is ready" note. The unlock is latched per browser
(`cdip-chat-ready-v2:{projectId}`, and only after a run that processed pages: v1 latched on "nothing left", which
was also "nothing chosen yet" and an "Unsorted" choice that sorting emptied, so chat opened mid-processing), so a later "Process now" does not take chat away again. Setup no
longer holds the workspace for processing: "Open the workspace" is enabled once the title block is
read, processing carries on in the background, and the project header shows "Processing N of M pages".

Either pane can go FULL VIEW (the maximize button in its header; Esc leaves) and take the whole
workspace. The other pane is hidden with CSS, not unmounted, so the viewer's scroll and an open RFI
survive the round trip, and a jump requested from a hidden-viewer state (a citation, a piece of RFI
evidence) brings the viewer back first. Below `lg` (1024px) the same one-pane state is chosen by a
Work | Drawings switcher. The work column is a container (`@container/work`), so the tab labels
shorten with the COLUMN's width, which the divider changes independently of the window's.

The work column's sections are Docs | Categories (the old Summary tab; `SUMMARY_BUTTONS` in `SummaryPanel.tsx` hides every Generate/Regenerate summary button at the client's request, a processed discipline shows "Processed", summaries already written still show) | RFIs (`components/RfiPanel.tsx`) | Settings
(`components/ProjectSettings.tsx`), shown as an icon tab bar in the column's sticky header (`WORK_TABS`).
The RFIs section shows only the targeted review's "By element" mode for now: the scan and the other review
modes are still built, with their switches removed (`mode` is fixed in `RfiReview.tsx` / `RfiTargetedReview.tsx`). Settings holds the project's details and every RFI SETTING the
RFIs tab used to carry beside the work — the targeted review's model, depth, care and token limits,
the AI comparison's model, batch/direct, budget and auto-start limit — saved on the project
(`projects.rfiSettings`, `RfiProjectSettings` + `rfiSettingsOf` in `@cdip/shared`, validated in
`routes/projects.ts` to a run's own bounds, owner only). Both runs default to Claude Sonnet 5.5 (`RFI_DEFAULT_MODEL`) until a model is saved; "Server default" stays in the dropdowns as an explicit choice (stored as null, the model the server's env picks). The RFIs tab reads them (`useRfiSettings`)
and shows one `SettingsLine` per run type whose link switches tabs through the store's `workTab`.
What to compare and which questions stay in the RFIs tab: that is the work, not a setting. The
tab opens on "Scan all drawings" — one button, code checks then the optional priced AI comparison
(`components/RfiReview.tsx`, see Generated RFIs below) — beside "Targeted review": the
review list, then the log, then "Add manually" as the secondary path. Clicking any pin or piece
of evidence drives the same `requestJump` the chat citations use. The panel keeps its OWN copy of the status
transition table so it can render only buttons that will work — a duplicate, so
`rfiStatus.uiMirror.test.ts` reads the panel's source and fails on a drift in either direction:
a button the API would 409, or a legal action whose button quietly vanished. The answer box
appears only on an `open` RFI, because `draft → answered` is not a legal transition, and it says
in the UI that the response is written by a person: nothing generated may reach that field.

### Design system

Every colour is a semantic token defined for both themes in `apps/web/src/index.css`
(`background`, `card`, `muted`, `primary`, `border`, `sidebar`, `destructive`, `success`,
`warning`, plus `chart-1..5` and `status-*` for data viz). Components never carry a raw hex, and
dark mode is a variable swap — the `.dark` class on `<html>`, driven by
`components/theme-provider.tsx` (light / dark / system, persisted). A PALETTE is chosen
separately (`html[data-palette]`, `cdip-palette`, set in `main.tsx` before the first paint):
"blueprint" (default; the ArcAligned logo's navy and cyan, `#15558F` / `#84D1F0` primaries), "teal"
and the original "neutral" are all selectable from the same menu. Surfaces that had no token now do —
`chat`, `chat-answer`, `chat-input`, `blueprint` (the auth panel's tint). The brand is image assets
in `src/assets/brand` (built from the client's logo files): `LogoMark` stacks the blue strokes over a
MASK whose grey ring and leg take the text colour, and `Wordmark` paints the "ArcAligned" lettering
and its tagline as masks in `primary`/`muted-foreground`, sized in em. The login screen shows the
wordmark alone (`Logo`); the sidebar shows the mark beside plain text "ArcAligned.AI". The auth
screens' right half (`AuthArt`) is a still photo of a scaffolded tower and its cranes (Unsplash, free licence, `assets/brand/auth-tower.jpg`, stored greyscale and toned by `mix-blend-luminosity` over `bg-blueprint`) under one headline: "Every question starts with the drawing." No animation. Marked-up PDF clouds are `#DC2626` (`rfi_package.RED`). Build UI out of the
primitives in `components/ui` (shadcn, unmodified API) and the app furniture in
`components/shared.tsx` (`PageHeader`, `TextField`, `Notice`, `Modal`, `ConfirmDialog`,
`PageLoading`, `SheetLink` — the one way a sheet reference that opens the viewer is drawn: an
outlined mono chip with the page and an arrow); charts read their colours from `charts/palette.ts`, which resolves to those same
tokens. Type (`index.css`, `main.tsx`, self-hosted through `@fontsource` so a LAN or offline install needs
no font CDN): IBM Plex Sans 400/400-italic/500/600/700 for the UI (`--font-sans`) and for headings
(`--font-heading`: h1–h4 and card/dialog/sheet titles, -0.02em letter spacing); IBM Plex Mono
400/500/600 (`--font-mono`) for sheet references (`.sheet-reference`, used by `SheetLink` and the
chat's source chips), code check IDs (G01, C01), and token counters. Density follows the
screen: `index.css` sets the ROOT size by CSS width (≥1600: 100%, 1366–1599 or ≤820 tall: 93.75%,
768–1365: 87.5%, phones 100%), and every size is rem, so one rule shrinks the whole app — CSS
width already includes Windows display scaling (a 1080p laptop at 150% is 1280 wide, where the
app used to look "zoomed in"). Percentages keep a user's own browser text size. The work and chat
columns default to a share of the window (`ProjectView.fitWidth`) and are saved only when a
divider is DRAGGED (keys `-v2`: the old ones were written on every load and froze 400/384px). The shadcn sources target React 19 — on this app's React 18, any component used as a
Radix `asChild` trigger (`Button`, `SidebarMenuButton`, `Input`, `Textarea`) must keep its
`forwardRef`.

## Parallelism

Runtime reference (queues, polling, capacity, cost): docs/runtime-architecture.md.

Jobs run concurrently per queue (`config.PROCESS_CONCURRENCY` etc., all defaulting to
`WORKER_CONCURRENCY`=4), and horizontally across replicas — throughput is
`replicas × concurrency`. Within one document, pages are extracted by a thread pool
(`PAGE_CONCURRENCY`, `processing._extract_pages`) — queue concurrency does nothing for a single
large PDF. Each page thread opens its OWN `fitz.Document` (a shared one is not thread-safe), and
`PROCESS_CONCURRENCY × PAGE_CONCURRENCY` is what sizes both memory and `DB_POOL_SIZE`.
PyMuPDF does NOT release the GIL: measured, page THREADS took turns on the CPU work and a document
took the sum of its pages' CPU time. So each page now runs in its own spawned process
(`PAGE_PROCESSES`, default on; `_page_in_process`, which opens the PDF once per process and sends
its timings and vision tally back to the parent, which keeps progress and counting). An error MuPDF raises cannot be pickled, so the page process
re-raises it as text; one picture it cannot decode (Madison 8595) no longer fails the page (`page_ocr.image_infos`). Measured on 36-60
UT Law S sheets, 4 at once, Google faked: quick pass 59 s → 21 s, full pass with a 7 s Google answer
116 s → 101 s (75 s at 8). A page process kept ~400 MB after six sheets until it hands memory back
after each page (`store_shrink` + `malloc_trim`): ~140 MB more per page in flight than a thread.
Threads stay when the upload reads pages with a LOCAL OCR engine (`_page_processes`), which every
process would load again. Each process has its own table-detection lock and budget, so every page
now gets table detection (a thread arriving mid-scan skipped its own).

`process_document` holds a `db.document_lock` (a `pg_try_advisory_lock`) for the whole run and
DISCARDS a delivery it cannot acquire: BullMQ re-delivers a job whose lock lapses, and with
`lockDuration` at the library's 30s default against documents that run for minutes, one 148-page
set really was processed by two executions at once. `WORKER_LOCK_DURATION_MS` (default 10 min)
makes the stall rare; the document lock makes it harmless. Each pool thread's `fitz.Document` is
closed when extraction drains — leaked handles are invisible on Linux but stop Windows deleting
the temp directory, turning a completed job into a `WinError 32`.

Three steps are project-wide rather than per-document — `recompute_combined_numbering`, the
portion rebuild (`upsert_portions`), and `assign_chunk_portions` — so they run inside
`db.project_lock(project_id)`, a Postgres advisory lock keyed on `sha256(projectId)[:8]`.
Without it, two documents of the same project finishing together interleave and corrupt the
manifest. It is a Postgres lock, not an in-process one, because the contenders are separate
replicas; Postgres frees it if a worker dies. Different projects never contend.

`db.connect()` borrows from a `psycopg_pool` (`DB_POOL_SIZE`, default `2 × WORKER_CONCURRENCY`) —
keep `replicas × DB_POOL_SIZE` under the server's `max_connections`. The Spaces client is sized from the worst case
across BOTH queues that touch storage at once (`SPACES_POOL_SIZE` → botocore
`max_pool_connections`): `PROCESS_CONCURRENCY × max(PAGE_CONCURRENCY, SPACES_DOWNLOAD_CONCURRENCY)
+ SCRAPE_CONCURRENCY × SPACES_DOWNLOAD_CONCURRENCY`. A download is NOT one stream — boto3's
transfer manager pulls 8 MB parts in parallel, so one large PDF can occupy the whole pool by
itself, which is what sizing it off the page threads alone missed. An undersized pool fails
quietly, as urllib3 discarding each returning connection and the next request re-handshaking TLS.

Extraction is network-bound, not CPU-bound: each page ships a full-resolution PNG, a thumbnail
and a text file, and a measured production run managed 6.7 pages/minute against Spaces where the
CPU-only benchmark reported 125. `benchmarks/extract_throughput.py --upload` measures the real
thing; without the flag it reports CPU only and says so. Raising concurrency
multiplies the Voyage/Anthropic request rate directly, so raise provider tiers first.

## Non-functional rules

- Async processing via BullMQ workers only; separate API from workers, scale workers on queue
  length; partition Qdrant by project/tenant.
- Thumbnails generated once, served via Spaces CDN.
- Batch embedding calls; reuse embeddings for unchanged revisions.
- Presigned URLs for all PDF/image access; TLS; encryption at rest; project-level RBAC;
  malware-scan uploads; sanitize input.
- Treat extracted document text as UNTRUSTED input (prompt-injection defense).

## Engineering conventions

- TypeScript strict mode across `/apps/web` and `/apps/api`. Zod validation on all API inputs.
- Every phase must end with the app runnable via `docker compose up`, with commands documented
  in README.md.
- All secrets from `.env` (keep `.env.example` current): `ANTHROPIC_API_KEY`,
  `VOYAGE_API_KEY`/`COHERE_API_KEY`/`GEMINI_API_KEY` (whichever `EMBEDDING_PROVIDER` selects),
  the object-storage credentials `STORAGE_BACKEND` selects
  (`SPACES_KEY`/`SPACES_SECRET`/`SPACES_ENDPOINT`/`SPACES_BUCKET`, or the `LOCAL_S3_*` set),
  `DATABASE_URL`, `REDIS_URL`, `QDRANT_URL`. The filled-in `deploy/.env.*` files are
  gitignored; only their `.example` templates are checked in.
