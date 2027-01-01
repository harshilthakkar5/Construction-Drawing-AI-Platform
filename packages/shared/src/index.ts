/**
 * Shared types for the Construction Drawing AI Platform.
 * Mirrors the vocabulary in CLAUDE.md; the Python workers duplicate the
 * queue names and payload shapes in workers/src/contracts.py — keep in sync.
 */

export type DocumentStatus = "uploaded" | "processing" | "completed" | "failed";

export type SummaryLevel = "page" | "section" | "portion" | "project";

/** Portion (discipline) buckets detected from sheet-number prefixes + title
 * blocks. Slugs mirror workers/src/classify.py PREFIX_TO_DISCIPLINE. */
export type Discipline =
  | "general"
  | "architectural"
  | "structural"
  | "civil"
  | "landscape"
  | "interiors"
  | "mechanical"
  | "hvac"
  | "plumbing"
  | "electrical"
  | "fire_protection"
  | "fire_alarm"
  | "telecommunications"
  | "information_technology"
  | "audio_visual"
  | "other";

/**
 * Roles a project can be created for — the disciplines whose questions the
 * reader cares about. Same vocabulary as `Discipline` so a role lines up with
 * the categories detected from sheet numbers, minus "other".
 */
export const PROJECT_ROLES: { value: Discipline; label: string }[] = [
  { value: "architectural", label: "Architectural" },
  { value: "structural", label: "Structural" },
  { value: "civil", label: "Civil" },
  { value: "landscape", label: "Landscape" },
  { value: "interiors", label: "Interiors" },
  { value: "mechanical", label: "Mechanical" },
  { value: "hvac", label: "HVAC" },
  { value: "plumbing", label: "Plumbing" },
  { value: "electrical", label: "Electrical" },
  { value: "fire_protection", label: "Fire Protection" },
  { value: "fire_alarm", label: "Fire Alarm" },
  { value: "telecommunications", label: "Telecommunications" },
  { value: "information_technology", label: "Information Technology" },
  { value: "audio_visual", label: "Audio Visual" },
  { value: "general", label: "General" },
];

export const PROJECT_ROLE_VALUES = PROJECT_ROLES.map((r) => r.value);

/**
 * Discipline-first processing. An upload gets only a quick pass (picture,
 * thumbnail, text layer); the full pass (OCR, search index) runs for the
 * disciplines a person chooses. These are ticked by default on the setup
 * screen. "unsorted" stands for pages with no discipline read.
 */
export const DEFAULT_PROCESS_DISCIPLINES: Discipline[] = ["general", "architectural", "structural"];
export const UNSORTED = "unsorted";

export interface ProcessingDisciplineDto {
  /** A `Discipline`, or "unsorted". */
  discipline: string;
  pages: number;
  processed: number;
  chosen: boolean;
  /** What processing this discipline has cost so far (search indexing, the vision
   * pass), priced at the API's rates. OCR runs locally and costs nothing. */
  costUsd: number;
  tokens: number;
}

export interface ProcessingStateDto {
  /** Every page is processed as it arrives (projects created before this existed). */
  processAll: boolean;
  disciplines: ProcessingDisciplineDto[];
  /** A document of the project is being processed right now. */
  running: boolean;
}

export const processingLabel = (discipline: string) =>
  discipline === UNSORTED ? "Unsorted" : discipline === "unclassified" ? "Unclassified" : roleLabel(discipline);

/** The processing key of a portion or manifest discipline (null = unsorted). */
export const processingKey = (discipline: string | null | undefined) => discipline ?? UNSORTED;

export const roleLabel = (value: string) =>
  PROJECT_ROLES.find((r) => r.value === value)?.label ?? value;

/** Bounding box in PDF page coordinates. */
export interface BBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Metadata carried by every chunk (see "Chunking strategy" in CLAUDE.md). */
export interface ChunkMetadata {
  chunk_id: string;
  document_id: string;
  page: number;
  portion: string;
  discipline: Discipline;
  bbox: BBox;
  text: string;
  image_ref: string | null;
  revision: number;
  token_count: number;
}

/** Page manifest entry: virtual merge of (document, page) → combined page number. */
export interface PageManifestEntry {
  documentId: string;
  pageNumber: number;
  combinedPageNumber: number;
}

// --- Spaces/MinIO bucket layout ---

/**
 * The bucket layout, as templates rather than functions, because the Python
 * worker needs the same paths and this is the ONE place they are written.
 * `workers/src/generated.py` is emitted from these by packages/shared/codegen.mjs;
 * the TypeScript `objectKeys` below is derived from them too, so neither side
 * is a copy of the other.
 */
export const OBJECT_KEY_TEMPLATES = {
  originalPdf: "projects/{projectId}/pdfs/{documentId}/original.pdf",
  pageImage: "projects/{projectId}/pdfs/{documentId}/pages/{page}.png",
  pageThumb: "projects/{projectId}/pdfs/{documentId}/thumbs/{page}.jpg",
  pageText: "projects/{projectId}/pdfs/{documentId}/text/{page}.txt",
  /** A targeted RFI review's evidence picture — the exact image the model
   * saw, kept so the report shows what a finding was drawn from. */
  reviewEvidence: "projects/{projectId}/rfi-reviews/{runId}/evidence/{evidenceId}.png",
  /** A marked-up RFI package: cover form + the drawing sheets with clouds. */
  rfiPackage: "projects/{projectId}/rfi-packages/{packageId}.pdf",
  /** A diagnostic export of one RFI run (RFI_DIAGNOSTICS=on): every model
   * request and response, every image sent, the evidence and the final output,
   * zipped. `kind` is full-scan | review. */
  rfiDiagnostics: "projects/{projectId}/rfi-diagnostics/{kind}-{runId}.zip",
} as const;

function fillTemplate(
  template: string,
  vars: Record<string, string | number>,
): string {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) => {
    const value = vars[key];
    if (value === undefined) throw new Error(`object key template needs ${key}`);
    return String(value);
  });
}

export const objectKeys = {
  originalPdf: (projectId: string, documentId: string) =>
    fillTemplate(OBJECT_KEY_TEMPLATES.originalPdf, { projectId, documentId }),
  pageImage: (projectId: string, documentId: string, page: number) =>
    fillTemplate(OBJECT_KEY_TEMPLATES.pageImage, { projectId, documentId, page }),
  pageThumb: (projectId: string, documentId: string, page: number) =>
    fillTemplate(OBJECT_KEY_TEMPLATES.pageThumb, { projectId, documentId, page }),
  pageText: (projectId: string, documentId: string, page: number) =>
    fillTemplate(OBJECT_KEY_TEMPLATES.pageText, { projectId, documentId, page }),
  reviewEvidence: (projectId: string, runId: string, evidenceId: string) =>
    fillTemplate(OBJECT_KEY_TEMPLATES.reviewEvidence, { projectId, runId, evidenceId }),
  rfiPackage: (projectId: string, packageId: string) =>
    fillTemplate(OBJECT_KEY_TEMPLATES.rfiPackage, { projectId, packageId }),
  rfiDiagnostics: (projectId: string, kind: "full-scan" | "review", runId: string) =>
    fillTemplate(OBJECT_KEY_TEMPLATES.rfiDiagnostics, { projectId, kind, runId }),
} as const;

// --- API DTOs ---

export interface ProjectDto {
  id: string;
  name: string;
  description: string | null;
  /** Disciplines the project is read for; steers summary emphasis only. */
  roles: string[];
  createdAt: string;
  /** "Find RFIs in drawings" starts the AI comparison by itself when it may
   * cost up to this many dollars; null = always ask. Owner-set. */
  rfiAutoScanUsd?: number | null;
  /** Owner-set RFI settings; read through `rfiSettingsOf`. */
  rfiSettings?: Partial<{ review: Partial<RfiProjectSettings["review"]>; fullScan: Partial<RfiProjectSettings["fullScan"]> }> | null;
}

export interface DocumentDto {
  id: string;
  projectId: string;
  filename: string;
  pages: number;
  revision: number;
  status: DocumentStatus;
  /** FR-4: document this row replaces (null for first revisions). */
  previousVersionId: string | null;
  /** FR-4: set once a newer revision finished processing; superseded
   * documents are hidden from the manifest and retrieval. */
  supersededAt: string | null;
  /** False keeps the document out of every RFI review scope — set
   * automatically for a document that looks like an RFI (the answer key is
   * never input), and switchable on the Docs tab. */
  includeInRfiAnalysis: boolean;
  rfiExclusionReason: string | null;
  /** What the worker is doing now (null before it starts). */
  progress: DocumentProgress | null;
  /** Why processing stopped or is being retried (null when all is well). */
  problem: DocumentProblem | null;
  createdAt: string;
}

/** Pipeline stages in the order the worker runs them
 * (workers/src/processing.py writes these exact names). */
export const DOCUMENT_STAGES = {
  download: { label: "Opening the PDF", from: 0, to: 5 },
  extract: { label: "Reading pages", from: 5, to: 80 },
  revisions: { label: "Replacing the older version", from: 80, to: 82 },
  numbering: { label: "Putting pages in order", from: 82, to: 85 },
  embed: { label: "Making the drawings searchable", from: 85, to: 98 },
  finalize: { label: "Finishing up", from: 98, to: 100 },
} as const;
export type DocumentStage = keyof typeof DOCUMENT_STAGES;

export interface DocumentProgress {
  stage: DocumentStage;
  done?: number;
  total?: number;
  /** Pages read by OCR so far (extract stage). */
  ocr?: number;
  at: string;
}

/** Why a job (document processing, a summary, an RFI run) stopped, in plain
 * words. The worker (workers/src/doc_errors.py) and the upload route write the
 * key; the UI shows these words, never the raw error. */
export const PROBLEMS = {
  ai_credits: {
    title: "The AI service has run out of credit",
    action: "Ask your administrator to top up the AI account, then try again.",
  },
  ai_key: {
    title: "The AI service connection isn't set up correctly",
    action: "Ask your administrator to check the AI service key, then try again.",
  },
  ai_busy: {
    title: "The AI service is busy right now",
    action: "Wait a few minutes and try again.",
  },
  offline: {
    title: "This computer lost its internet connection",
    action: "Check the internet connection. It tries again by itself, and pages already read are kept.",
  },
  storage: {
    title: "We couldn't fetch the uploaded file",
    action: "Try again. If it keeps failing, delete the document and upload it again.",
  },
  pdf_damaged: {
    title: "This PDF looks damaged or password-protected",
    action: "Save or export it again from your PDF software without a password, then upload it again.",
  },
  not_pdf: {
    title: "This file isn't a PDF",
    action: "Delete it and upload the drawing set as a PDF.",
  },
  malware: {
    title: "The virus scan flagged this file",
    action: "Delete it and upload a clean copy.",
  },
  scan_unavailable: {
    title: "The virus scanner wasn't available",
    action: "Delete it and upload it again in a few minutes.",
  },
  memory: {
    title: "The server ran out of memory on this file",
    action: "Ask your administrator to give the processing server more memory, then try again.",
  },
  disk: {
    title: "The server ran out of disk space",
    action: "Ask your administrator to free up space, then try again.",
  },
  connection: {
    title: "A connection between our services dropped",
    action: "Try again. Pages already read are kept.",
  },
  ai_reply: {
    title: "The AI's answer couldn't be used",
    action: "Try again. It usually works the second time.",
  },
  nothing_to_read: {
    title: "There's no readable text to work from yet",
    action: "Check that the drawings finished processing and their sheets are categorised, then try again.",
  },
  disabled: {
    title: "This feature is switched off on the server",
    action: "Ask your administrator to turn it on.",
  },
  worker_stopped: {
    title: "The processing server stopped while working on this",
    action: "Try again. Work already finished is kept.",
  },
  invalid_input: {
    title: "Some of the details entered aren't valid",
    action: "Check what you entered and try again.",
  },
  not_found: {
    title: "That item no longer exists",
    action: "Refresh the page. It may have been deleted.",
  },
  unknown: {
    title: "Something went wrong",
    action: "Try again. If it keeps failing, contact support.",
  },
} as const;
export type ProblemKind = keyof typeof PROBLEMS;

/**
 * How raw error text maps to a kind: checked in order, first match wins, so
 * specific rules come first (a "quota exceeded" 429 is out of credit, not
 * merely busy). Patterns are case-insensitive and use only syntax JavaScript
 * and Python share; codegen copies this list into workers/src/generated.py.
 */
export const PROBLEM_RULES: readonly (readonly [ProblemKind, string])[] = [
  ["disk", "no space left on device|disk quota"],
  ["memory", "memoryerror|out of memory|cannot allocate|could not create a primitive"],
  // Before storage: an unreachable host names the storage URL too, but the
  // fix is the network, not the file.
  ["offline",
    "getaddrinfo|name ?resolution|failed to resolve|nodename nor servname|network is unreachable" +
    "|no route to host|internet connection|failed to fetch|networkerror|load failed"],
  ["storage", "nosuchkey|nosuchbucket|accessdenied|getobject|headobject|endpoint url|botocore"],
  ["disabled", "summaries disabled|_enabled=false|\\bis (?:switched |turned )?off\\b|=off\\b"],
  ["ai_credits",
    "credit balance|insufficient[_ ](?:quota|balance|funds)|billing|payment required|\\b402\\b" +
    "|exceeded your (?:current )?quota|plan limit|trial key|out of credits?"],
  ["ai_key",
    "invalid[ _-]?(?:x-)?api[ _-]?key|api key not valid|incorrect api key|authentication[_ ]error" +
    "|unauthori[sz]ed|\\b401\\b|permission[_ ]denied|no (?:anthropic|gemini|voyage|cohere)_api_key" +
    "|no api key|api_key (?:is )?not set"],
  ["ai_busy",
    "rate[ _-]?limit|too many requests|\\b429\\b|overloaded|\\b529\\b|resource[_ ]exhausted" +
    "|service unavailable|\\b50[234]\\b|internal server error"],
  ["worker_stopped", "worker stopped|stopped responding|presumed dead"],
  ["nothing_to_read", "no pages with extracted text|no page summaries|no portion summaries"],
  ["ai_reply", "nothing citable|invalid json|not valid json|could not be parsed"],
  ["pdf_damaged",
    "filedataerror|cannot open broken|broken document|format error|password|encrypted|not a pdf" +
    "|no objects found|zlib"],
  ["connection",
    "connection (?:refused|reset|aborted|error)|timed? ?out|operationalerror|qdrant|could not connect"],
  ["invalid_input", "validation failed"],
  ["not_found", "^not found$"],
];

/** The kind for a raw error text ("unknown" when nothing matches). */
export function classifyProblem(text: string | null | undefined): ProblemKind {
  if (!text) return "unknown";
  const hit = PROBLEM_RULES.find(([, pattern]) => new RegExp(pattern, "i").test(text));
  return hit ? hit[0] : "unknown";
}

export interface DocumentProblem {
  kind: ProblemKind;
  /** Technical text, for support — shown collapsed. */
  detail?: string;
  attempt?: number;
  attempts?: number;
  /** True while the queue will try again by itself. */
  retrying?: boolean;
  at: string;
}

/** Percent done for a progress bar, from the stage's slice of 0–100. */
export function documentPercent(p: DocumentProgress | null | undefined): number {
  if (!p) return 0;
  const s = DOCUMENT_STAGES[p.stage];
  if (!s) return 0;
  const frac = p.total ? Math.min(1, (p.done ?? 0) / p.total) : 0;
  return Math.round(s.from + (s.to - s.from) * frac);
}

/** One plain sentence for the current step. */
export function documentStageText(p: DocumentProgress | null | undefined): string {
  if (!p) return "Waiting to start…";
  const label = DOCUMENT_STAGES[p.stage]?.label ?? "Working";
  if (p.stage === "extract" && p.total) {
    const ocr = p.ocr ? ` (${p.ocr} read from drawn text)` : "";
    return `${label}: ${p.done ?? 0} of ${p.total}${ocr}`;
  }
  return `${label}…`;
}

/** The problem's plain words, falling back to "unknown" for a kind this
 * client does not know yet. */
export function problemText(kind: string | null | undefined): { title: string; action: string } {
  return PROBLEMS[(kind ?? "unknown") as ProblemKind] ?? PROBLEMS.unknown;
}

// Marks of text written for a developer, not a person: error class names,
// env-variable names, URLs, ids, status codes, stack frames, file paths.
// Case-insensitive; codegen copies it to the worker (doc_errors.user_message).
export const TECHNICAL_PATTERN =
  "[A-Za-z]+(?:Error|Exception)\\b|\\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\\b|https?:\\/\\/|\\b[0-9a-f]{8}-[0-9a-f]{4}-|\\b(?:HTTP|status|code)[ =:]*\\d{3}\\b|\\bat \\S+ \\(|\\.(?:py|ts|js)\\b|[{}]|\u2192|errno|traceback|prisma|psycopg|botocore|\\bsql\\b|\\bnull\\b|\\bundefined\\b|internal error|env file|worker log";
const TECHNICAL = new RegExp(TECHNICAL_PATTERN, "i");

/** The words a person may see for an error. A sentence our own code wrote for
 * people is kept; anything technical becomes the plain words for its kind
 * (PROBLEMS), so no error class, key name, URL or id ever reaches the screen. */
export function userMessage(raw: string | null | undefined): string {
  const text = (raw ?? "").trim();
  if (!text || TECHNICAL.test(text) || classifyProblem(text) !== "unknown") {
    const p = problemText(classifyProblem(text));
    return `${p.title}. ${p.action}`;
  }
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Summary run stages (workers/src/summarize.py writes these names). */
export const SUMMARY_STAGES = {
  pages: { label: "Summarising each page", from: 0, to: 80 },
  sections: { label: "Grouping pages into sections", from: 80, to: 92 },
  rollup: { label: "Writing the discipline summary", from: 92, to: 100 },
} as const;
export type SummaryStage = keyof typeof SUMMARY_STAGES;

export interface SummaryProgress {
  stage: SummaryStage;
  done?: number;
  total?: number;
  at: string;
}

/** Percent and one plain line for a summary run's progress bar. */
export function summaryProgressView(p: SummaryProgress | null | undefined): { percent: number; text: string } {
  const s = p ? SUMMARY_STAGES[p.stage] : undefined;
  if (!p || !s) return { percent: 0, text: "Getting started…" };
  const frac = p.total ? Math.min(1, (p.done ?? 0) / p.total) : 0;
  const count = p.total ? `: ${p.done ?? 0} of ${p.total}` : "…";
  return { percent: Math.round(s.from + (s.to - s.from) * frac), text: `${s.label}${count}` };
}

/**
 * A stored box as the viewer must draw it. Every box this system stores — a
 * chunk's, a piece of RFI evidence's, an RFI pin's — is in the page's
 * UNROTATED space, because that is the space PyMuPDF's `get_text` reports and
 * its annotations take. The viewer shows the page as DISPLAYED, so on a
 * /Rotate 90 sheet (most of a client's architectural set) an unmapped box
 * lands on the wrong part of the drawing. `pageWidth`/`pageHeight` are the
 * DISPLAY size (`pages.pdfWidth`/`pdfHeight`). An unknown rotation is drawn
 * as 0 — the old behaviour — rather than guessed.
 * Golden fixture: packages/shared/fixtures/display-box.json (PyMuPDF's own
 * rotation_matrix), read by this package's tests and the worker's.
 */
export function displayBox(
  bbox: { x: number; y: number; width: number; height: number },
  rotation: number | null | undefined,
  pageWidth: number,
  pageHeight: number,
): { x: number; y: number; width: number; height: number } {
  const { x, y, width: w, height: h } = bbox;
  switch ((((rotation ?? 0) % 360) + 360) % 360) {
    case 90:
      return { x: pageWidth - (y + h), y: x, width: h, height: w };
    case 180:
      return { x: pageWidth - (x + w), y: pageHeight - (y + h), width: w, height: h };
    case 270:
      return { x: y, y: pageHeight - (x + w), width: h, height: w };
    default:
      return { x, y, width: w, height: h };
  }
}

/** One combined-viewer page, in manifest order. */
export interface ManifestEntryDto extends PageManifestEntry {
  filename: string;
  hasImage: boolean;
  /** PDF page size in points (bbox coordinate space) — null until processed. */
  pageWidth: number | null;
  pageHeight: number | null;
  /** The page's /Rotate (0/90/180/270) — what maps a stored (unrotated) box
   * onto the displayed page. Null for a page ingested before it was recorded
   * until the region is re-scraped or the document reprocessed. */
  rotation: number | null;
  /** Discipline read off this page's sheet number; null until classified.
   * The viewer filters on it, so it is per PAGE — a discipline's pages are
   * routinely non-contiguous and a portion's span alone cannot express that. */
  discipline: Discipline | "unclassified" | null;
  /** The sheet number the discipline came from, e.g. "S-103.0". */
  sheetNumber: string | null;
  /** What the sheet is (plan, schedule, section…) and its level, read by a
   * scan's page facts; null until a scan has read the page. */
  sheetKind?: SheetKind | null;
  level?: string | null;
  /** The title-block step's sheet read (workers/src/sheet_info.py): the
   * sheet's title, every level it is drawn for (one per floor, "LEVEL 3",
   * "LEVEL B2", "ROOF"), and the sheets it points at as printed ("S3.2"). */
  sheetTitle?: string | null;
  levels?: string[];
  sheetRefs?: string[];
  /** The full pass (OCR, search index) has run on this page. */
  processed?: boolean;
}

// --- The sheet map: how the sheets of a set connect --------------------------

/** One sheet, as a link the viewer can open. */
export interface SheetLink {
  combinedPageNumber: number;
  sheetNumber: string | null;
  title: string | null;
  discipline: Discipline | "unclassified" | null;
}

export interface SheetConnections extends SheetLink {
  levels: string[];
  kind: SheetKind | null;
  /** Sheets in the set this one points at ("SEE S3.2", "5/A501"). */
  references: SheetLink[];
  /** Sheets it points at that are not in the set, as printed. */
  missingReferences: string[];
  /** Sheets pointing at this one. */
  referencedBy: SheetLink[];
  /** Plans of OTHER disciplines drawn for one of its levels. */
  sameLevel: SheetLink[];
  /** For an enlarged or partial plan: the overall plans of its discipline and level. */
  overall: SheetLink[];
  /** For an overall plan: the enlarged plans of its discipline and level. */
  enlarged: SheetLink[];
}

export interface SheetMap {
  /** Every level found, in building order (basements, ground, 1..n, roof), with its sheets. */
  levels: { level: string; sheets: SheetLink[] }[];
  /** Sheets drawn for no single level: details, sections, schedules, notes, or not read. */
  noLevel: SheetLink[];
  /** Per combined page number. */
  sheets: Record<number, SheetConnections>;
}

/** "S-501" and "S501" are one sheet — rfi_checks.normalize, the same rule. */
export function sheetKey(sheet: string | null | undefined): string {
  return (sheet ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");
}

/** Building order: basements deepest first, ground, numbered floors, then named levels. */
export function levelRank(level: string): [number, number, string] {
  const basement = /^LEVEL B(\d+)$/.exec(level);
  if (basement) return [0, -Number(basement[1]), level];
  if (/GROUND|GRADE|LOWER/.test(level)) return [1, 0, level];
  const numbered = /^(?:UPPER )?LEVEL (\d+)/.exec(level);
  if (numbered) return [2, Number(numbered[1]), level];
  const order = ["MEZZANINE", "PENTHOUSE", "ROOF"];
  const named = order.indexOf(level);
  return [3, named === -1 ? order.length : named, level];
}

function compareLevels(a: string, b: string): number {
  const [x, y] = [levelRank(a), levelRank(b)];
  return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]);
}

const PLAN_KINDS: (SheetKind | null)[] = ["plan", "enlarged_plan"];
const ENLARGED_TITLE = /\b(?:ENLARGED|PARTIAL)\b/i;

/**
 * How the sheets connect, from what the title-block step read (pure):
 * level → sheets, the same level across disciplines, an enlarged plan and its
 * overall plan, and which sheet points at which. Nothing here is a model's
 * judgement — levels and references are what the sheets print.
 */
/**
 * Where a stored pin (an RFI location, a finding's evidence) is NOW. Its combined page
 * number is a snapshot: replacing an earlier set renumbers every page after it, and a
 * replaced set leaves the viewer. Its own page while that document is live; else the
 * live page with the same sheet number (the revision), marked `revised`; else nothing.
 * With no manifest loaded yet the snapshot stands.
 */
export function livePin(
  entries: ManifestEntryDto[] | undefined,
  pin: { documentId: string | null; pageNumber: number; sheetNumber: string | null; combinedPageNumber: number | null },
): { page: number | null; revised: boolean } {
  if (!entries?.length) return { page: pin.combinedPageNumber, revised: false };
  const own = entries.find((e) => e.documentId === pin.documentId && e.pageNumber === pin.pageNumber);
  if (own) return { page: own.combinedPageNumber, revised: false };
  const sheet = pin.sheetNumber ? entries.filter((e) => e.sheetNumber === pin.sheetNumber).at(-1) : undefined;
  return { page: sheet?.combinedPageNumber ?? null, revised: true };
}

export function buildSheetMap(entries: ManifestEntryDto[]): SheetMap {
  const link = (e: ManifestEntryDto): SheetLink => ({
    combinedPageNumber: e.combinedPageNumber,
    sheetNumber: e.sheetNumber,
    title: e.sheetTitle ?? null,
    discipline: e.discipline,
  });
  const enlarged = (e: ManifestEntryDto) =>
    e.sheetKind === "enlarged_plan" || (e.sheetKind === "plan" && ENLARGED_TITLE.test(e.sheetTitle ?? ""));
  const overallPlan = (e: ManifestEntryDto) => e.sheetKind === "plan" && !enlarged(e);
  const shares = (a: ManifestEntryDto, b: ManifestEntryDto) => (a.levels ?? []).some((l) => (b.levels ?? []).includes(l));
  const byKey = new Map<string, ManifestEntryDto[]>();
  for (const e of entries) {
    const key = sheetKey(e.sheetNumber);
    if (key) byKey.set(key, [...(byKey.get(key) ?? []), e]);
  }

  const sheets: Record<number, SheetConnections> = {};
  for (const e of entries) {
    const references: SheetLink[] = [];
    const missingReferences: string[] = [];
    const own = sheetKey(e.sheetNumber);
    for (const ref of e.sheetRefs ?? []) {
      const key = sheetKey(ref);
      if (!key || key === own) continue;
      const found = byKey.get(key);
      if (!found) {
        if (!missingReferences.includes(ref)) missingReferences.push(ref);
        continue;
      }
      for (const target of found) {
        if (!references.some((r) => r.combinedPageNumber === target.combinedPageNumber)) references.push(link(target));
      }
    }
    const others = entries.filter((o) => o !== e && shares(e, o));
    sheets[e.combinedPageNumber] = {
      ...link(e),
      levels: e.levels ?? [],
      kind: e.sheetKind ?? null,
      references,
      missingReferences,
      referencedBy: [],
      sameLevel: others
        .filter((o) => o.discipline !== e.discipline && PLAN_KINDS.includes(o.sheetKind ?? null))
        .map(link),
      overall: enlarged(e) ? others.filter((o) => o.discipline === e.discipline && overallPlan(o)).map(link) : [],
      enlarged: overallPlan(e) ? others.filter((o) => o.discipline === e.discipline && enlarged(o)).map(link) : [],
    };
  }
  for (const e of entries) {
    for (const target of sheets[e.combinedPageNumber]?.references ?? []) {
      sheets[target.combinedPageNumber]?.referencedBy.push(link(e));
    }
  }

  const byLevel = new Map<string, SheetLink[]>();
  const noLevel: SheetLink[] = [];
  for (const e of entries) {
    if (!e.levels?.length) noLevel.push(link(e));
    for (const level of e.levels ?? []) byLevel.set(level, [...(byLevel.get(level) ?? []), link(e)]);
  }
  const levels = [...byLevel.keys()].sort(compareLevels).map((level) => ({ level, sheets: byLevel.get(level)! }));
  return { levels, noLevel, sheets };
}

/** "LEVEL 3" → "Level 3", "LEVEL B2" → "Level B2", "ROOF" → "Roof". */
export function levelLabel(level: string): string {
  return level.toLowerCase().replace(/\b([a-z])/g, (c) => c.toUpperCase());
}

/** FR-15: one portion per discipline, spanning all of its pages. */
export interface PortionDto {
  id: string;
  projectId: string;
  name: string;
  discipline: Discipline | "unclassified" | null;
  startPage: number;
  endPage: number;
  /** Pages carrying this discipline (differs from the span when interleaved). */
  pageCount: number;
  summary: string | null;
  /** Summaries are user-approved — "none" until someone presses the button. */
  summaryStatus: PortionSummaryStatus;
  summaryRequestedAt: string | null;
  summaryCompletedAt: string | null;
  summaryError: string | null;
  /** Running summary's stage and count, for the progress bar. */
  summaryProgress: SummaryProgress | null;
  /** The size the last run asked for — the dialog preselects it. */
  summaryDetail: SummaryDetail | null;
  /** A sheet number scraped from this discipline's pages, for the UI label. */
  sheetNumberSample?: string | null;
}

// --- Title-block region (region-based discipline detection) ---

export type RegionScrapeStatus = "pending" | "running" | "completed" | "failed";

export type PortionSummaryStatus =
  | "none"
  | "queued"
  | "running"
  | "ready"
  | "failed"
  | "stale";

/** How a page's region text was obtained (see workers/src/region.py). */
export type RegionExtractionMethod = "vector" | "words" | "ocr" | "none";

/** The box the user drew over the title block, in relative page coordinates. */
export interface RegionBox {
  relX: number;
  relY: number;
  relW: number;
  relH: number;
}

export interface SheetRegionDto extends RegionBox {
  sampleDocumentId: string | null;
  samplePageNumber: number | null;
  version: number;
  scrapeStatus: RegionScrapeStatus;
  scrapedPages: number;
  totalPages: number;
  notFoundPages: number;
  lastError: string | null;
  lastScrapedAt: string | null;
  updatedAt: string;
  /** The step a running read is on; null before the first progress write. */
  progress: RegionProgress | null;
  /** The last read was stopped by a person (scrapeStatus is "failed"). */
  stopped: boolean;
}

/** lastError of a read a person stopped (POST /region/rescrape/stop). */
export const REGION_STOPPED = "STOPPED_BY_USER";

/** The three steps of a title-block read, with their share of the bar
 * (weighted by a measured 423-sheet read: boxes 1m42s, AI 56s, grouping 1s). */
export const REGION_STAGES = {
  reading: { label: "Reading title blocks", unit: "sheets", from: 0, to: 64 },
  sheets: { label: "Reading sheet titles and levels with AI", unit: "batches", from: 64, to: 98 },
  grouping: { label: "Sorting sheets into disciplines", unit: "", from: 98, to: 100 },
} as const;

export interface RegionProgress {
  stage: keyof typeof REGION_STAGES;
  done?: number;
  total?: number;
}

export function regionPercent(p: RegionProgress | null | undefined): number {
  const s = p && REGION_STAGES[p.stage];
  if (!s) return 0;
  const frac = p.total ? Math.min(1, (p.done ?? 0) / p.total) : 0;
  return Math.round(s.from + (s.to - s.from) * frac);
}

export function regionStageText(p: RegionProgress | null | undefined): string {
  const s = p && REGION_STAGES[p.stage];
  if (!s) return "Waiting for the worker…";
  return p.total && s.unit ? `${s.label}: ${p.done ?? 0} of ${p.total} ${s.unit}` : `${s.label}…`;
}

/** One row of the "what does this box scrape?" dry run. */
export interface RegionPreviewRowDto {
  combinedPageNumber: number;
  documentId: string;
  filename: string;
  /** Empty when the box came back blank on this page. */
  text: string;
  method: RegionExtractionMethod;
}

export interface RegionPreviewDto {
  rows: RegionPreviewRowDto[];
  foundCount: number;
  notFoundCount: number;
}

/** A numbered, clickable chat source (FR-21): chunk → document/page/bbox. */
export interface ChatSourceDto {
  index: number;
  label: string;
  chunkId: string;
  documentId: string;
  filename: string;
  pageNumber: number;
  combinedPageNumber: number;
  bbox: BBox;
  /** PDF page size in points for FR-19 highlight scaling (null = no highlight). */
  pageWidth?: number | null;
  pageHeight?: number | null;
  /** Sheet number off the title block ("S-004"); null when unscraped. Already
   * folded into `label`, and exposed separately so the UI can show it apart
   * from the page number. */
  sheetNumber?: string | null;
  /** Discipline slug of the page the chunk sits on. */
  discipline?: string | null;
  /** "description" when the cited chunk is a vision model's account of the
   * drawing's geometry rather than text lifted off the sheet. The UI marks
   * those, because clicking through to a highlight whose words are nowhere on
   * the page would otherwise read as a broken citation. "gridmarks" when it is
   * the geometric reading of which mark is printed at which grid crossing
   * (workers/src/gridmarks.py) — measured, not written by a model. */
  kind?: string | null;
}

/**
 * What the labels in a gridmarks chunk ARE, decided by the discipline of the
 * sheet they are printed on.
 *
 * The geometric reader (workers/src/gridmarks.py) runs at ingest, before the
 * title block is scraped, so it cannot know. It places every mark-shaped word
 * at its crossing, and on a structural sheet those are elements — C-6, SR-8,
 * PC1, HSS8X8X1/4. On the client's architectural A3.01 the same shape is a
 * unit or room tag (A4B, S1B, B2), and the chat listed them as "marks printed
 * at intersections" beside the structural sheet's columns, as if they were
 * the same kind of thing. Known and not structural → "tags". Unknown (not yet
 * scraped, or "other") stays "marks", the reader's own neutral word.
 *
 * The API tells the model and the chat's source chip tells the person; the
 * worker's summary prompt mirrors it as `gridmarks.grid_label_kind`, and both
 * sides test against packages/shared/fixtures/grid-label-kind.json.
 */
export type GridLabelKind = "marks" | "tags";

export function gridLabelKind(discipline: string | null | undefined): GridLabelKind {
  const d = discipline?.trim().toLowerCase();
  if (!d || d === "structural" || d === "other") return "marks";
  return "tags";
}

/** FR-19: chunk → viewer location, served by /projects/:id/chunks/:chunkId/location. */
export interface ChunkLocationDto {
  chunkId: string;
  documentId: string;
  filename: string;
  pageNumber: number;
  combinedPageNumber: number;
  bbox: BBox;
  pageWidth: number | null;
  pageHeight: number | null;
}

// --- Auth (Phase 5 RBAC) ---

export type ProjectRole = "owner" | "member";

export interface UserDto {
  id: string;
  email: string;
  /** Display name — derived from firstName + lastName on register/update. */
  name: string;
  firstName?: string | null;
  lastName?: string | null;
  company?: string | null;
  createdAt?: string | null;
}

export interface AuthResponseDto {
  token: string;
  user: UserDto;
}

export interface ProjectMemberDto extends UserDto {
  role: ProjectRole;
  addedAt: string;
}

export interface ChatResponseDto {
  sessionId: string;
  /** The assistant message, so a person can send it to "Needs your review". */
  messageId: string;
  /** Answer text with [n] citation markers matching sources[].index. */
  answer: string;
  sources: ChatSourceDto[];
  /** The one RFI question the answer proposed (its "RFI:" line), if any. */
  rfiSuggestion: string | null;
}

/** One past conversation in a project's chat history picker. */
export interface ChatSessionDto {
  id: string;
  createdAt: string;
  /** Last activity — what the history window filters on. */
  lastMessageAt: string;
  messageCount: number;
  /** The session's first question, as its title in the list. */
  preview: string;
}

/** A persisted turn (FR-23), as the history picker replays it. */
export interface ChatMessageDto {
  id: string;
  role: "user" | "assistant";
  content: Record<string, unknown>;
  sources?: ChatSourceDto[] | null;
  createdAt: string;
}

/** Time windows the history picker offers. "custom" takes from/to instead. */
export const CHAT_HISTORY_WINDOWS = ["1h", "24h", "7d", "30d", "3m", "all", "custom"] as const;
export type ChatHistoryWindow = (typeof CHAT_HISTORY_WINDOWS)[number];

export interface InitiateUploadResponse {
  documentId: string;
  uploadId: string;
  key: string;
  partSize: number;
}

// --- BullMQ queues (consumed by the Python workers) ---

export const QUEUES = {
  processDocument: "process-document",
  scrapeRegion: "scrape-region",
  summarizePortion: "summarize-portion",
  summarizeProject: "summarize-project",
  rfiScan: "rfi-scan",
  rfiReview: "rfi-review",
  rfiPackage: "rfi-package",
  rfiFullScan: "rfi-full-scan",
} as const;

export interface ProcessDocumentJob {
  projectId: string;
  documentId: string;
  spacesKey: string;
}

/** Apply the project's title-block region to its pages, then classify them. */
export interface ScrapeRegionJob {
  projectId: string;
  /** The worker discards the job when the stored region version moved on
   * (the user edited the box again while this one was queued). */
  regionVersion: number;
  /** Scope to one document — a new upload into a project that already has a
   * region. Omit to (re-)scrape the whole project. */
  documentId?: string;
}

/** Dry run: scrape a candidate box on a handful of sample pages so the user
 * can check it before paying for a whole-project scrape. Queued on the
 * scrape-region queue under the job name "preview"; the worker's return value
 * IS the result, which the API reads back off the job — PDF bytes are never
 * touched inside an HTTP request. */
export interface RegionPreviewJob {
  projectId: string;
  box: RegionBox;
  sampleSize: number;
}

/** FR-10/12 on demand: summarize ONE discipline, because a user asked. */
export interface SummarizePortionJob {
  projectId: string;
  portionId: string;
  requestedById?: string;
  /** SUMMARY_DETAILS key; omitted = the worker's SUMMARY_DETAIL default. */
  detail?: SummaryDetail;
}

export interface SummarizeProjectJob {
  projectId: string;
  detail?: SummaryDetail;
}

/**
 * How big a summary is: at most `points` highlights and an overview of the
 * given length. Applies to what the user READS — the section, discipline and
 * project rollups. Page summaries stay at the standard size because every
 * later run reuses them.
 *
 * MIRRORED as DETAIL_LEVELS in workers/src/summarize.py, which writes the
 * summaries; test_summarize reads this block and fails on a drift, because
 * the dialog would otherwise price and promise a size the worker never writes.
 */
export const SUMMARY_DETAILS = {
  brief: { label: "Brief", points: 5, overview: "1-2 sentence" },
  standard: { label: "Standard", points: 8, overview: "1-3 sentence" },
  detailed: { label: "Detailed", points: 15, overview: "3-5 sentence" },
  full: { label: "Full", points: 25, overview: "4-6 sentence" },
} as const;
export type SummaryDetail = keyof typeof SUMMARY_DETAILS;
export const SUMMARY_DETAIL_KEYS = Object.keys(SUMMARY_DETAILS) as SummaryDetail[];

/** Scan a project's drawings for RFI-worthy gaps. The API creates the
 * rfi_scans row first and passes its id, so the worker reports into a row the
 * UI is already polling rather than inventing one. */
export interface RfiScanJob {
  projectId: string;
  scanId: string;
}

/** Run one targeted RFI review. Everything else — target, checks, the
 * approved scope, thinking — lives on the rfi_review_runs row, so a retry
 * reads the same immutable plan the user approved. */
export interface RfiReviewJob {
  runId: string;
}

/** Render one marked-up RFI package (cover form + drawing sheets with
 * clouds). What goes in it lives on the rfi_packages row. */
export interface RfiPackageJob {
  packageId: string;
}

/** One step of a full AI scan. `plan` reads every page (the catalogue), builds
 * the sheet pairs and their matching tiles and prices them; `run` sends the
 * approved tiles to the model. Everything else lives on the rfi_full_scans
 * row, so a retry or a resume reads the same approved plan. */
export interface RfiFullScanJob {
  scanId: string;
  mode: RfiFullScanMode;
}

export type RfiFullScanMode = "plan" | "run";

/**
 * The wire shape of each job, as data — because the Python worker parses these
 * payloads and TypeScript interfaces do not survive to runtime.
 * `workers/src/generated.py` is emitted from this.
 *
 * `jobFields<T>()` makes drift a COMPILE error rather than a production one: it
 * rejects a name that is not a key of the interface (catching a rename or a
 * deletion), and its return type collapses to `never` if any key of the
 * interface is missing from the list (catching a field added on the TypeScript
 * side that the worker would then silently never read).
 */
/**
 * `unknown` (harmless) when F covers every key of T, otherwise a shape a plain
 * array literal cannot satisfy — so the error names the field that was left
 * out. It has to constrain the ARGUMENT: as a return type the resulting
 * `never` is assigned to nothing and TypeScript stays quiet.
 */
type Complete<F extends readonly string[], T> = [
  Exclude<keyof T & string, F[number]>,
] extends [never]
  ? unknown
  : { __missingFromJobFields: Exclude<keyof T & string, F[number]> };

function jobFields<T>() {
  return <F extends readonly (keyof T & string)[]>(
    fields: F & Complete<F, T>,
    optional: readonly F[number][] = [],
  ): { fields: readonly string[]; optional: readonly string[] } => ({
    fields,
    optional,
  });
}

export const JOB_FIELDS = {
  processDocument: jobFields<ProcessDocumentJob>()([
    "projectId",
    "documentId",
    "spacesKey",
  ]),
  scrapeRegion: jobFields<ScrapeRegionJob>()(
    ["projectId", "regionVersion", "documentId"],
    ["documentId"],
  ),
  summarizePortion: jobFields<SummarizePortionJob>()(
    ["projectId", "portionId", "requestedById", "detail"],
    ["requestedById", "detail"],
  ),
  summarizeProject: jobFields<SummarizeProjectJob>()(["projectId", "detail"], ["detail"]),
  rfiScan: jobFields<RfiScanJob>()(["projectId", "scanId"]),
  rfiReview: jobFields<RfiReviewJob>()(["runId"]),
  rfiPackage: jobFields<RfiPackageJob>()(["packageId"]),
  rfiFullScan: jobFields<RfiFullScanJob>()(["scanId", "mode"]),
} as const;

/** Field types the generator needs to emit a correct Python cast. */
export const JOB_FIELD_TYPES: Record<string, "str" | "int"> = {
  regionVersion: "int",
};

// --- Summaries (FR-10..13) ---

/** One statement of a summary; chunkIds are its FR-13 sources and page is the
 * combined page to jump to (derived from the first cited chunk). */
export interface SummaryItem {
  text: string;
  chunkIds: string[];
  page: number;
}

export interface SummaryContent {
  overview: string;
  items: SummaryItem[];
  /** Set on the project rollup when a portion underneath it changed after this
   * summary was written — the text is kept, the UI flags it. */
  stale?: boolean;
  /** page level only */
  documentId?: string;
  pageNumber?: number;
  combinedPage?: number;
  /** section level only */
  startPage?: number;
  endPage?: number;
  /** Rollups: the size this summary was written at (SUMMARY_DETAILS). Absent
   * on summaries written before sizes existed, which were all "standard". */
  detail?: SummaryDetail;
}

export interface SummaryDto {
  id: string;
  projectId: string;
  portionId: string | null;
  level: SummaryLevel;
  summary: SummaryContent;
  sources: string[];
}

/**
 * What a summary run will cost, shown in the confirmation dialog before the
 * user spends anything. Call counts come from stored data; `outputTokens` is a
 * calibrated estimate, so treat the total as approximate.
 */
export interface SummaryEstimateDto {
  /** Portion estimates only. */
  portionName?: string;
  pages?: number;
  pagesToSummarize?: number;
  /** Pages whose summary already exists and will be reused for free. */
  reusedPageSummaries?: number;
  /** Project rollup only: how many discipline summaries feed it. */
  portionsUsed?: number;
  /** The model that will actually run — follows SUMMARY_PROVIDER. */
  model: string;
  /** The size this estimate was priced at. */
  detail: SummaryDetail;
  /** SUMMARY_THINKING on the worker's side of the env, or null for the global
   * default. Reasoning tokens bill as output and are NOT in the estimate. */
  thinking: string | null;
  /** True when the page tier goes through a batch, billing it at half price. */
  batched: boolean;
  pageCalls: number;
  sectionCalls: number;
  portionCalls: number;
  totalCalls: number;
  inputTokens: number;
  outputTokens: number;
  costUsd: number;
}

export interface TokenTotals {
  inputTokens: number;
  outputTokens: number;
  cacheReadTokens: number;
  cacheWriteTokens: number;
  totalTokens: number;
  costUsd: number;
}

/** Stage that produced the tokens — matches the UsageKind enum in
 * apps/api/prisma/schema.prisma. This copy had drifted: "rerank" has been a
 * value of that enum for as long as rerank.ts has recorded one, and its
 * absence here meant reranker spend reached the dashboard with no label to
 * render it under. */
export type UsageKind =
  | "chat"
  | "summary"
  | "classification"
  | "embedding"
  | "rerank"
  | "vlm"
  | "rfi";

export interface DashboardProjectRow {
  id: string;
  name: string;
  description: string | null;
  createdAt: string;
  documents: number;
  pages: number;
  status: "empty" | "processing" | "completed" | "failed";
  tokens: TokenTotals;
}

export interface DashboardDto {
  /** Length of the `activity` window, echoed back from the ?days= query. */
  activityDays: number;
  totals: {
    projects: number;
    documents: number;
    pages: number;
    chunks: number;
    summaries: number;
    chatMessages: number;
  };
  tokens: TokenTotals;
  tokensByKind: Partial<Record<UsageKind, TokenTotals>>;
  tokensByModel: Record<string, TokenTotals>;
  documentStatus: Record<string, number>;
  disciplines: { discipline: string; pages: number }[];
  projects: DashboardProjectRow[];
  activity: { date: string; totalTokens: number; costUsd: number }[];
  recentProjects: DashboardProjectRow[];
}

export interface SupportTicketDto {
  id: string;
  subject: string;
  message: string;
  name: string;
  email: string;
  createdAt: string;
}

/** Diagnosis for "processing finished but there is no summary". */
export interface SummaryStatusDto {
  summaries: Record<SummaryLevel, number>;
  portions: number;
  pagesWithChunks: number;
  documents: Record<string, number>;
  hint: string;
}

// --- RFIs ---

/**
 * An RFI's lifecycle. Mirrored from the `RfiStatus` enum in schema.prisma, and
 * `rfi.test.ts` reads that file to fail on a drift.
 *
 * The mirror is checked rather than trusted because this repo has already paid
 * for the unchecked version: `rerank` lived in the `UsageKind` enum and was
 * missing from its union here, so reranker spend reached the dashboard with no
 * label to render it under, silently, for as long as the feature existed.
 *
 * `voided` and not the industry's "void": the word is a TypeScript keyword, and
 * an RFI withdrawn after issue still keeps its number so the gap in the log
 * stays explainable.
 */
export type RfiStatus = "draft" | "open" | "answered" | "closed" | "voided";

export type RfiPriority = "low" | "normal" | "high" | "critical";

export const RFI_STATUSES: RfiStatus[] = ["draft", "open", "answered", "closed", "voided"];
export const RFI_PRIORITIES: RfiPriority[] = ["low", "normal", "high", "critical"];

/**
 * Audit vocabulary for `rfi_events.kind`, which is a TEXT column rather than a
 * Postgres enum. That is the opposite of the choice made for RfiStatus, and
 * deliberately: a status is a closed set that the API, this union and the UI
 * all branch on, while event kinds GROW with every phase that touches an RFI
 * and nothing branches on them. An enum would mean a migration per phase for a
 * column that is only ever read back as a list.
 */
export const RFI_EVENT_KINDS = [
  "created",
  "updated",
  "status_changed",
  "answered",
  "reopened",
  "location_added",
  "location_removed",
  "exported",
] as const;
export type RfiEventKind = (typeof RFI_EVENT_KINDS)[number];

/**
 * Where an RFI was asked, pinned to (documentId, pageNumber, bbox) and never
 * to a chunkId — chunk uuids are re-minted on every ingest.
 *
 * `sheetNumber` and `combinedPageNumber` are snapshots taken when the pin was
 * made, not joins: they are what the Excel export prints, and what survives
 * the pinned document being deleted.
 */
export interface RfiLocationDto {
  id: string;
  documentId: string | null;
  filename: string | null;
  pageNumber: number;
  combinedPageNumber: number | null;
  bbox: BBox | null;
  sheetNumber: string | null;
  /** FR-4: the pinned sheet has a newer revision. A person confirms the re-pin;
   * the geometry may have moved, and that move may be what the RFI is about. */
  drawingRevised: boolean;
  supersededById: string | null;
  createdAt: string;
}

export interface RfiEventDto {
  id: string;
  kind: string;
  detail: unknown;
  actorId: string | null;
  actorName: string | null;
  createdAt: string;
}

export interface RfiDto {
  id: string;
  projectId: string;
  /** Per-project, monotonic, never reused — it is quoted in correspondence. */
  number: number;
  subject: string;
  question: string;
  status: RfiStatus;
  priority: RfiPriority;
  discipline: string | null;
  dueAt: string | null;
  createdById: string | null;
  createdByName: string | null;
  assignedToId: string | null;
  assignedToName: string | null;
  /** "manual" or "generated" — see RfiCandidateDto. */
  source: string;
  /** For a generated RFI, the check that found it (RFI_CHECK_LABELS). */
  checkType: string | null;
  /** Human-authored, always. No model writes here. */
  answer: string | null;
  answeredById: string | null;
  answeredByName: string | null;
  answeredAt: string | null;
  closedAt: string | null;
  createdAt: string;
  updatedAt: string;
  locations: RfiLocationDto[];
  /** Only on the detail read; the list endpoint leaves it out. */
  events?: RfiEventDto[];
}

// --- Generated RFIs ---

/** Mirrors the `RfiScanStatus` enum; rfi.test.ts fails on a drift. */
export type RfiScanStatus = "queued" | "running" | "completed" | "failed";
export const RFI_SCAN_STATUSES: RfiScanStatus[] = ["queued", "running", "completed", "failed"];

/** Mirrors `RfiCandidateStatus`. A candidate has no number until accepted. */
export type RfiCandidateStatus = "pending" | "accepted" | "dismissed";
export const RFI_CANDIDATE_STATUSES: RfiCandidateStatus[] = ["pending", "accepted", "dismissed"];

/** Mirrors `RfiConfidence`. Set by which CHECK fired and its guards, never by
 * a model rating itself. */
export type RfiConfidence = "high" | "medium" | "low";
export const RFI_CONFIDENCES: RfiConfidence[] = ["high", "medium", "low"];

/**
 * What each check looks for, in the words the review list shows. The keys are
 * written by workers/src/rfi_checks.py (CHECK_TYPES there), and the worker's
 * test reads this file to fail when the two disagree — a check the UI cannot
 * name would render as its raw key.
 */
export const RFI_CHECK_LABELS = {
  dangling_reference: "Sheet referenced but not in the set",
  unscheduled_mark: "Mark with no row in its schedule",
  // rfi_checks.schedules_never_used: BP1-BP5 scheduled on S0.02, called out on no drawing.
  schedule_not_used: "Schedule whose marks no drawing calls out",
  open_item_note: "Note left open on the drawing (TBD / verify)",
  grid_mismatch: "Grid line named differently between drawings",
  tag_value_conflict: "Same equipment tag, different rating on two drawings",
  illegible_schedule: "Schedule pasted as a picture too coarse to read",
  missing_plan_level: "Level missing from a series of plans",
  // workers/src/element_marks.py: reads the PDF, learns each mark's symbol.
  unmarked_element: "Element drawn with no type mark",
  // workers/src/column_schedule.py: a schedule column with locations and no size.
  unsized_column: "Column in the schedule with no size",
  // workers/src/pier_caps.py: two columns on one pier cap on a foundation plan, no detail called out.
  twin_column_cap: "Pier cap carrying two columns with no detail called out",
  // workers/src/cap_tags.py: a pile cap cut by a "pile cap" section with no cap tag, on a plan that tags caps.
  untagged_pile_cap: "Pile cap drawn with no tag or size",
  // workers/src/detail_map.py: "SEE 24/S4.02" where S4.02 has no detail 24, or where it details something else.
  missing_detail: "Detail reference that leads to no detail, or to the wrong one",
  // workers/src/tag_lengths.py: "DP24B" once where the sheet's other copies say "DP24B-8'".
  tag_missing_length: "Tag printed without its length",
  // workers/src/undefined_tags.py: TA-01 drawn where TA-02, TA-03 ... are named and it is not.
  undefined_tag: "Tag used but never named on the drawings",
  // workers/src/door_tags.py: 105D-4 in the door schedule, tagged on no floor plan.
  door_not_on_plan: "Door in the schedule but not tagged on any plan",
  // workers/src/deferral_loops.py: S200 "SEE ARCH FOR LEDGE ELEVATIONS", A400 "LEDGE - SEE STRUCTURAL FOR ELEVATIONS".
  deferral_loop: "Two drawings each refer to the other for one value",
  // workers/src/pit_depths.py: a sump or elevator pit given one depth by plumbing, another by structural.
  pit_depth_conflict: "Pit given two different depths",
  stair_gap: "Concrete steps with no detail, or risers that do not add up",
  // workers/src/no_detail.py: concrete bollards on Parks A101 and no footing for them on any sheet.
  concrete_item_no_detail: "Concrete item with no detail or size",
  // workers/src/datums.py: 100'-0" = 862.00' on one sheet, 0.00' = 862.00' on another, or no such note at all.
  datum_conflict: "Project elevation not tied to one site elevation",
  // workers/src/sog_thickness.py: an architectural section's slab on grade thickness no structural drawing gives.
  slab_thickness_conflict: "Slab on grade thickness differs from structural",
  // workers/src/two_values.py: one concrete element (strength, pad, insulation) given two values on two sheets.
  element_value_conflict: "Element given two different values",
  // workers/src/level_elevations.py: one named floor level marked at two heights on two sheets.
  level_elevation_conflict: "Level marked at two different elevations",
  // workers/src/footing_tops.py: a footing top printed as high as the slab on the same plan.
  footing_top_at_slab: "Top of footing as high as the slab",
  // workers/src/mark_notes.py: a plan note at a mark giving another length than the mark's own schedule entry.
  mark_note_conflict: "Plan note at a mark differs from its schedule entry",
  // workers/src/footing_sizes.py: W24 (2'-4" in the schedule) tagged at a detail showing a 20" footing.
  footing_size_conflict: "Footing detail sized differently from its schedule mark",
  // workers/src/section_cuts.py: a foundation wall run no section symbol cuts, on a plan that cuts most of its walls.
  wall_without_section: "Foundation wall with no section cut through it",
  // workers/src/wall_materials.py: a CMU-wall section cut through walls drawn like the ones a concrete-wall section cuts.
  wall_material_conflict: "CMU and concrete wall sections on walls drawn alike",
  // workers/src/slab_openings.py: an opening the architect dimensions "OPNG" that the same floor's structural plan does not draw so.
  slab_opening_conflict: "Slab opening missing or another size on the structural plan",
  // workers/src/section_thickness.py
  wall_thickness_conflict: "Wall drawn one thickness on the plan and dimensioned another in its section",
  // workers/src/footing_piles.py
  footing_without_piles: "Loaded column footing drawn with no pile, where the others have them",
  // workers/src/footing_removal.py
  footing_removal_narrow: "Slab removal narrower than the new footing on it",
  // workers/src/slab_recess.py
  slab_recess_not_structural: "Recessed slab the architect labels, not on the foundation plan",
  // workers/src/schedule_blanks.py
  schedule_blank_cell: "Schedule cell left blank where every other row fills it",
  // workers/src/toppings.py
  topping_conflict: "Concrete topping the architect and structural give differently",
  // workers/src/trench_drains.py
  trench_drain_missing: "Trench drain on the plumbing plan only",
  // workers/src/existing_walls.py
  existing_wall_new_footing: "Wall labeled existing with a new footing mark",
  // workers/src/floor_finishes.py
  floor_finish_conflict: "Concrete floor finish differs between plan and schedule",
  // workers/src/parapets.py
  parapet_not_structural: "CMU parapet missing from the structural drawings",
  // workers/src/section_extents.py
  section_extent_unclear: "Two sections cut one wall, with no extent shown",
  // workers/src/wall_tops.py
  wall_top_missing: "Site walls with no top elevation on the grading plan",
  // workers/src/wide_openings.py
  opening_wider_than_lintels: "Brick over glazing wider than any scheduled lintel",
  // workers/src/roof_plans.py
  roof_plan_missing: "Roof deck called out with no roof plan",
  schedule_missing: "Schedule referred to that the set does not have",
  // workers/src/base_plates.py
  base_plate_missing: "Column size missing from the base plate schedule",
  // workers/src/existing_joints.py
  existing_foundation_joint: "New footing meets an existing one with no connection shown",
  // workers/src/pits.py: 7528 AS-003's fire test pit.
  design_delegated_drawn: "Design left to the contractor on a detail that gives it",
  pit_base_missing: "Concrete pit with nothing shown under its slab",
  // workers/src/expansion_joints.py
  expansion_joint_no_floor: "Expansion joint in the walls, not shown in the floor",
  // workers/src/empty_tags.py
  empty_tag: "Tag on a plan with nothing written in it",
  // workers/src/wall_layout.py
  wall_layout_conflict: "Wall on the structural plan missing from the architectural plan",
  // workers/src/wall_places.py
  wall_place_conflict: "Wall dimensioned from one grid line at two distances",
  // workers/src/pier_geometry.py: a round pier a few inches off its grid line, no dimension.
  pier_off_grid: "Pier drawn off its grid line with no dimension",
  // workers/src/pier_geometry.py: a pier tagged with a top above its grade beam's B/GB note.
  pier_above_grade_beam: "Pier top above the bottom of its grade beam",
  // workers/src/pilaster_width.py: a pilaster drawn wider or narrower than its detail's TYPICAL view.
  pilaster_width: "Pilaster drawn a different width from its detail",
  // workers/src/detail_location.py: a detail titled "… AT 8/B.7" where the plan pointing at it has no grid B.7.
  detail_location: "Detail titled at a grid the plan does not have",
  // workers/src/deferred_at_grid.py: a view "… AT 1/A & 7/A" sized only "SEE PLAN"; the plan prints nothing there.
  deferred_at_grid: "Detail says SEE PLAN; plan gives no dimension there",
  // workers/src/schedule_loops.py: a schedule row says SEE PLAN, the plan says SEE SCHEDULE.
  schedule_plan_loop: "Schedule and plan point at each other for a value",
  // Both measured on the sheet pairs the scan lines up (workers/src/geometry_checks.py).
  column_mismatch: "Column drawn differently on two drawings",
  grid_spacing: "Grid lines drawn a different distance apart on two drawings",
} as const;
export type RfiCheckType = keyof typeof RFI_CHECK_LABELS;

/** Where a finding sits on the drawings — page + bbox, like rfi_locations. */
export interface RfiEvidenceDto {
  documentId: string;
  pageNumber: number;
  combinedPageNumber: number | null;
  sheetNumber: string | null;
  bbox: BBox | null;
  /** Informational only: chunk ids are re-minted on every ingest. */
  chunkId: string | null;
  /** The drawing's own words at that spot — what a reviewer checks. */
  quote: string;
  /** "finding" is where the gap is; "context" is what it was checked against
   * (the schedule a mark is missing from). */
  role?: "finding" | "context";
  /** Targeted review only: which evidence item this was (text, gridmarks,
   * description, a whole-page image or a close-up), how far it can be trusted,
   * which named sheet it belongs to, and what the review said it shows. */
  kind?: "text" | "gridmarks" | "description" | "page" | "crop" | "occurrence" | "callout";
  sourceTrust?: "project_text" | "geometry" | "visual" | "model_description";
  side?: string | null;
  observation?: string | null;
  /** C03 only: a column OCCURRENCE measured against the grid. "verified" is
   * off grid with nothing near it that locates it (the finding);
   * "not_verified" could not be settled and is shown for a person to check.
   * Absent on everything else, and absent never means verified. */
  verification?: "verified" | "not_verified";
  occurrence?: RfiColumnOccurrenceDto;
  /** "ocr": the quote was READ off words drawn as shapes on the sheet
   * (workers/src/page_ocr.py), not lifted from the text layer. Absent means
   * the text layer. */
  source?: "ocr";
}

/** One printed occurrence of a column mark and where its body stands
 * against the grid in each direction (workers/src/column_locate.py). The
 * measured offset is for the audit only; it is not a printed dimension. */
export interface RfiColumnOccurrenceDto {
  mark: string;
  occurrence: string;
  crossing: string | null;
  status: "located_by_grid" | "off_grid" | "unknown";
  reason: string;
  sizePrinted: string | null;
  x: RfiOccurrenceAxisDto | null;
  y: RfiOccurrenceAxisDto | null;
  dimensionsNear: string[];
  relation: "centreline";
  bbox: BBox | null;
}

export interface RfiOccurrenceAxisDto {
  direction: "x" | "y";
  line: string | null;
  alsoNamed: string[];
  state: "centred" | "offset" | "face" | "uncertain" | "no_grid";
  measuredOffsetIn: number | null;
}

export interface RfiCandidateDto {
  id: string;
  checkType: string;
  confidence: RfiConfidence;
  subject: string;
  question: string;
  /** "model" when the AI worded it, "template" when the check's own
   * sentence was used (no key, a refused reply, or a reply naming something
   * the evidence does not contain). */
  questionSource: string;
  evidence: RfiEvidenceDto[];
  status: RfiCandidateStatus;
  rfiId: string | null;
  createdAt: string;
  /** Who found it: the deterministic project scan, a targeted review, or a
   * full AI scan. */
  origin: RfiCandidateOrigin;
  /** The targeted review run that found it; null for a scan finding. */
  reviewRunId: string | null;
  /** The full AI scan that found it; null otherwise. */
  fullScanId: string | null;
  /** One sentence: why a targeted review flagged this. Null for scan findings,
   * whose checks explain themselves in the evidence. */
  reasoning: string | null;
  /** Suggested by the targeted review; the accepted RFI still starts at the
   * RFI's own default unless a person changes it. */
  priority: RfiPriority | null;
  /** The OTHER reader agreed (docs/rfi-full-scan.md "Code and AI agree"):
   * `by: "ai"` on a code finding the AI comparison found again on its own,
   * `by: "code"` on an AI finding where the code had measured a wall drawn in
   * two places. Either makes the finding high. Null on a full-scan finding
   * means the AI alone saw it, which is never above medium. */
  corroboration: RfiCorroborationDto | null;
  /** What it is about (a mark, tag or sheet), when its check has one. */
  itemKey?: string | null;
  dismissReason?: string | null;
  dismissNote?: string | null;
}

/**
 * Why a finding was dismissed. Shown on the dismissed card and kept with any
 * rule remembered from it.
 */
export const DISMISS_REASONS = [
  { value: "not_a_problem", label: "Not a problem" },
  { value: "wrong_item", label: "Not what the check thinks it is" },
  { value: "answered", label: "Answered elsewhere in the drawings" },
  { value: "by_others", label: "Covered by others or the specifications" },
  { value: "duplicate", label: "Duplicate of another RFI" },
] as const;
export type DismissReason = (typeof DISMISS_REASONS)[number]["value"];

/** Checks whose item is a MARK, so a dismissal can cover its whole family
 * ("never raise an R mark again": R7 was an insulation R-value). Mirrored in
 * workers/src/dismissals.py; both read fixtures/dismissal-keys.json. */
export const DISMISS_FAMILY_CHECKS: readonly string[] = ["unscheduled_mark", "schedule_plan_loop"];

/** The mark family of an item key (F6.0 -> F, 1PB1 -> PB), or null. */
export function dismissalFamily(checkType: string, key: string | null | undefined): string | null {
  if (!key || !DISMISS_FAMILY_CHECKS.includes(checkType)) return null;
  return /^\d*([A-Z]+)/.exec(key.toUpperCase())?.[1] ?? null;
}

/** One item however it is printed: PC4 on one sheet is PC-4 on the next.
 * Mirrored in workers/src/dismissals.py `same_item`; both read the fixture. */
export function sameDismissalItem(a: string | null | undefined, b: string | null | undefined): boolean {
  const norm = (s: string | null | undefined) => (s ?? "").toUpperCase().replace(/[\s-]/g, "");
  return !!a && norm(a) === norm(b);
}

/** What a person chose when dismissing: why, and whether to remember it for
 * this item or its whole family. */
export interface DismissChoice {
  reason?: DismissReason;
  note?: string;
  remember?: "item" | "family";
}

export function dismissReasonLabel(reason: string | null | undefined): string | null {
  return DISMISS_REASONS.find((r) => r.value === reason)?.label ?? null;
}

export interface DismissalRuleDto {
  id: string;
  checkType: string;
  scope: "item" | "family";
  key: string;
  reason: string;
  note: string | null;
  createdAt: string;
}

export interface RfiCorroborationDto {
  by: "ai" | "code";
  note: string;
  fullScanId?: string;
}

export type RfiCandidateOrigin = "deterministic_scan" | "targeted_review" | "full_scan" | "chat";

export interface RfiScanDto {
  id: string;
  status: RfiScanStatus;
  findings: number;
  modelWorded: number;
  byCheck: Record<string, number> | null;
  /** Checks that did not run, and why — shown, because "found nothing" and
   * "could not look" otherwise read the same. */
  notes: string[];
  /** What the wording step cost — null when it never ran (no new findings,
   * AI wording off, a scan from before this was recorded). */
  usage: RfiScanUsageDto | null;
  /** A "Rescan from scratch" rather than an ordinary scan. */
  fresh: boolean;
  /** What was compared and asked; null = everything (every scan before
   * scoped scans existed). */
  scope: RfiScanScopeDto | null;
  /** The step-2 plan this scan prepared, or null when it prepared none (the
   * AI comparison is off, or the scope asked no question of it). */
  fullScanId: string | null;
  error: string | null;
  /** Ended by a person's Stop (POST /scan/stop), not by a failure. */
  stopped?: boolean;
  /** What the worker is doing now (ocr | grids | checks | pinpoint | wording |
   * saving), 0-100, and a line for people. Null stage = not started yet. */
  stage: string | null;
  progress: number;
  detail: string | null;
  /** The worker's last sign of life; a running scan silent for
   * STALE_SCAN_MS is presumed dead. */
  heartbeatAt: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  createdAt: string;
  /** Where a scan that has not started yet stands in the worker's queue.
   * Null once it has started (or when the queue could not be asked). */
  queue?: RfiScanQueueDto | null;
}

/** A waiting scan's place in line. The worker takes RFI_SCAN_CONCURRENCY
 * scans at a time (default 1, across every project), so "waiting" usually
 * means another scan is still running — which the person cannot see. */
export interface RfiScanQueueDto {
  /** waiting = in line; active = a worker has it (status not written yet);
   * missing = the queue no longer holds it (Redis cleared, job removed). */
  state: "waiting" | "active" | "missing" | "other";
  /** Scans a worker is running right now (any project). */
  running: number;
  /** Scans in line BEFORE this one. */
  ahead: number;
}

/** One scan's wording calls, written by the worker (workers/src/rfi_scan.py
 * WordingUsage.as_json) and priced by the API. */
export interface RfiScanUsageDto {
  provider: string | null;
  model: string | null;
  /** RFI_THINKING as configured; null means the global defaults decided. */
  thinkingSetting: string | null;
  /** What was really sent after any refusal ladder, e.g. "thinking_level=low". */
  thinkingSent: string[];
  /** The model refused thinkingSetting and ran at the nearest one it takes. */
  thinkingAdjusted: boolean;
  calls: number;
  failedCalls: number;
  inputTokens: number;
  /** Includes the thinking — both vendors bill reasoning as output. */
  outputTokens: number;
  /** The reasoning share of outputTokens; null where the provider does not
   * report it separately (Anthropic). */
  thinkingTokens: number | null;
  cacheReadTokens: number;
  cacheWriteTokens: number;
  /** Estimated from the model's published rate (apps/api/src/usage.ts). */
  costUsd: number | null;
}

/** Everything the project has spent on RFI wording, from usage_events. */
export interface RfiUsageTotalsDto {
  calls: number;
  inputTokens: number;
  outputTokens: number;
  cacheReadTokens: number;
  cacheWriteTokens: number;
  costUsd: number;
  byModel: { model: string; calls: number; inputTokens: number; outputTokens: number; costUsd: number }[];
}

// --- Targeted RFI review (docs/rfi-targeted-review.md) ---

/**
 * The review catalogue: the 16 ORIGINAL questions plus O01 (openings), added
 * at the user's request after the UT Law RFIs 005 and 006 asked about openings
 * and no original question did (fixtures/rfi-original-questions.json holds the
 * verbatim golden copy and marks O01 as added; tests on both sides of the
 * process boundary fail when this drifts from it). These are REVIEW
 * OBJECTIVES, not sixteen instructions to manufacture RFIs: a review inventories
 * what each asks for and proposes a candidate only for a supported conflict or
 * an unresolved construction-critical gap.
 *
 * As DATA — the API routes and prices it, the worker writes it into prompts,
 * the UI names it. The Python copy is GENERATED into workers/src/generated.py
 * (the worker image does not ship packages/), and RFI_REVIEW_CATALOGUE_VERSION
 * is stored on every run so a result can be read against the catalogue that
 * produced it.
 *
 *   requiredObservations  the fields discovery must report per instance
 *   query                 what the planner hands hybrid retrieval (the model
 *                         never writes a retrieval query)
 *   applicability         `always` checks run on every auto plan; the others
 *                         when a keyword of theirs appears in the target
 *   comparisonRules       what counts as the SAME thing across two sources
 *   candidateRules        when a difference is an RFI and when it is not
 *   deterministic         an exact check (no model) deciding the same question:
 *                         G01 the scan's grid comparison, C01 the column overlay
 *   geometryAids          exact measurements handed to the model as evidence
 *                         (never as findings): C03's column-to-grid offsets
 *   views                 the sheet kinds (SHEET_KINDS) besides plans that carry
 *                         this question's answer: the planner loads one of each
 *                         the review would otherwise lack, or records an evidence
 *                         gap naming it — a pile question with no schedule in view
 *                         is "insufficient evidence", never "no issue"
 */
export const RFI_REVIEW_CATALOGUE_VERSION = "2026-10-14.2";

export const RFI_REVIEW_CHECKS = [
  {
    id: "G01",
    sourceSection: "General",
    sourceQuestionNumber: 1,
    originalQuestion:
      "what are the Grid to Grid Dimensions, compare the grids with architecture if there is any mismatch isolate and highlight",
    label: "Grid names and grid-to-grid dimensions",
    requiredObservations: ["grid label", "grid pair", "dimension between the pair", "units", "level/view", "which end of the line"],
    query: "grid line grid dimension spacing",
    applicability: { always: true, keywords: [] },
    comparisonRules:
      "Compare architectural and structural grids for the SAME area and level. Resolve renamed or jogged grids, orientation and explicit offsets before calling a mismatch.",
    candidateRules:
      "A candidate needs the same grid pair dimensioned differently, or one grid line named differently, on two localized sources.",
    deterministic: "grid_mismatch",
    geometryAids: [],
    views: [],
  },
  {
    id: "G02",
    sourceSection: "General",
    sourceQuestionNumber: 2,
    originalQuestion:
      "Find all the Level and there elevation from the drawings set, compare the Levels with architecture if there is any mismatch isolate and highlight",
    label: "Levels and their elevations",
    requiredObservations: ["level name", "elevation", "units", "vertical datum", "source view"],
    query: "level elevation datum T.O.S. top of slab finish floor",
    applicability: { always: true, keywords: [] },
    comparisonRules:
      "Normalize level aliases (LEVEL 5 / L5 / 5TH FLOOR) and datums before comparing. Structural top of slab and architectural finish floor differ by design; compare like with like.",
    candidateRules: "A candidate needs one level given two different elevations on the same datum by two localized sources.",
    deterministic: null,
    geometryAids: [],
    views: ["section"],
  },
  {
    id: "F01",
    sourceSection: "Foundations",
    sourceQuestionNumber: 1,
    originalQuestion:
      "What are all the isolated footing types in the floor plans and foundation schedules, location sizes, and elevation.",
    label: "Isolated footings",
    requiredObservations: ["footing mark/type", "instance location from grids", "size", "elevation", "schedule row"],
    query: "isolated footing spread footing schedule F1 size elevation",
    applicability: { always: false, keywords: ["FOOTING", "FOUNDATION", "FTG", "SPREAD"] },
    comparisonRules:
      "Match plan instances to schedule rows by mark. A size given by type in the schedule is not missing from the instance.",
    candidateRules:
      "A candidate needs a mark with no schedule row, a schedule size contradicted elsewhere, or an instance with no locating information after plans, schedules and details were searched.",
    deterministic: null,
    geometryAids: [],
    views: ["schedule"],
  },
  {
    id: "F02",
    sourceSection: "Foundations",
    sourceQuestionNumber: 2,
    originalQuestion:
      "What are all the Wall footing in the floor plans and foundation schedule, also find there size location and elevation from grids.",
    label: "Wall footings",
    requiredObservations: ["wall footing mark/type", "segment extent", "size", "location from grids", "elevation", "reference face or centerline"],
    query: "wall footing continuous footing strip footing schedule size elevation",
    applicability: { always: false, keywords: ["WALL FOOTING", "CONTINUOUS FOOTING", "STRIP FOOTING", "WF", "FOUNDATION"] },
    comparisonRules: "Match segments and extents; compare only the same reference (face vs centerline).",
    candidateRules: "A candidate needs a segment whose size, location or elevation conflicts between sources, or cannot be located after the relevant sections were searched.",
    deterministic: null,
    geometryAids: [],
    views: ["schedule"],
  },
  {
    id: "F03",
    sourceSection: "Foundations",
    sourceQuestionNumber: 3,
    originalQuestion: "what are all the Mat foundation in floor plans and foundation schedules.",
    label: "Mat foundations",
    requiredObservations: ["mat mark", "presence on plan", "schedule row", "stated extents, thickness and elevation where given"],
    query: "mat foundation mat slab raft schedule thickness",
    applicability: { always: false, keywords: ["MAT", "RAFT", "FOUNDATION"] },
    comparisonRules: "Reconcile presence and identity between plans and schedules. Extents and thickness are supporting attributes, not mandatory fields.",
    candidateRules: "A candidate needs a mat on one source that the other contradicts or omits.",
    deterministic: null,
    geometryAids: [],
    views: ["schedule"],
  },
  {
    id: "F04",
    sourceSection: "Foundations",
    sourceQuestionNumber: 4,
    originalQuestion: "Are there any piles in the floor plans, if so what are the size and location.",
    label: "Piles",
    requiredObservations: ["pile presence", "pile mark/type", "size", "location from grids", "pile cap it belongs to"],
    query: "pile pile cap pile schedule diameter capacity location",
    applicability: { always: false, keywords: ["PILE", "PC", "CAISSON", "PIER", "FOUNDATION"] },
    comparisonRules: "Distinguish individual piles from pile caps. Match pile types to their legend or schedule.",
    candidateRules: "A candidate needs a pile or pile cap whose size or location conflicts between sources, or cannot be located.",
    deterministic: null,
    geometryAids: [],
    views: ["schedule"],
  },
  {
    id: "FL01",
    sourceSection: "Floor",
    sourceQuestionNumber: 1,
    originalQuestion: "What are the floor edges location from Grids",
    label: "Floor edge locations",
    requiredObservations: ["edge segment", "reference grid", "offset", "face/edge convention"],
    query: "slab edge floor edge dimension from grid edge of slab",
    applicability: { always: false, keywords: ["SLAB", "FLOOR", "EDGE", "PLAN", "LEVEL"] },
    comparisonRules: "Compare the same edge on corresponding architectural and structural plans; account for intentional setbacks.",
    candidateRules: "A candidate needs one edge located differently by two sources, or an edge with no locating dimension after enlarged plans and details were searched.",
    deterministic: null,
    geometryAids: [],
    views: [],
  },
  {
    id: "FL02",
    sourceSection: "Floor",
    sourceQuestionNumber: 2,
    originalQuestion: "What are the Floor top Elevation and Thickness",
    label: "Floor top elevation and thickness",
    requiredObservations: ["slab zone", "top elevation", "thickness", "units", "datum"],
    query: "slab thickness top of slab elevation T.O.S. floor elevation",
    applicability: { always: false, keywords: ["SLAB", "FLOOR", "T.O.S", "TOS", "LEVEL", "PLAN"] },
    comparisonRules: "Distinguish structural top of slab from finish floor, and local thickening from the typical thickness.",
    candidateRules: "A candidate needs one zone given two different elevations or thicknesses by two sources on the same datum.",
    deterministic: null,
    geometryAids: [],
    views: ["section"],
  },
  {
    id: "FL03",
    sourceSection: "Floor",
    sourceQuestionNumber: 3,
    originalQuestion: "are there any stepping in floor, if yes what are the location and elevation different at stepping",
    label: "Floor steps",
    requiredObservations: ["step location/extent", "elevation each side", "difference (derived, with its operands)"],
    query: "slab step depression drop elevation change recess",
    applicability: { always: false, keywords: ["STEP", "DEPRESS", "RECESS", "DROP", "SLAB", "FLOOR"] },
    comparisonRules: "A documented step is an inventory item, not an RFI. Compare the step on plan with its section.",
    candidateRules: "A candidate needs a step whose elevations disagree between plan and section, or a step with no elevations anywhere searched.",
    deterministic: null,
    geometryAids: [],
    views: ["section"],
  },
  {
    id: "FL04",
    sourceSection: "Floor",
    sourceQuestionNumber: 4,
    originalQuestion: "are there any slop on the floor, if yes what is the sloping direction span and sloping percentage",
    label: "Floor slopes",
    requiredObservations: ["sloped zone", "direction", "horizontal run", "rise or slope as printed", "percentage (derived only when rise and run are both supported)"],
    query: "slope slope to drain per foot ramp spot elevation",
    applicability: { always: false, keywords: ["SLOPE", "RAMP", "DRAIN", "PER FT", "%"] },
    comparisonRules: "Convert ratio to percent only with a known convention: 100 x rise / horizontal run, marked derived.",
    candidateRules: "A candidate needs a slope whose direction, run or rate conflicts between sources, or a sloped zone with no rate anywhere searched.",
    deterministic: null,
    geometryAids: [],
    views: ["section"],
  },
  {
    id: "C01",
    sourceSection: "Columns & Shear walls",
    sourceQuestionNumber: 1,
    originalQuestion:
      "Find all the columns in the floor plans and columns schedule, find sizes, location from Grids and base and top elevation of all the columns.",
    label: "Columns: size, location, base and top",
    requiredObservations: ["column mark", "instance location from grids", "size", "base elevation", "top elevation", "schedule row"],
    query: "column schedule column size mark location grid base top elevation",
    applicability: { always: false, keywords: ["COLUMN", "COL", "C-", "PLAN", "FRAMING"] },
    comparisonRules: "Match instances by mark AND level. Size changes up the building and transfers are not conflicts.",
    candidateRules: "A candidate needs a column shown at a different place or size on two sources for the same level, or with no base/top elevation after the schedule and sections were searched.",
    deterministic: "column_mismatch",
    geometryAids: [],
    views: ["schedule"],
  },
  {
    id: "C02",
    sourceSection: "Columns & Shear walls",
    sourceQuestionNumber: 2,
    originalQuestion:
      "Find all the shear Wall or Core wall in the floor plan, find sizes, location from Grids and base and top elevation of all the Core Walls.",
    label: "Shear and core walls",
    requiredObservations: ["wall mark", "thickness", "location from grids (face or centerline)", "base elevation", "top elevation"],
    query: "core wall shear wall location grid thickness wall schedule",
    applicability: { always: false, keywords: ["CORE", "SHEAR WALL", "SHEARWALL", "SW-", "WALL"] },
    comparisonRules: "Localize wall faces or centerlines consistently and compare corresponding views of the same level.",
    candidateRules: "A candidate needs a wall at a different place or thickness on two sources, or with no locating dimension after sections were searched.",
    deterministic: null,
    geometryAids: [],
    views: ["schedule"],
  },
  {
    id: "C03",
    sourceSection: "Columns & Shear walls",
    sourceQuestionNumber: 3,
    originalQuestion:
      "if any column is centered to grid, most probably it is not dimensioned from grid, but if any column is off from the grids and not dimensioned from grid isolate and highlight.",
    label: "Off-grid columns without a locating dimension",
    requiredObservations: ["column mark", "centred on the grid crossing or not", "governing locating dimension if off grid", "where that dimension is"],
    query: "column offset from grid dimension column location enlarged plan",
    applicability: { always: false, keywords: ["COLUMN", "COL", "C-", "PLAN", "FRAMING"] },
    comparisonRules:
      "A centred column needs no offset dimension. An off-grid column is located only by a printed dimension, note, enlarged detail or schedule — never by a measurement of the drawing.",
    candidateRules:
      "A candidate needs an off-grid column with no locating dimension after dimension chains, notes, enlarged details and schedules were searched. Unreadable is insufficient evidence, not a candidate.",
    deterministic: null,
    geometryAids: ["column_grid_offsets"],
    views: [],
  },
  {
    id: "B01",
    sourceSection: "Beams",
    sourceQuestionNumber: 1,
    originalQuestion: "what is the start and end of the beams with reference to grids",
    label: "Beam start and end",
    requiredObservations: ["beam mark", "start location from grids", "end location from grids", "endpoint convention (support, face or centerline)"],
    query: "beam framing plan beam span support grid",
    applicability: { always: false, keywords: ["BEAM", "FRAMING", "GIRDER", "JOIST", "B-"] },
    comparisonRules: "Compare only equivalent endpoint references (support vs face vs centerline).",
    candidateRules: "A candidate needs a beam whose ends are located differently by two sources, or cannot be located after framing details were searched.",
    deterministic: null,
    geometryAids: [],
    views: [],
  },
  {
    id: "B02",
    sourceSection: "Beams",
    sourceQuestionNumber: 2,
    originalQuestion: "what is the size of the beam.",
    label: "Beam size",
    requiredObservations: ["beam mark/type", "size or section", "units"],
    query: "beam schedule beam size section W shape depth",
    applicability: { always: false, keywords: ["BEAM", "FRAMING", "GIRDER", "JOIST", "B-"] },
    comparisonRules: "Reconcile framing tags, schedules and sections, including legitimate variation along one member.",
    candidateRules: "A candidate needs one beam given two sizes by two sources, or a tagged beam with no size anywhere searched.",
    deterministic: null,
    geometryAids: [],
    views: ["schedule"],
  },
  {
    id: "B03",
    sourceSection: "Beams",
    sourceQuestionNumber: 3,
    originalQuestion: "what is the elevation of the beams.",
    label: "Beam elevation",
    requiredObservations: ["beam mark", "elevation", "datum", "reference surface (top, bottom or centerline)"],
    query: "beam elevation top of beam T.O.B. bottom of beam soffit",
    applicability: { always: false, keywords: ["BEAM", "FRAMING", "GIRDER", "T.O.B", "TOB"] },
    comparisonRules: "Distinguish top, bottom and centerline; account for documented slopes and steps.",
    candidateRules: "A candidate needs one beam at two elevations on the same reference by two sources, or no elevation anywhere searched.",
    deterministic: null,
    geometryAids: [],
    views: ["section"],
  },
  {
    id: "O01",
    sourceSection: "Openings",
    sourceQuestionNumber: 1,
    originalQuestion:
      "Find all the openings in the floors and walls (slab openings, shafts, shear wall openings), find their sizes, location from Grids and sill height, if any opening is not dimensioned isolate and highlight.",
    label: "Floor and wall openings",
    requiredObservations: ["opening (floor/slab or wall, and its mark if any)", "size", "location from grids or a wall end", "sill height for a wall opening", "the view that shows it"],
    query: "opening slab opening floor opening shaft penetration wall opening sill height dimension",
    applicability: { always: false, keywords: ["OPENING", "OPENINGS", "SHAFT", "PENETRATION", "SLEEVE", "SILL"] },
    comparisonRules:
      "Compare the same opening on corresponding architectural and structural plans or elevations of one level. An opening only one discipline draws (a duct or pipe sleeve) is not a conflict by itself.",
    candidateRules:
      "A candidate needs one opening sized or located differently by two sources, or an opening drawn with no size, no locating dimension, or (in a wall) no sill height after plans, elevations and details were searched. Unreadable is insufficient evidence, not a candidate.",
    deterministic: null,
    geometryAids: [],
    views: ["elevation"],
  },
] as const;
export type RfiReviewCheckId = (typeof RFI_REVIEW_CHECKS)[number]["id"];
export const RFI_REVIEW_CHECK_IDS = RFI_REVIEW_CHECKS.map((c) => c.id) as RfiReviewCheckId[];

/**
 * How much one review may look at and spend. CAPS, not quotas: fewer
 * relevant sources beat a quota filled with weak ones. Read by the API planner
 * (scope and estimate) and the worker (crops, batches, token ceiling) from the
 * same generated values, so an estimate cannot price a scope the worker then
 * does not build.
 *
 *   hitsPerQuery     retrieval hits per check query
 *   referencePages   sheets a target REFERENCES that are pulled in before ranking
 *   pairWindows      the SAME area cut from two sheets that line up (two images each)
 *   maxBatches       discovery calls at most; evidence beyond them is OMITTED, visibly
 *   maxTotalTokens   input + output across every call of the run; reaching it stops
 *                    the run as `partial`
 */
export const RFI_REVIEW_DEPTHS = {
  quick: {
    label: "Quick", chunks: 24, visualPages: 4, cropsPerPage: 2, pairWindows: 2,
    hitsPerQuery: 12, referencePages: 2, maxBatches: 1, maxTotalTokens: 200_000,
  },
  standard: {
    label: "Standard", chunks: 48, visualPages: 8, cropsPerPage: 3, pairWindows: 4,
    hitsPerQuery: 24, referencePages: 4, maxBatches: 2, maxTotalTokens: 500_000,
  },
  deep: {
    label: "Deep", chunks: 96, visualPages: 14, cropsPerPage: 4, pairWindows: 6,
    hitsPerQuery: 36, referencePages: 8, maxBatches: 4, maxTotalTokens: 1_200_000,
  },
} as const;
export type RfiReviewDepth = keyof typeof RFI_REVIEW_DEPTHS;
export const RFI_REVIEW_DEPTH_KEYS = Object.keys(RFI_REVIEW_DEPTHS) as RfiReviewDepth[];

/** Bounds on the per-call input limit a person may set. */
export const RFI_REVIEW_INPUT_LIMITS = { min: 20_000, max: 400_000, default: 120_000 } as const;
/** Bounds on a numeric thinking ceiling, where the model takes one. */
export const RFI_REVIEW_THINKING_LIMITS = { min: 1_024, max: 32_000 } as const;

/** Thinking effort a person may pick — the RFI_THINKING vocabulary. */
export const RFI_REVIEW_THINKING = ["low", "medium", "high"] as const;
export type RfiReviewThinking = (typeof RFI_REVIEW_THINKING)[number];

export type RfiReviewProvider = "claude" | "gemini";

/**
 * A project's RFI settings (projects.rfiSettings), edited in its Settings tab
 * and read by the RFIs tab, which no longer carries these controls. A null
 * model means the server's default; a null budget means the plan's own
 * estimate plus a margin. The API refuses anything a run would refuse.
 */
export interface RfiProjectSettings {
  review: {
    provider: RfiReviewProvider | null;
    model: string | null;
    depth: RfiReviewDepth;
    thinking: RfiReviewThinking;
    maxInputTokens: number | null;
    maxThinkingTokens: number | null;
    /** Send each call through the provider's batch API: half price, slower. */
    useBatch: boolean;
  };
  fullScan: { provider: RfiReviewProvider | null; model: string | null; useBatch: boolean; budgetUsd: number | null };
  /** What this contractor does not build: no question about it is offered or asked, and no RFI about it is raised. */
  scope: { outOfScope: string[] };
}
/** Both RFI runs default to Claude Sonnet 5.5 (owner's choice, Nov 2026), whatever the server's env picks. */
export const RFI_DEFAULT_MODEL = { provider: "claude", model: "claude-sonnet-5-5" } as const;
export const RFI_SETTINGS_DEFAULTS: RfiProjectSettings = {
  review: { ...RFI_DEFAULT_MODEL, depth: "standard", thinking: "medium", maxInputTokens: null, maxThinkingTokens: null, useBatch: true },
  fullScan: { ...RFI_DEFAULT_MODEL, useBatch: true, budgetUsd: null },
  // The client's scope (Nov 2026): rebar detailing is by others, and interior casework is not concrete work.
  scope: { outOfScope: ["rebar", "interiors"] },
};
/** Stored settings over the defaults — a row saved before a field existed still reads whole. A model
 * saved as "Server default" is stored as null and stays so; only an unsaved one gets the default. */
export function rfiSettingsOf(
  stored:
    | { review?: Partial<RfiProjectSettings["review"]>; fullScan?: Partial<RfiProjectSettings["fullScan"]>; scope?: Partial<RfiProjectSettings["scope"]> }
    | null
    | undefined,
): RfiProjectSettings {
  return {
    review: { ...RFI_SETTINGS_DEFAULTS.review, ...stored?.review },
    fullScan: { ...RFI_SETTINGS_DEFAULTS.fullScan, ...stored?.fullScan },
    scope: { ...RFI_SETTINGS_DEFAULTS.scope, ...stored?.scope },
  };
}

/**
 * Work a contractor may hold outside its scope (Settings → Project scope). A
 * library question is out when the client's own CATEGORY or ELEMENT says so
 * (the workbook files 66 questions under "Reinforcement"); a question of the
 * project's own and a finding's subject by `pattern` — "reinforcing" and
 * "reinforcement", never "reinforced", since a reinforced concrete wall's
 * thickness is in scope. Copied to workers/src/generated.py by codegen: the
 * worker drops a finding whose subject matches.
 */
export interface RfiScopeTopic {
  id: string;
  label: string;
  hint: string;
  categories: string[];
  elements: string[];
  pattern: string;
  /** Sheets that are wholly this work, by TITLE (pages.sheetTitle): a code finding touching one, or an AI
   * problem citing only such sheets, is not raised. "" for none. */
  sheets: string;
  /** The same by the STORED title alone: words that are also a heading on sheets of other work
   * ("FINISH LEGEND" on a door schedule or a floor plan), so never looked for in what a sheet prints. */
  titles?: string;
}
export const RFI_SCOPE_TOPICS: RfiScopeTopic[] = [
  {
    id: "rebar",
    label: "Rebar detailing",
    hint: "bar sizes and spacing, laps and splices, stirrups and ties, dowels, hooks, clear cover",
    categories: ["Reinforcement"],
    elements: ["CE-01-05", "CE-12-03"],
    pattern:
      "\\b(?:re-?bars?|reinforcing|reinforcement|stirrups?|hoops|tie spacing|ties and spacing|bar (?:sizes?|spacing|callouts?|lengths?)|(?:top|bottom|side|trim|dowel|starter|vertical|horizontal) bars?|lap (?:splices?|lengths?)|development lengths?|dowels?|dowell?ed|standard hooks?|clear cover)\\b",
    sheets: "",
  },
  {
    // The client's Victaulic test: A1.5's elevation tags 1A/1B pointed at A5.1, interior casework
    // elevations, and two RFIs a concrete contractor would never send were raised.
    id: "interiors",
    label: "Interior finishes, casework and millwork",
    hint: "interior elevations, cabinets and countertops, finish, furniture and signage plans",
    categories: [],
    elements: [],
    pattern: "\\b(?:casework|millwork|cabinets?|countertops?)\\b",
    sheets:
      // Narrow on purpose: a finish schedule shares a sheet with the rated assembly matrix (slab fire ratings), and
      // interior details can carry a shower's slab recess. Only sheets that are wholly casework are matched.
      // CASEWORK / MILLWORK / SIGNAGE only beside a sheet noun: alone they are a keynote or legend item ("35 BUILDING SIGNAGE").
      "\\b(?:INTERIOR ELEVATIONS?|FINISH (?:FLOOR )?PLANS?|FURNITURE (?:(?:&|AND) EQUIPMENT )?(?:PLANS?|LAYOUTS?|SCHEDULES?)" +
      "|SIGN (?:MESSAGE SCHEDULES?|LOCATION (?:PLANS?|ELEVATIONS?))" +
      "|(?:CASEWORK|MILLWORK|SIGNAGE)(?:\\s*-)?\\s+(?:PLANS?|ELEVATIONS?|DETAILS?|SCHEDULES?)" +
      "|(?:DETAILS?|ELEVATIONS?|PLANS?)(?:\\s*-)?\\s+(?:CASEWORK|MILLWORK|SIGNAGE))\\b",
    titles: "^FINISH LEGENDS?$",
  },
];

/** The out-of-scope topics a text is about (by their patterns). Pure. */
export function outOfScopeTopics(text: string, outOfScope: readonly string[]): RfiScopeTopic[] {
  return RFI_SCOPE_TOPICS.filter((t) => outOfScope.includes(t.id) && new RegExp(t.pattern, "i").test(text));
}

/** Whether a library question (or a project's own) is about work the project holds out of scope. Pure. */
export function questionOutOfScope(
  q: { category: string | null; source: string; text: string },
  elementId: string,
  outOfScope: readonly string[],
): boolean {
  return RFI_SCOPE_TOPICS.some(
    (t) =>
      outOfScope.includes(t.id) &&
      (t.elements.includes(elementId) ||
        (q.category != null && t.categories.includes(q.category)) ||
        (q.source === "custom" && new RegExp(t.pattern, "i").test(q.text))),
  );
}

/** The library with every element and question this project holds out of scope taken away, and how
 * many questions that was. A follow-up goes with its parent. Pure. */
export function withinScope(library: RfiLibraryDto, outOfScope: readonly string[]): { library: RfiLibraryDto; removed: number } {
  if (!RFI_SCOPE_TOPICS.some((t) => outOfScope.includes(t.id))) return { library, removed: 0 };
  let removed = 0;
  const count = (q: RfiLibraryQuestionDto): number => 1 + q.children.reduce((n, c) => n + count(c), 0);
  const keep = (qs: RfiLibraryQuestionDto[], elementId: string): RfiLibraryQuestionDto[] =>
    qs.flatMap((q) => (questionOutOfScope(q, elementId, outOfScope) ? ((removed += count(q)), []) : [{ ...q, children: keep(q.children, elementId) }]));
  const packages = library.packages.map((p) => ({
    ...p,
    elements: p.elements.flatMap((e) => {
      if (RFI_SCOPE_TOPICS.some((t) => outOfScope.includes(t.id) && t.elements.includes(e.id))) {
        removed += e.questions.reduce((n, q) => n + count(q), 0);
        return [];
      }
      return [{ ...e, questions: keep(e.questions, e.id) }];
    }),
  }));
  return { library: { ...library, packages }, removed };
}

/**
 * What a model lets a review control about its reasoning. A VERSION SNIFF, the
 * same one workers/src/llm.py makes (`_claude_takes_effort`,
 * `_takes_thinking_level`); both read fixtures/thinking-capability.json so the
 * dialog cannot offer a control the transport would then ignore.
 *
 *   effort  Low/Medium/High means something on this model (every model here)
 *   budget  a numeric thinking ceiling is honoured: Claude before 4.6 and
 *           Gemini before 3. Newer models take an effort or a level instead,
 *           and a number sent to them would be silently re-mapped.
 */
export function reviewThinkingCapability(provider: RfiReviewProvider, model: string): { effort: boolean; budget: boolean; note: string } {
  if (provider === "gemini") {
    const major = Number(/gemini-(\d+)/.exec(model)?.[1] ?? 0);
    return major >= 3
      ? { effort: true, budget: false, note: "Gemini 3 and later take a thinking LEVEL, not a token budget." }
      : { effort: true, budget: true, note: "This Gemini model takes a thinking token budget." };
  }
  if (/^claude-\d/.test(model)) return { effort: true, budget: true, note: "This Claude model takes a thinking token budget." };
  const found = /^claude-[a-z]+-(\d+)(?:-(\d+))?/.exec(model);
  if (!found) return { effort: true, budget: false, note: "Claude 4.6 and later take an effort, not a token budget." };
  const major = Number(found[1]);
  const minor = found[2] && found[2].length <= 2 ? Number(found[2]) : 0;
  const effortModel = major > 4 || (major === 4 && minor >= 6);
  return effortModel
    ? { effort: true, budget: false, note: "Claude 4.6 and later take an effort, not a token budget." }
    : { effort: true, budget: true, note: "This Claude model takes a thinking token budget." };
}

export type RfiReviewTarget =
  | { type: "sheet"; value: string }
  | { type: "element"; value: string; level?: string; area?: string }
  | { type: "compare"; values: string[] };

export type RfiReviewCheckMode = "auto" | "custom" | "all_original";

export type RfiReviewStatus =
  | "planned"
  | "queued"
  | "running"
  | "ready"
  | "partial"
  | "failed"
  | "cancelled"
  | "stale";
export const RFI_REVIEW_STATUSES: RfiReviewStatus[] = [
  "planned",
  "queued",
  "running",
  "ready",
  "partial",
  "failed",
  "cancelled",
  "stale",
];

export type RfiReviewStage = "planning" | "discovery" | "reasoning" | "verification" | "saving";

/** A review stage in plain words, for its progress line. */
export const RFI_REVIEW_STAGE_LABELS: Record<RfiReviewStage, string> = {
  planning: "Planning",
  discovery: "Reading the drawings",
  reasoning: "Looking for problems",
  verification: "Checking each problem again",
  saving: "Saving findings",
};

/** Whether a check applies to the planned scope, decided before anything is spent. */
export type RfiCheckApplicability = "applicable" | "unknown" | "not_applicable";

/**
 * What became of each of the 16 questions in one run. `not_selected` is NEVER
 * a pass, and `complete_no_issue` is a claim about the scope reviewed, not
 * about the project. A run with only some checks completed says so check by
 * check rather than rolling them into one status.
 */
export type RfiCheckOutcome =
  | "complete_no_issue"
  | "candidate_found"
  | "insufficient_evidence"
  | "not_applicable"
  | "failed"
  | "not_selected";
export const RFI_CHECK_OUTCOMES: RfiCheckOutcome[] = [
  "complete_no_issue",
  "candidate_found",
  "insufficient_evidence",
  "not_applicable",
  "failed",
  "not_selected",
];

export interface RfiCheckPlanDto {
  selected: boolean;
  applicability: RfiCheckApplicability;
  reason: string;
}

/** One proposal a review did not raise, as the worker recorded it. */
export interface RfiSetAsideDto {
  checkId: string;
  checkType: string;
  kind: string;
  element: string;
  location: string;
  issue: string;
  reason: string;
  /** "model" (verification rejected it), "guard" (a rule did) or "measured column positions". */
  rule: string;
  subject: string;
  question: string;
  questionSource: "model" | "template";
  evidence: RfiEvidenceDto[];
  fingerprint: string;
  /** Set once a person kept it: the finding it became. */
  keptCandidateId?: string;
}

export interface RfiCheckResultDto {
  outcome: RfiCheckOutcome;
  reason: string;
  observations: number;
  candidates: number;
  gaps: string[];
  /** Fingerprints of findings this run made again that were already on file. */
  foundAgain?: string[];
  /** Proposals the review set aside (verification or a rule), with why —
   * shown to the person, who can still keep one as a low-confidence finding. */
  setAside?: RfiSetAsideDto[];
  /** C03: every column-mark occurrence measured on the reviewed sheets. */
  occurrences?: (RfiColumnOccurrenceDto & { sheetNumber: string | null; documentId: string; pageNumber: number })[];
}

/** One element a review inventoried, field by field. */
export interface RfiInventoryItemDto {
  checkId: string;
  entity: string;
  location: string | null;
  fields: { name: string; value: string | null; state: "supported" | "unknown" | "not_applicable"; evidenceIds: string[]; derived: boolean }[];
}

/** One page in a review's scope, as the plan screen shows it. */
export interface RfiReviewPageDto {
  pageId: string;
  documentId: string;
  pageNumber: number;
  combinedPageNumber: number | null;
  sheetNumber: string | null;
  discipline: string | null;
  /** "target" / "side:N" / "element" pages are what was asked about and are
   * never dropped by a cap; "reference" pages are sheets the target points
   * at; "related" pages were found by retrieval. */
  role: string;
  /** Why the page is in the scope, in words. */
  reason: string;
  /** Rendered and sent as images (whole-page overview + crops). */
  visual: boolean;
  chunks: number;
}

export interface RfiReviewEstimateDto {
  modelCalls: number;
  inputTokens: number;
  outputTokens: number;
  imageParts: number;
  /** A RANGE: token counts before a run are approximations. All three are
   * null when the model has no known price — unknown stays unknown. */
  costUsd: number | null;
  costLowUsd: number | null;
  costHighUsd: number | null;
  model: string;
  provider: RfiReviewProvider;
  pricingVersion: string;
  /** Model calls and cost already SPENT by planning (query embeddings,
   * reranking) — null when the pricing is unknown, never 0 by default. */
  planningCostUsd: number | null;
  planningTokens: number;
  assumptions: string[];
}

export interface RfiReviewLimitsDto {
  maxInputTokens: number;
  maxThinkingTokens: number | null;
  thinkingEffort: RfiReviewThinking;
  maxTotalTokens: number;
  maxBatches: number;
  /** True when the run's calls go through the batch API (half price, slower). */
  useBatch?: boolean;
}

export interface RfiReviewCoverageDto {
  /** Pages that matched but were left out by a cap, with the reason. */
  omittedPages: { sheetNumber: string | null; reason: string }[];
  /** Sheet numbers the target points at that are not in the project. */
  unresolvedReferences: string[];
  /** What the worker searched for and found while verifying. */
  searchLog: { query: string; found: number; stage: string }[];
  /** Evidence the run could not look at (batches beyond the cap, a failed batch). */
  omissions: string[];
  /** What a question needs that the plan could not put in front of it: a sheet
   * kind (`views` in the catalogue) or a drawing the notes defer to by title.
   * Absent on runs planned before it existed. */
  evidenceGaps?: { checkId: string | null; need: string; reason: string }[];
}

export interface RfiReviewModelOptionDto {
  provider: RfiReviewProvider;
  model: string;
  available: boolean;
  capability: { effort: boolean; budget: boolean; note: string };
  priced: boolean;
}

export interface RfiReviewRunDto {
  id: string;
  status: RfiReviewStatus;
  stage: RfiReviewStage | null;
  progress: number;
  target: RfiReviewTarget;
  checkMode: RfiReviewCheckMode;
  checkIds: RfiReviewCheckId[];
  /** Why each check was chosen (auto) — shown on the plan screen. */
  checkReasons: Record<string, string>;
  /** All 16, selected or not, with applicability and reason. */
  checkPlan: Record<string, RfiCheckPlanDto>;
  /** All 16, once the run finished — `not_selected` for the others. */
  checkResults: Record<string, RfiCheckResultDto> | null;
  inventory: RfiInventoryItemDto[];
  coverage: RfiReviewCoverageDto;
  catalogueVersion: string;
  depth: RfiReviewDepth;
  provider: RfiReviewProvider;
  model: string;
  limits: RfiReviewLimitsDto;
  thinkingRequested: RfiReviewThinking;
  thinkingSent: string[];
  pages: RfiReviewPageDto[];
  /** Target values matched more than once — all are included and the plan
   * screen asks the user to remove the wrong ones. */
  ambiguous: string[];
  /** "By element" runs: the library element and the questions asked, in their
   * words; their outcomes sit in `checkResults` under the question ids. */
  library?: {
    element: { id: string; name: string; variants: string; attributes: string; triggers: string; codeChecks?: string[] };
    questions: { id: string; text: string; category: string | null; source: string; codeChecks: string[] }[];
  } | null;
  chunkCount: number;
  scopeHash: string;
  estimate: RfiReviewEstimateDto | null;
  /** Per-stage usage once it ran (same shape as a scan's, per stage). */
  usage: { stages: Record<string, RfiScanUsageDto>; total: RfiScanUsageDto | null } | null;
  candidates: number;
  notes: string[];
  error: string | null;
  createdAt: string;
  startedAt: string | null;
  completedAt: string | null;
}

/** One thing a marked-up package can hold: an RFI from the log, or a finding
 * nobody has accepted yet (rendered as a DRAFT with no number). */
export interface RfiPackageItemRef {
  type: "rfi" | "candidate";
  id: string;
}

export type RfiPackageStatus = "queued" | "running" | "ready" | "failed";

/** A marked-up RFI package — a cover form per item and the drawing sheets
 * with clouds and callouts (workers/src/rfi_package.py). */
export interface RfiPackageDto {
  id: string;
  status: RfiPackageStatus;
  items: RfiPackageItemRef[];
  pages: number | null;
  /** What could not be marked up, e.g. a sheet no longer in the project. */
  notes: string[];
  error: string | null;
  /** Presigned, short-lived; present only when ready. */
  downloadUrl: string | null;
  /** The same file served inline, for the preview dialog: downloadUrl is
   * `attachment`, so a frame given it downloads instead of showing it. */
  previewUrl: string | null;
  createdAt: string;
  finishedAt: string | null;
}

// --- Full AI scan (every page, in sheet pairs) ---------------------------------

/** What a page is, read off its drawing titles by the worker (sheet_facts.py).
 * Only plans take part in the AI pass; every other kind is covered by the
 * text checks, which already read every page. */
export const SHEET_KINDS = [
  "plan",
  "enlarged_plan",
  "section",
  "elevation",
  "detail",
  "schedule",
  "notes",
  "cover",
  "other",
] as const;
export type SheetKind = (typeof SHEET_KINDS)[number];

export type RfiFullScanStatus =
  | "planning"
  | "planned"
  | "queued"
  | "running"
  | "ready"
  | "partial"
  | "failed"
  | "cancelled"
  | "stale";

/** Why two sheets were paired: the same level drawn by two disciplines at one
 * scale, an enlarged plan laid over the plan it enlarges, or two sections one
 * plan cuts through the same element (workers/src/section_pairs.py). */
export type RfiFullScanPairKind = "same_level" | "enlarged" | "sections";

export interface RfiFullScanSheetRef {
  pageId: string;
  documentId: string;
  pageNumber: number;
  combinedPageNumber: number | null;
  sheetNumber: string | null;
  discipline: string | null;
  level: string | null;
  kind: SheetKind | null;
}

export interface RfiFullScanPairDto {
  index: number;
  kind: RfiFullScanPairKind;
  a: RfiFullScanSheetRef;
  b: RfiFullScanSheetRef;
  /** In words, for the plan screen. */
  reason: string;
  /** Areas left for the AI. */
  tiles: number;
  /** Areas the code settled itself (plans made before this existed: absent). */
  tilesSettled?: number;
}

export interface RfiFullScanCatalogueDto {
  pages: number;
  byKind: Record<string, number>;
  withLevel: number;
  withScale: number;
  withGrid: number;
  /** Pages kept out: superseded, excluded from RFI analysis, not processed, out of project scope. */
  excluded: number;
  /** The same pages by reason (absent on plans made before it existed). A
   * scan that read 0 pages has to say WHICH: "still processing" means wait,
   * "excluded from RFI analysis" means switch it back on in the Docs tab. */
  excludedBy?: { superseded: number; excludedFromRfi: number; notProcessed: number; outOfScope?: number };
}

/** Tokens are the worker's count; the dollar range is the API's price for
 * them on the chosen model (null when the model has no known price). */
export interface RfiFullScanEstimateDto {
  calls: number;
  images: number;
  inputTokens: number;
  outputTokens: number;
  /** Close-up verification calls, as a range: they depend on what the first
   * look finds. */
  verifyCalls: { low: number; high: number };
  costUsd: { low: number; high: number } | null;
}

export interface RfiFullScanDto {
  id: string;
  status: RfiFullScanStatus;
  stage: string | null;
  progress: number;
  provider: string | null;
  model: string | null;
  /** Half price, slower: the provider's batch API for the first look. */
  useBatch: boolean;
  catalogue: RfiFullScanCatalogueDto | null;
  pairs: RfiFullScanPairDto[];
  /** Pages and pairs left out of the AI pass, grouped by reason. */
  skipped: { reason: string; count: number; examples: string[] }[];
  estimate: RfiFullScanEstimateDto | null;
  /** The approved ceiling; the run stops `partial` when it is reached. */
  limits: { maxTotalTokens: number; budgetUsd: number | null } | null;
  /** `settled`: areas the code compared itself at plan time and never sends
   * to the AI (one sheet blank there, or one sheet an exact copy of the other
   * with no wall drawn apart). Not counted in `total`. */
  tiles: { total: number; done: number; failed: number; settled?: number };
  spent: { inputTokens: number; outputTokens: number; costUsd: number | null };
  findings: number;
  /** What a finished run concluded; null before it finishes (and on runs
   * finished before this existed). */
  summary: RfiFullScanSummaryDto | null;
  /** One-click start under the project's spend limit (projects.rfiAutoScanUsd);
   * null when the plan was not made with one. `decision` null = not decided
   * yet (the plan is still being prepared). */
  autoStart: RfiFullScanAutoStartDto | null;
  /** The disciplines and questions this comparison was planned for; null =
   * everything. */
  scope: RfiScanScopeDto | null;
  notes: string[];
  error: string | null;
  createdAt: string;
  plannedAt: string | null;
  startedAt: string | null;
  completedAt: string | null;
}

export interface RfiFullScanAutoStartDto {
  limitUsd: number;
  decision: "started" | "over_limit" | "no_price" | "no_key" | "nothing" | null;
  /** The high estimate at the full rate, which is what the limit is held to. */
  priceUsd: number | null;
  reason: string | null;
}

/** Written by the worker (`fullscan_run.scan_summary`). "0 findings" alone
 * cannot tell "the drawings agree" from "nothing NEW" or "could not judge". */
export interface RfiFullScanSummaryDto {
  /** Saved by this run, waiting in "Needs your review". */
  newFindings: number;
  /** Kept on the close look but already on file — dismissed earlier, already
   * an RFI, or waiting from another run. Never restored or re-proposed. */
  foundAgain: { subject: string; where: string; fingerprint: string | null }[];
  /** Kept close up, and the same problem the code checks had already
   * reported: that finding was raised to high instead of a second one saved.
   * Absent on a summary written before this existed. */
  confirmsCode?: { subject: string; checkType: string | null; fingerprint: string | null; status: string | null }[];
  possibleProblems: number;
  rejected: number;
  /** The close look could not decide either way. */
  unclear: number;
  notChecked: number;
  /** Raised on the first look but dropped: its location could not be read. */
  unplaceable: number;
  /** Areas by the first look's verdict: agree | issues | unclear | misaligned
   * | invalid_location | unstated, plus failed | pending. */
  areas: Record<string, number>;
  areasTotal: number;
  pagesCompared: number;
  pagesRead: number | null;
  /** Per question asked (catalogue ids and Q1..Q5). Absent on runs that
   * predate scoped scans. */
  byQuestion?: Record<string, RfiQuestionResultDto>;
}

// --- "Scan all drawings": which disciplines and which questions -------------------
//
// The scan used to be all or nothing: every sheet pair, the 16 questions as one
// list. A person usually asks a narrower thing — "do Structural and
// Architectural agree on grids and columns?" — so a scan carries a SCOPE: two
// disciplines (each "all" for every one), the catalogue questions to ask, up
// to five of their own, and whether the whole-project text checks (missing
// sheets, schedule marks, TBDs, tag ratings) run too. Stored on rfi_scans and
// copied onto the step-2 plan; null on either means everything, which is what
// every scan before this was.

/** One side of the comparison: a discipline, or every discipline. */
export type RfiScanSide = Discipline | "all";

export interface RfiScanScopeDto {
  disciplineA: RfiScanSide;
  disciplineB: RfiScanSide;
  checkIds: RfiReviewCheckId[];
  /** The person's own questions, verbatim. Asked of the AI comparison only —
   * no code check can answer a question it was not written for — so every
   * finding from one is AI-only and never above medium. */
  customQuestions: string[];
  /** Also run the text checks that read the whole project rather than a
   * sheet pair: missing sheets, schedule marks, open notes, tag ratings,
   * illegible schedules. */
  projectChecks: boolean;
}

export const RFI_CUSTOM_QUESTION_MAX = 5;
export const RFI_CUSTOM_QUESTION_CHARS = 300;
/** The ids custom questions carry through the AI comparison, in order. */
export const RFI_CUSTOM_QUESTION_IDS = ["Q1", "Q2", "Q3", "Q4", "Q5"] as const;

/**
 * The question library: the client's "Concrete Scope Element Library"
 * workbook, imported once by a developer into packages/shared/data/
 * rfi-library.json (apps/api/src/rfiLibraryImport.ts) and shipped with the
 * app. Package → element → question; ids are the client's own. `catalogue`
 * links a library item to the original 17 questions, `codeChecks` to the
 * code checks that answer it without AI.
 */
export interface RfiLibraryFile {
  source: string;
  packages: { id: string; name: string; active: boolean }[];
  elements: {
    id: string;
    seq: number;
    packageId: string;
    name: string;
    variants: string;
    compareAcross: string[];
    attributes: string;
    triggers: string;
    active: boolean;
    catalogue: RfiReviewCheckId[];
    /** Code checks every review of this element runs, whichever questions are ticked. */
    codeChecks?: RfiCheckType[];
  }[];
  questions: {
    id: string;
    elementId: string;
    parentId: string | null;
    category: string;
    text: string;
    whereToLook: string[];
    active: boolean;
    catalogue: RfiReviewCheckId[];
    codeChecks: RfiCheckType[];
    /** Ours, not the client's workbook (rfiLibraryImport ADDED). */
    added?: boolean;
    /** The client's marking in the workbook: green = primary, red = tertiary, else secondary. */
    tier: RfiQuestionTier;
  }[];
  /** U-01..: asked of every element, `{element}` filled with its name. */
  universal: { id: string; category: string; template: string; codeChecks: RfiCheckType[] }[];
}

/** A question as a project sees it: the library's, a universal one expanded
 * for this element (id `<element>-U-01`), or one the project added. Any
 * question can carry follow-up questions, to any depth. */
/** How relevant the client rates a library question. Create RFI ticks primary
 * questions by default; secondary and tertiary wait for the person to tick them. */
export type RfiQuestionTier = "primary" | "secondary" | "tertiary";

/** The questions an element starts with when picked: the client's primary ones
 * (green in their workbook), else its secondary ones, else all of them, follow-ups included. */
export function defaultQuestionIds(questions: RfiLibraryQuestionDto[]): string[] {
  const all: RfiLibraryQuestionDto[] = [];
  const walk = (qs: RfiLibraryQuestionDto[]) => qs.forEach((q) => (all.push(q), walk(q.children)));
  walk(questions);
  for (const tier of ["primary", "secondary"] as const) {
    const ids = all.filter((q) => q.tier === tier).map((q) => q.id);
    if (ids.length) return ids;
  }
  return all.map((q) => q.id);
}

export interface RfiLibraryQuestionDto {
  id: string;
  source: "library" | "universal" | "custom";
  /** Universal questions are secondary; a project's own question is primary. */
  tier: RfiQuestionTier;
  category: string | null;
  text: string;
  whereToLook: string[];
  catalogue: RfiReviewCheckId[];
  codeChecks: RfiCheckType[];
  children: RfiLibraryQuestionDto[];
}
export interface RfiLibraryElementDto {
  id: string;
  name: string;
  /** Added by this project ("Add element"), not the client's workbook. */
  custom?: boolean;
  variants: string;
  compareAcross: string[];
  attributes: string;
  triggers: string;
  catalogue: RfiReviewCheckId[];
  codeChecks?: RfiCheckType[];
  questions: RfiLibraryQuestionDto[];
}
/** GET /projects/:id/rfis/library — active items only, in review order. */
export interface RfiLibraryDto {
  /** Changes whenever the shipped library does; a run records it. */
  version: string;
  packages: { id: string; name: string; elements: RfiLibraryElementDto[] }[];
}
/** The most saved questions one project may add to the library. */
export const RFI_LIBRARY_CUSTOM_MAX = 500;
/** The most elements one project may add to the library. */
export const RFI_LIBRARY_ELEMENTS_MAX = 100;

/**
 * A named RFI ("Create RFI"): the sheets to read and the library elements
 * with the questions chosen for each. Planning makes one targeted review per
 * element; their findings are this RFI's findings.
 */
export interface RfiSetItem {
  elementId: string;
  questionIds: string[];
}
/** The most elements one RFI may review — each is its own review and its own price. */
export const RFI_SET_MAX_ELEMENTS = 30;

/** Create RFI's default name for a stage: the stage's own name, with the picked levels
 * added only when the project already has an RFI of that name, then "(2)", "(3)"… */
export function stageRfiName(stage: string, levels: string, existing: string[]): string {
  const taken = new Set(existing.map((n) => n.trim().toLowerCase()));
  if (!taken.has(stage.toLowerCase())) return stage;
  if (levels && !taken.has(`${stage}, ${levels}`.toLowerCase())) return `${stage}, ${levels}`;
  for (let i = 2; ; i++) if (!taken.has(`${stage} (${i})`.toLowerCase())) return `${stage} (${i})`;
}
export const RFI_SET_NAME_CHARS = 120;
export interface RfiSetDto {
  id: string;
  name: string;
  sheets: string[];
  items: RfiSetItem[];
  createdAt: string;
  /** Reviews by status, e.g. {planned: 3, running: 1, ready: 2}. */
  runs: Partial<Record<RfiReviewStatus, number>>;
  /** 0–100 across the elements' newest runs (a finished one counts 100). */
  progress: number;
  /** Findings of this RFI's reviews still waiting in "Needs your review". */
  pending: number;
  findings: number;
  /** The planned reviews' price range (or all of them once none is planned);
   * null when any is unpriced. Read together (one reading for every element)
   * when `readTogether`, else the sum of the elements' own prices. */
  costLowUsd: number | null;
  costHighUsd: number | null;
  /** What the same reviews would cost each reading the sheets alone. */
  separateLowUsd: number | null;
  separateHighUsd: number | null;
  readTogether: boolean;
}
export interface RfiSetDetailDto extends RfiSetDto {
  reviews: RfiReviewRunDto[];
  candidates: RfiCandidateDto[];
  /** Elements that could not be planned, with the planner's reason. */
  planErrors: { elementId: string; error: string }[];
}

/** No limit on the sheets a person picks — only a guard on one request's size,
 * above any project's sheet count. Every chosen sheet is rendered whatever the
 * depth, so the plan's price grows with it. */
export const RFI_REVIEW_SHEETS_GUARD = 1000;

const NEED_DISCIPLINES: [RegExp, Discipline[]][] = [
  [/\barch/i, ["architectural"]],
  [/\bstruct/i, ["structural"]],
  [/\bcivil/i, ["civil"]],
  [/\bmep\b/i, ["mechanical", "hvac", "plumbing", "electrical"]],
  [/\bplumbing/i, ["plumbing"]],
  [/\belectrical/i, ["electrical"]],
  [/\b(?:mechanical|hvac)/i, ["mechanical", "hvac"]],
  [/\blandscape/i, ["landscape"]],
  [/\bfire protection/i, ["fire_protection"]],
  [/\blife safety/i, ["architectural", "general"]],
];
const NEED_KINDS: [RegExp, SheetKind[]][] = [
  [/\b(?:plans?|rcp|layout|partitions)\b/i, ["plan", "enlarged_plan"]],
  [/\bschedules?\b/i, ["schedule"]],
  [/\bsections?\b/i, ["section"]],
  [/\belevations?\b/i, ["elevation"]],
  [/\bdetails?\b/i, ["detail"]],
  [/\bnotes\b/i, ["notes"]],
];

/** What one library element's "compare across" entries ask for, in the client's
 * words ("Arch plans", "Struct", "pile cap schedule", "Geotech"). An entry naming
 * only a sheet kind belongs to the discipline before it ("Struct plan, footing
 * schedule"); one naming neither is a document that is not a drawing. */
export function compareAcrossNeeds(entries: readonly string[]): {
  needs: { entry: string; disciplines: Discipline[]; kinds: SheetKind[] }[];
  outside: string[];
} {
  const needs: { entry: string; disciplines: Discipline[]; kinds: SheetKind[] }[] = [];
  const outside: string[] = [];
  let last: Discipline[] | null = null;
  for (const entry of entries) {
    const named = NEED_DISCIPLINES.filter(([re]) => re.test(entry)).flatMap(([, d]) => d);
    const kinds = NEED_KINDS.filter(([re]) => re.test(entry)).flatMap(([, k]) => k);
    const disciplines: Discipline[] | null = named.length ? [...new Set(named)] : kinds.length && last ? last : null;
    if (!disciplines) {
      outside.push(entry);
      continue;
    }
    last = disciplines;
    needs.push({ entry, disciplines, kinds });
  }
  return { needs, outside };
}

/** A sheet a person can pick: one live page with its sheet number read. */
export interface LibrarySheet {
  combinedPageNumber: number;
  sheetNumber: string;
  discipline: Discipline | "unclassified" | null;
  sheetKind: SheetKind | null;
  /** The level its title names ("LEVEL 2"); a floor plan names one, a cover or notes sheet does not. */
  level?: string | null;
  /** Every level it is drawn for, one per floor (the title-block step's sheet read). */
  levels?: string[];
  /** Its title as the sheet read found it ("FORMING PLAN - LEVEL 3"). */
  title?: string | null;
  /** Schedule headings printed on it ("CONCRETE COLUMN SCHEDULE - AREA B"), from `scheduleHeadings`. */
  headings?: string[];
  /** What the project's title-block box reads on it (pages.sheetRegionText), for searching sheets by title. */
  titleBlock?: string;
  /** False until its discipline is processed (OCR + search): a review can still look at it, but has no text to read. */
  processed?: boolean;
  /** Sheets it points to ("SEE S4.00", "3/S4.00"), as printed (the title-block step's sheet read). */
  sheetRefs?: string[];
}

/** The sheet title out of a title-block reading: the words after "SHEET
 * TITLE" with the sheet number dropped ("BASEMENT 2 - FOUNDATION PLAN - AREA
 * B …"), else the whole reading. A title block is read as one run of words,
 * so the tail can carry other text; callers truncate it for display. */
export function sheetTitleFrom(titleBlock: string, sheetNumber: string): string {
  const text = titleBlock.replace(/\s+/g, " ").trim();
  const at = text.toUpperCase().lastIndexOf("SHEET TITLE");
  const title = at >= 0 ? text.slice(at + "SHEET TITLE".length) : text;
  return title.replace(sheetNumber, " ").split("©")[0]!.replace(/\s+/g, " ").trim();
}

const HEADING_REFERENCE = /\b(?:SEE|PER|REFER|WHERE|SCHEDULED|SHALL|NOTES?|FOR|TO|IN)\b/;

/**
 * Schedule HEADINGS in a page's text: a short line naming a SCHEDULE, never a
 * note pointing at one ("SEE BEAM SCHEDULE"). A title the drafter broke over
 * two lines ("CONCRETE COLUMN" / "SCHEDULE - AREA B") is joined back up.
 */
export function scheduleHeadings(text: string, max = 12): string[] {
  const lines = text.toUpperCase().split(/\n/).map((l) => l.trim().replace(/\s+/g, " "));
  const out: string[] = [];
  lines.forEach((line, i) => {
    if (!/\bSCHEDULE\b/.test(line)) return;
    const heading = line.startsWith("SCHEDULE") && i > 0 && lines[i - 1] && !/\bSCHEDULE\b/.test(lines[i - 1]!) ? `${lines[i - 1]} ${line}` : line;
    if (heading.length > 70 || HEADING_REFERENCE.test(heading) || heading === "SCHEDULE") return;
    if (!out.includes(heading)) out.push(heading);
  });
  return out.slice(0, max);
}

const NOT_A_SUBJECT = new Set([
  "struct", "structural", "arch", "architectural", "civil", "mep", "plumbing", "electrical", "mechanical", "hvac",
  "landscape", "fire", "protection", "life", "safety", "plan", "plans", "schedule", "schedules", "section", "sections",
  "elevation", "elevations", "detail", "details", "notes", "rcp", "layout", "partitions", "and", "the", "with", "drilled",
]);
const stem = (w: string) => w.replace(/(?<![sS])[sS]$/, ""); // PIERS → PIER, PILES → PILE, never GLASS → GLAS

/** What a schedule entry is a schedule OF: its own words, which must ALL be
 * in the heading ("pile cap schedule" → PILE + CAP), else the element's name,
 * any one of which will do ("Drilled piers / caissons" → PIER or CAISSON).
 * Upper-case stems. */
export function scheduleSubject(entry: string, elementName = ""): { words: string[]; all: boolean } {
  const words = (text: string) =>
    (text.toLowerCase().match(/[a-z]+/g) ?? []).filter((w) => w.length >= 3 && !NOT_A_SUBJECT.has(w)).map((w) => stem(w).toUpperCase());
  const own = words(entry);
  return own.length ? { words: own, all: true } : { words: words(elementName), all: false };
}

/** How strongly a sheet's schedule headings name the subject: 0 not at all,
 * 2 named, 3 named as CONCRETE (the library is a concrete scope). Pure. */
// A drafter's other name for a word of a multi-word schedule subject: Leland
// titles its pile cap schedule PIER CAP SCHEDULE. Never for a one-word subject,
// where PILE alone means piles and must not take a pier schedule.
const HEADING_SYNONYMS: Record<string, readonly string[]> = { PILE: ["PIER"] };

export function headingScore(sheet: LibrarySheet, subject: { words: readonly string[]; all: boolean }): number {
  if (!subject.words.length) return 0;
  let best = 0;
  for (const h of sheet.headings ?? []) {
    const tokens = (h.match(/[A-Z]+/g) ?? []).map(stem);
    const has = (w: string) =>
      tokens.includes(w) || (subject.words.length > 1 && (HEADING_SYNONYMS[w] ?? []).some((s) => tokens.includes(s)));
    const named = subject.all ? subject.words.every(has) : subject.words.some((w) => tokens.includes(w));
    if (named) best = Math.max(best, tokens.includes("CONCRETE") ? 3 : 2);
  }
  return best;
}

/**
 * Sheets to suggest for an element: one per entry it compares across, in that
 * order: a page whose kind is known to match before one whose kind was never
 * read, the entry's first kind first (a plan before an enlarged plan), a page
 * naming a level before one that names none, and once one sheet is picked, the
 * other sheets on ITS level — coordination compares one floor. `missing` names entries this project has no sheet for, and
 * `outside` the documents that are not drawings (specs, geotech, vendors).
 * A suggestion, never a choice: the person edits it.
 */
// Words that say which discipline or kind of drawing, not what it shows.
const TITLE_NOISE = new Set(
  ("STRUCT STRUCTURAL ARCH ARCHITECTURAL CIVIL MEP MECH MECHANICAL ELEC ELECTRICAL PLUMB PLUMBING FP FIRE GEOTECH " +
    "PLAN PLANS SCHEDULE SCHEDULES SECTION SECTIONS DETAIL DETAILS ELEVATION ELEVATIONS SHEET SHEETS DRAWING DRAWINGS " +
    "AND OR OF THE ON IN TO FOR WITH AT BY ALL TYPICAL GENERAL").split(" "),
);
const subjectWords = (...texts: string[]): string[] =>
  [...new Set(texts.flatMap((t) => (t.toUpperCase().match(/[A-Z]{3,}/g) ?? []).map(stem)))].filter((w) => !TITLE_NOISE.has(w));
/** How many of the subject's words the sheet's own title carries. */
export function titleScore(sheet: LibrarySheet, words: readonly string[]): number {
  if (!sheet.titleBlock || !words.length) return 0;
  const tokens = new Set((sheetTitleFrom(sheet.titleBlock, sheet.sheetNumber).toUpperCase().match(/[A-Z]+/g) ?? []).map(stem));
  return words.filter((w) => tokens.has(w)).length;
}
/** Plans drawn for code, finishes or furniture: they carry no coordination
 * geometry, so a picker that took the first plan in page order handed a
 * structural question the life safety plan. Ranked after every other plan. */
const NOT_COORDINATION = /\b(?:LIFE\s+SAFETY|EGRESS|CODE|REFLECTED\s+CEILING|CEILING\s+PLAN|RCP|FINISH(?:ES)?|FURNITURE|FURNISHINGS?|SIGNAGE|ACCESSIBILITY|DEMOLITION|KEY\s+PLAN|EXHIBIT|LOADING\s+PLAN)\b/;
const notCoordination = (s: LibrarySheet) =>
  [s.titleBlock ? sheetTitleFrom(s.titleBlock, s.sheetNumber) : "", s.title ?? ""].some((t) => NOT_COORDINATION.test(t.toUpperCase()));

export function suggestSheets(
  compareAcross: readonly string[],
  sheets: readonly LibrarySheet[],
  max = Infinity,
  elementName = "",
  /** The element's stage ("Deep Foundations"): its words point at the drawing too. */
  stageName = "",
  /** The floor the person chose (or the element's own, `elementLevel`): its sheets come first. */
  preferLevel: string | null = null,
): { sheets: string[]; missing: string[]; outside: string[]; why: Record<string, string> } {
  const { needs, outside } = compareAcrossNeeds(compareAcross);
  const picked: string[] = [];
  const missing: string[] = [];
  const why: Record<string, string> = {};
  let level: string | null = preferLevel;
  const onLevel = (s: LibrarySheet) => !!level && (s.level === level || (s.levels ?? []).includes(level));
  for (const need of needs) {
    const of = sheets.filter((s) => s.discipline && need.disciplines.includes(s.discipline as Discipline));
    if (!of.length) {
      missing.push(need.entry);
      continue;
    }
    // A bare discipline ("Struct") still means where the element is DRAWN: a
    // plan first, other kinds after it rather than not at all.
    const prefer: readonly SheetKind[] = need.kinds.length ? need.kinds : ["plan", "enlarged_plan"];
    const kindRank = (s: LibrarySheet) => {
      const i = s.sheetKind === null ? -1 : prefer.indexOf(s.sheetKind);
      if (i >= 0) return i;
      if (s.sheetKind === null) return prefer.length;
      return need.kinds.length ? -1 : prefer.length + 1;
    };
    // A schedule entry: the sheet whose HEADING names the element comes first,
    // whatever its kind — Leland prints its pier schedule on the foundation
    // plans, and "the first schedule sheet" was S0.01, general notes, for columns.
    const subject = need.kinds.includes("schedule") ? scheduleSubject(need.entry, elementName) : { words: [], all: true };
    const named = (s: LibrarySheet) => headingScore(s, subject);
    // Then the sheet whose TITLE names what the entry, element or stage is about
    // ("Struct foundation plan", "Deep Foundations" → FOUNDATION PLAN), and a
    // code or finishes plan last; page order only breaks what is left.
    const words = subjectWords(need.entry, elementName, stageName);
    const levelSlot = (s: LibrarySheet) => (onLevel(s) ? 0 : s.level || s.levels?.length ? 1 : 2);
    // The floor (chosen, the element's own, or the first plan picked) outranks a
    // title match: "Enlarged Foundation Plans" with no level must not beat the
    // Level 5 plan asked for. Another floor and no floor tie there, so a schedule
    // titled for the element still beats a notes sheet that happens to name the roof.
    const rank = (s: LibrarySheet) => [
      -named(s), named(s) ? 0 : kindRank(s), level && !onLevel(s) ? 1 : 0, -titleScore(s, words),
      notCoordination(s) ? 1 : 0, levelSlot(s), s.combinedPageNumber,
    ];
    const pick = of
      .filter((s) => (kindRank(s) >= 0 || named(s) > 0) && !picked.includes(s.sheetNumber))
      .sort((a, b) => {
        const [x, y] = [rank(a), rank(b)];
        return x.reduce((d, v, i) => d || v - y[i]!, 0);
      })[0];
    if (pick && picked.length < max) {
      picked.push(pick.sheetNumber);
      why[pick.sheetNumber] = need.entry;
      level ??= pick.level ?? null;
    }
  }
  return { sheets: picked, missing, outside, why };
}

// Elements that live on one floor, whatever the drawings: what holds a building up
// sits on its lowest level, and roof items on the roof.
const LOWEST_LEVEL_WORDS = /\b(?:FOUNDATIONS?|FOOTINGS?|PILES?|PILE CAPS?|PIERS?|CAISSONS?|GRADE BEAMS?|MAT SLAB|SLAB ON GRADE|ELEVATOR PITS?|SUMPS?|BASEMENT|BELOW GRADE)\b/;
const ROOF_WORDS = /\bROOF/;

/** The floor an element is on when the person has not chosen one: the lowest level
 * that has a plan for foundations, the roof for roof items, else none. Pure. */
export function elementLevel(elementName: string, stageName: string, sheets: readonly LibrarySheet[]): string | null {
  const words = `${elementName} ${stageName}`.toUpperCase();
  const planned = [...new Set(sheets.filter((s) => s.sheetKind === "plan" || s.sheetKind === "enlarged_plan").flatMap((s) => s.levels ?? []))];
  if (ROOF_WORDS.test(words)) return planned.includes("ROOF") ? "ROOF" : null;
  if (!LOWEST_LEVEL_WORDS.test(words) || !planned.length) return null;
  return planned.sort((a, b) => {
    const [x, y] = [levelRank(a), levelRank(b)];
    return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]);
  })[0]!;
}

export interface SheetSuggestion {
  sheetNumber: string;
  /** Why it is suggested, in plain words: "Structural plan · Level 3", "S2.103 points to it". */
  reasons: string[];
}

const KIND_WORDS: Partial<Record<SheetKind, string>> = {
  plan: "plan", enlarged_plan: "enlarged plan", schedule: "schedule", section: "section", detail: "detail", elevation: "elevation",
};
const ENLARGED_SHEET = /\b(?:ENLARGED|PARTIAL)\b/i;
const isEnlarged = (s: LibrarySheet) =>
  s.sheetKind === "enlarged_plan" || (s.sheetKind === "plan" && ENLARGED_SHEET.test(s.title ?? ""));
const MAX_ENLARGED = 2;
const MAX_POINTED = 3;

/**
 * Every sheet one element needs on one floor, each with why (pure): the sheets
 * its Compare Across words ask for on that level (`suggestSheets`), then the
 * enlarged plans of each plan picked, and the details, sections and schedules a
 * picked plan points to that are about the element. The level is the person's,
 * else the element's own (`elementLevel`), else the first plan picked.
 */
export function suggestForElement(
  element: { name: string; compareAcross: readonly string[] },
  sheets: readonly LibrarySheet[],
  opts: { stageName?: string; level?: string | null } = {},
): { suggestions: SheetSuggestion[]; level: string | null; levelChosenBy: "you" | "element" | "plan" | null } {
  const stage = opts.stageName ?? "";
  const own = opts.level ? null : elementLevel(element.name, stage, sheets);
  const prefer = opts.level ?? own;
  const base = suggestSheets(element.compareAcross, sheets, Infinity, element.name, stage, prefer);
  const by = new Map(sheets.map((s) => [s.sheetNumber, s]));
  const byKey = new Map(sheets.map((s) => [sheetKey(s.sheetNumber), s]));
  const level = prefer ?? (base.sheets.map((n) => by.get(n)?.level).find(Boolean) ?? null);
  const levelChosenBy = opts.level ? "you" : own ? "element" : level ? "plan" : null;
  const onLevel = (s: LibrarySheet) => !level || s.level === level || (s.levels ?? []).includes(level);
  const words = subjectWords(element.name, stage, ...element.compareAcross);
  const subject = scheduleSubject("", element.name);
  const unlevelled = (s: LibrarySheet) => !s.level && !s.levels?.length;
  const named = (title: string | null | undefined) =>
    !!title && words.some((w) => (title.toUpperCase().match(/[A-Z]+/g) ?? []).map(stem).includes(w));
  // The sheet read's title and the title-block box both count: UT Law's box holds only the sheet number.
  const sheetWords = (s: LibrarySheet, w: readonly string[]) =>
    titleScore(s, w) + w.filter((x) => (s.title?.toUpperCase().match(/[A-Z]+/g) ?? []).map(stem).includes(x)).length;
  const out = new Map<string, string[]>();
  const add = (n: string, reason: string) => out.set(n, [...new Set([...(out.get(n) ?? []), reason])]);

  for (const n of base.sheets) {
    const s = by.get(n);
    const kind = s?.sheetKind ? KIND_WORDS[s.sheetKind] : null;
    const what = [s?.discipline && s.discipline !== "unclassified" ? s.discipline[0]!.toUpperCase() + s.discipline.slice(1).replace("_", " ") : null, kind]
      .filter(Boolean).join(" ") || `"${base.why[n]}"`;
    add(n, s && level && onLevel(s) && (s.levels?.length || s.level) ? `${what} · ${levelLabel(level)}` : what);
  }
  for (const n of base.sheets) {
    const pick = by.get(n);
    if (!pick || (pick.sheetKind !== "plan" && pick.sheetKind !== "enlarged_plan")) continue;
    // The enlarged plans of this plan's discipline on its floor.
    sheets
      // One with no floor read comes only when its title names the work ("Enlarged Foundation Plans").
      .filter((s) => s.sheetNumber !== n && s.discipline === pick.discipline && isEnlarged(s) && !base.sheets.includes(s.sheetNumber) &&
        (unlevelled(s) ? sheetWords(s, words) > 0 : onLevel(s)))
      .sort((a, b) => sheetWords(b, words) - sheetWords(a, words) || a.combinedPageNumber - b.combinedPageNumber)
      .slice(0, MAX_ENLARGED)
      .forEach((s) => add(s.sheetNumber, unlevelled(s) ? "Enlarged plan, titled for this work (no floor read)" : `Enlarged plan of ${n}`));
    // What the plan points to that is about the element: a detail titled for it, a schedule of it.
    (pick.sheetRefs ?? [])
      .map((ref) => byKey.get(sheetKey(ref)))
      .filter((s): s is LibrarySheet => !!s && s.sheetNumber !== n && s.sheetKind !== "plan" && s.sheetKind !== "enlarged_plan")
      .filter((s) => titleScore(s, words) > 0 || named(s.title) || headingScore(s, subject) > 0)
      .slice(0, MAX_POINTED)
      .forEach((s) => add(s.sheetNumber, `${n} points to it`));
  }
  return {
    suggestions: [...out].map(([sheetNumber, reasons]) => ({ sheetNumber, reasons })),
    level, levelChosenBy,
  };
}

/**
 * The schedules, sections and details an element's Compare Across asks for that
 * none of the sheets to read is (pure). `inProject` is a sheet of that kind the
 * project does have, to add with one click; null when the project has none
 * (upload it, or the review answers that question "insufficient evidence").
 */
export function missingSheetKinds(
  element: { name: string; compareAcross: readonly string[] },
  chosen: readonly LibrarySheet[],
  sheets: readonly LibrarySheet[],
): { entry: string; inProject: string | null }[] {
  const { needs } = compareAcrossNeeds(element.compareAcross);
  return needs
    .filter((need) => need.kinds.length && !need.kinds.some((k) => k === "plan" || k === "enlarged_plan"))
    .flatMap((need) => {
      const subject = scheduleSubject(need.entry, element.name);
      const is = (s: LibrarySheet) =>
        !!s.discipline && need.disciplines.includes(s.discipline as Discipline) &&
        ((!!s.sheetKind && need.kinds.includes(s.sheetKind)) || (need.kinds.includes("schedule") && headingScore(s, subject) > 0));
      if (chosen.some(is)) return [];
      const have = sheets.filter(is).sort((a, b) => headingScore(b, subject) - headingScore(a, subject) || a.combinedPageNumber - b.combinedPageNumber)[0];
      return [{ entry: need.entry, inProject: have?.sheetNumber ?? null }];
    });
}

/**
 * Typical floors (pure): the levels one coordination plan is drawn for ("Forming
 * Plan - Level 7-13") are one floor repeated, so one review of them covers all.
 * `sheets` are those drawn for every level of the group plus the lowest level's
 * own (its floor plan stands for the rest); `leftOut` are the other levels' own
 * sheets, named so a person can add one that differs. Exhibits, ceiling and
 * loading plans and enlarged plans never define a group.
 */
export function typicalFloors(sheets: readonly LibrarySheet[]): { levels: string[]; label: string; sheets: string[]; leftOut: string[] }[] {
  const order = (a: string, b: string) => {
    const [x, y] = [levelRank(a), levelRank(b)];
    return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]);
  };
  const seen = new Set<string>();
  const groups: { levels: string[]; label: string; sheets: string[]; leftOut: string[] }[] = [];
  for (const plan of sheets) {
    if (plan.sheetKind !== "plan" || isEnlarged(plan) || notCoordination(plan) || (plan.levels?.length ?? 0) < 2) continue;
    const levels = [...plan.levels!].sort(order);
    const key = levels.join("|");
    if (seen.has(key)) continue;
    seen.add(key);
    const on = (l: string) => sheets.filter((s) => s.levels?.includes(l)).map((s) => s.sheetNumber);
    const every = on(levels[0]!).filter((n) => levels.every((l) => on(l).includes(n)));
    const own = on(levels[0]!).filter((n) => !every.includes(n));
    const leftOut = [...new Set(levels.slice(1).flatMap(on))].filter((n) => !every.includes(n) && !own.includes(n));
    const last = levelLabel(levels[levels.length - 1]!).replace(/^Level /, "");
    groups.push({ levels, label: `${levelLabel(levels[0]!).replace(/^Level /, "Levels ")}–${last}`, sheets: [...every, ...own], leftOut });
  }
  return groups.sort((a, b) => order(a.levels[0]!, b.levels[0]!));
}

/** The original catalogue questions a library choice is asked through today:
 * each chosen question's own links, and its element's when a chosen question
 * has none of its own. */
export function libraryCatalogueIds(
  element: { catalogue: readonly RfiReviewCheckId[] },
  chosen: readonly { catalogue: readonly RfiReviewCheckId[] }[],
): RfiReviewCheckId[] {
  const ids = new Set(chosen.flatMap((q) => q.catalogue));
  if (chosen.some((q) => q.catalogue.length === 0)) element.catalogue.forEach((id) => ids.add(id));
  return [...ids];
}

/**
 * The code checks that answer each catalogue question exactly (no AI): G01
 * by the grid naming and spacing comparisons, C01 and C03 by the column
 * overlay. A question with none here is answered by the AI comparison alone.
 * The worker reads this (generated.py) to run only what was asked.
 */
export const RFI_QUESTION_CODE_CHECKS: Partial<Record<RfiReviewCheckId, readonly RfiCheckType[]>> = {
  G01: ["grid_mismatch", "grid_spacing"],
  F01: ["schedule_plan_loop", "footing_without_piles"],
  F02: ["schedule_plan_loop", "footing_size_conflict", "footing_top_at_slab", "wall_without_section", "wall_material_conflict", "footing_removal_narrow", "section_extent_unclear"],
  F04: ["unmarked_element", "twin_column_cap", "untagged_pile_cap", "schedule_plan_loop", "tag_missing_length",
    "pier_off_grid", "pier_above_grade_beam", "footing_without_piles"],
  C01: ["column_mismatch", "unsized_column", "schedule_plan_loop", "pilaster_width", "detail_location", "deferred_at_grid"],
  C02: ["wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict"],
  B01: ["schedule_plan_loop"],
  B03: ["pier_above_grade_beam"],
  C03: ["column_mismatch", "pier_off_grid"],
  FL03: ["slab_recess_not_structural"],
  FL04: ["trench_drain_missing"],
  O01: ["slab_opening_conflict", "opening_wider_than_lintels"],
};

/** The whole-project text checks — run when `projectChecks` is ticked. */
export const RFI_PROJECT_CHECK_TYPES: readonly RfiCheckType[] = [
  "dangling_reference",
  "unscheduled_mark",
  "schedule_not_used",
  "open_item_note",
  "tag_value_conflict",
  "illegible_schedule",
  "missing_plan_level",
  "unmarked_element",
  "unsized_column",
  "twin_column_cap",
  "untagged_pile_cap",
  "missing_detail",
  "schedule_plan_loop",
  "tag_missing_length",
  "undefined_tag",
  "door_not_on_plan",
  "deferral_loop",
  "pit_depth_conflict",
  "stair_gap",
  "concrete_item_no_detail",
  "datum_conflict",
  "slab_thickness_conflict",
  "element_value_conflict",
  "level_elevation_conflict",
  "footing_top_at_slab",
  "mark_note_conflict",
  "footing_size_conflict",
  "wall_without_section",
  "wall_material_conflict",
  "slab_opening_conflict",
  "wall_layout_conflict",
  "wall_place_conflict",
  "wall_thickness_conflict",
  "footing_without_piles",
  "footing_removal_narrow",
  "slab_recess_not_structural",
  "schedule_blank_cell",
  "topping_conflict",
  "trench_drain_missing",
  "existing_wall_new_footing",
  "floor_finish_conflict",
  "parapet_not_structural",
  "section_extent_unclear",
  "wall_top_missing",
  "opening_wider_than_lintels",
  "roof_plan_missing",
  "schedule_missing",
  "base_plate_missing",
  "existing_foundation_joint",
  "design_delegated_drawn",
  "pit_base_missing",
  "expansion_joint_no_floor",
  "empty_tag",
  "pier_off_grid",
  "pier_above_grade_beam",
  "pilaster_width",
  "detail_location",
  "deferred_at_grid",
];

/**
 * Which disciplines DRAW what each question asks about. A question is worth
 * asking of a pair only when both sides draw it: footings are on structural
 * sheets and never on architectural ones, so "Structural vs Architectural,
 * F01" can only ever answer "not shown". Absent = every discipline (grids
 * and levels are on every plan). Used to pre-tick questions, never to refuse
 * one: a person may still ask.
 */
export const RFI_QUESTION_DISCIPLINES: Partial<Record<RfiReviewCheckId, readonly Discipline[]>> = {
  F01: ["structural", "civil"],
  F02: ["structural", "civil"],
  F03: ["structural", "civil"],
  F04: ["structural", "civil"],
  FL01: ["structural", "architectural"],
  FL02: ["structural", "architectural"],
  FL03: ["structural", "architectural"],
  FL04: ["structural", "architectural"],
  C01: ["structural", "architectural"],
  C02: ["structural", "architectural"],
  C03: ["structural"],
  B01: ["structural"],
  B02: ["structural"],
  B03: ["structural"],
  O01: ["structural", "architectural"],
};

/** The questions both sides of a comparison draw — the ones pre-ticked. */
export function recommendedChecks(a: RfiScanSide, b: RfiScanSide): RfiReviewCheckId[] {
  const draws = (side: RfiScanSide, id: RfiReviewCheckId) => {
    const who = RFI_QUESTION_DISCIPLINES[id];
    return side === "all" || !who || who.includes(side);
  };
  return RFI_REVIEW_CHECK_IDS.filter((id) => draws(a, id) && draws(b, id));
}

/** Everything: what a scan with no scope did, and still does. */
export function fullScope(): RfiScanScopeDto {
  return {
    disciplineA: "all",
    disciplineB: "all",
    checkIds: [...RFI_REVIEW_CHECK_IDS],
    customQuestions: [],
    projectChecks: true,
  };
}

/** Whether a scope asks for less than everything. Pure. */
export function isNarrowScope(scope: RfiScanScopeDto | null | undefined): boolean {
  if (!scope) return false;
  return (
    scope.disciplineA !== "all" ||
    scope.disciplineB !== "all" ||
    scope.checkIds.length < RFI_REVIEW_CHECK_IDS.length ||
    scope.customQuestions.length > 0 ||
    !scope.projectChecks
  );
}

/**
 * Whether a finished NARROW scan should offer the full one: it found nothing
 * new, so the next question is "what about everything else?". Pure; the
 * screen shows the offer, never runs it by itself.
 *
 *   no_pairs       the AI comparison had no sheet pair to look at
 *   nothing_found  the code checks and the AI comparison found nothing new
 *
 * A run stopped part way (budget, failure) is not "nothing found": it did
 * not finish looking. A finding already on file, or one that confirmed a
 * code finding, is something found.
 */
export function suggestWiderScan(
  scan: Pick<RfiScanDto, "status" | "scope" | "findings" | "fullScanId"> | null | undefined,
  full: Pick<RfiFullScanDto, "id" | "status" | "pairs" | "summary"> | null | undefined,
): "no_pairs" | "nothing_found" | null {
  if (!scan || scan.status !== "completed" || !isNarrowScope(scan.scope) || scan.findings > 0) return null;
  if (!scan.fullScanId) return "nothing_found";
  if (!full || full.id !== scan.fullScanId) return null;
  if (full.status === "planned" && full.pairs.length === 0) return "no_pairs";
  if (full.status !== "ready" || !full.summary) return null;
  const s = full.summary;
  return s.newFindings === 0 && s.foundAgain.length === 0 && (s.confirmsCode ?? []).length === 0 ? "nothing_found" : null;
}

/** A discipline present in the project, for the two dropdowns. */
export interface RfiScanDisciplineDto {
  discipline: Discipline;
  label: string;
  /** Live sheets of this discipline that RFI analysis may read. */
  sheets: number;
  /** Of those, the ones read as plans — what the AI comparison pairs. Null
   * until a scan has read what each sheet is. */
  plans: number | null;
}

/** How one question fared in a finished comparison (fullscan_run.scan_summary). */
export interface RfiQuestionResultDto {
  /** Areas where the AI saw a disagreement for this question. */
  issues: number;
  /** Areas where both sheets show it and they agree. */
  agree: number;
  /** Areas where neither or only one sheet draws what the question asks about. */
  notShown: number;
  /** Areas it could not judge. */
  unclear: number;
  /** Findings saved for this question by this run (new ones). */
  findings: number;
}

/** RFI_FULL_SCAN on the API: `off` hides the feature, `beta` runs it with the
 * screen saying its accuracy is not yet measured, `on` once
 * benchmarks/rfi_eval.py has passed on real RFIs. */
export type RfiFullScanAvailability = "off" | "beta" | "on";

/** Two runs' cost side by side, and whether they are comparable at all. */
export interface RfiReviewComparisonDto {
  base: { id: string; model: string; costUsd: number | null; tokens: number | null };
  other: { id: string; model: string; costUsd: number | null; tokens: number | null };
  differenceUsd: number | null;
  differencePercent: number | null;
  sameTarget: boolean;
  sameChecks: boolean;
  sameRevisions: boolean;
  sameCoverage: boolean;
  caveats: string[];
}
