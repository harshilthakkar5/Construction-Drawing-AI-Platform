import { createHash } from "node:crypto";
import { geminiTakesLevel } from "./llm.js";
import { jobAlive, type QueueJob } from "./queueJobs.js";
import {
  RFI_REVIEW_CHECKS,
  RFI_REVIEW_CHECK_IDS,
  RFI_REVIEW_DEPTHS,
  type RfiCheckPlanDto,
  type RfiReviewCheckId,
  type RfiReviewCheckMode,
  type RfiReviewDepth,
  type RfiReviewEstimateDto,
  type RfiReviewProvider,
  type RfiReviewStatus,
  type RfiReviewThinking,
} from "@cdip/shared";

/**
 * The decisions behind a targeted RFI review's PLAN, kept pure so they are
 * tested without a database, a queue or a model (docs/rfi-targeted-review.md).
 * rfiReviewPlanner.ts gathers the inputs; this decides what they mean.
 */

/** "A3.27", "a-3.27" and "A327" name one sheet — the same normalization
 * rfi_checks.normalize and cdip_identifiers() apply. */
export function normalizeSheet(value: string): string {
  return value.toUpperCase().replace(/[^A-Z0-9]/g, "");
}

// --- Routing ----------------------------------------------------------------------

/** The element families a mark's shape names. A routing SEED, never a limit:
 * the family's checks are added, nothing else is removed. */
const ELEMENT_FAMILIES: { pattern: RegExp; family: string; checks: RfiReviewCheckId[] }[] = [
  { pattern: /^(SW|CW|BW|RW)[-\s]?\d/, family: "shear or core wall", checks: ["C02"] },
  { pattern: /^(PC|PILE|PIER|MP|P)[-\s]?\d/, family: "pile or pile cap", checks: ["F04"] },
  { pattern: /^(WF|CF)[-\s]?\d/, family: "wall footing", checks: ["F02"] },
  { pattern: /^(MAT|MF)[-\s]?\d/, family: "mat foundation", checks: ["F03"] },
  { pattern: /^(F|FTG|SF)[-\s]?\d/, family: "footing", checks: ["F01"] },
  { pattern: /^(C|COL|PED)[-\s]?\d/, family: "column", checks: ["C01", "C03"] },
  { pattern: /^(B|BM|G|GB|TB|J)[-\s]?\d/, family: "beam", checks: ["B01", "B02", "B03"] },
  { pattern: /^(S|SL|SLAB)[-\s]?\d/, family: "slab", checks: ["FL01", "FL02", "FL03", "FL04"] },
];

/** The family an element mark belongs to, when its shape says so. */
export function elementFamily(mark: string): { family: string; checks: RfiReviewCheckId[] } | null {
  const upper = mark.trim().toUpperCase();
  const hit = ELEMENT_FAMILIES.find((f) => f.pattern.test(upper));
  return hit ? { family: hit.family, checks: hit.checks } : null;
}

export interface CheckSelection {
  checkIds: RfiReviewCheckId[];
  /** Why each SELECTED check was chosen, in words the plan screen shows. */
  reasons: Record<string, string>;
  /** All 16: selected or not, applicability, reason. Never a silent skip. */
  plan: Record<string, RfiCheckPlanDto>;
}

/**
 * Which of the 16 objectives a review runs, and what the plan says about each
 * of the others. Deterministic on purpose: which families are in play is
 * decided here, from the target's own words and the element's mark, never by
 * a model — a model deciding a family is absent is a model deciding what not
 * to look at.
 *
 *   all_original  every objective runs; applicability is still reported.
 *   custom        exactly the ids given; the rest are `not_selected` and say so.
 *   auto          G01 and G02 always; a family when the target names it (a
 *                 keyword, or an element mark's shape). When the target names
 *                 NO family at all — a bare sheet number — ambiguity keeps
 *                 every objective eligible and all 16 run. A family auto left
 *                 out is marked `unknown` with the reason, never dropped
 *                 silently.
 */
export function selectRfiChecks(
  targetText: string,
  mode: RfiReviewCheckMode,
  custom: readonly string[] = [],
  element: string | null = null,
  /** A "By element" review asks its library questions even when none links to a catalogue question. */
  allowNone = false,
): CheckSelection {
  const text = targetText.toUpperCase();
  const family = element ? elementFamily(element) : null;
  const signal = (id: RfiReviewCheckId): string | null => {
    const check = RFI_REVIEW_CHECKS.find((c) => c.id === id)!;
    if (check.applicability.always) return "runs on every plan review";
    if (family?.checks.includes(id)) return `"${element}" is a ${family.family} mark`;
    const hit = (check.applicability.keywords as readonly string[]).find((k) => mentions(text, k));
    return hit ? `the target mentions "${hit}"` : null;
  };

  if (mode === "custom") {
    const unknown = custom.filter((id) => !(RFI_REVIEW_CHECK_IDS as readonly string[]).includes(id));
    if (unknown.length) throw new Error(`unknown check id(s): ${unknown.join(", ")}`);
    if (!custom.length && !allowNone) throw new Error("choose at least one check");
  }

  const anyFamily = RFI_REVIEW_CHECKS.some((c) => !c.applicability.always && signal(c.id));
  const checkIds: RfiReviewCheckId[] = [];
  const reasons: Record<string, string> = {};
  const plan: Record<string, RfiCheckPlanDto> = {};
  for (const check of RFI_REVIEW_CHECKS) {
    const why = signal(check.id);
    const applicability = why ? "applicable" : "unknown";
    let selected: boolean;
    let reason: string;
    if (mode === "all_original") {
      selected = true;
      reason = why ?? "every original question runs; discovery reports if this one does not apply";
    } else if (mode === "custom") {
      selected = custom.includes(check.id);
      reason = selected ? "chosen by you" : "not chosen. Pick it in Custom or run All original questions";
    } else if (why) {
      selected = true;
      reason = why;
    } else if (!anyFamily) {
      selected = true;
      reason = "the target does not say which elements it shows, so every objective runs";
    } else {
      selected = false;
      reason = "nothing in the target points at it. Pick it in Custom or run All original questions";
    }
    plan[check.id] = { selected, applicability, reason };
    if (selected) {
      checkIds.push(check.id);
      reasons[check.id] = reason;
    }
  }
  return { checkIds, reasons, plan };
}

/** Whether the target's words use a keyword as a WORD: "COL" is not in
 * "COLOR", "MAT" not in "MATERIAL", "PC" not in "SPC". A keyword ending in a
 * separator ("C-", "SW-") is a mark prefix and needs only its front edge. */
export function mentions(upperText: string, keyword: string): boolean {
  const escaped = keyword.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const tail = /[A-Z0-9]$/.test(keyword) ? "(?![A-Z0-9])" : "";
  const head = /^[A-Z0-9]/.test(keyword) ? "(?<![A-Z0-9])" : "";
  return new RegExp(`${head}${escaped}${tail}`).test(upperText);
}

/** The retrieval question for one check: the target's sheet numbers (and the
 * element mark) first, so the exact-identifier arm finds them, then the
 * check's own concepts. */
export function checkQuery(checkId: RfiReviewCheckId, anchors: readonly string[]): string {
  const check = RFI_REVIEW_CHECKS.find((c) => c.id === checkId)!;
  return [...anchors, check.query].join(" ").trim();
}

/** "LEVEL 14", "LEVEL 5" out of a title — the one piece of a title a
 * same-level correspondence is matched on. Null when the title names none. */
export function levelOf(text: string | null | undefined): string | null {
  const upper = (text ?? "").toUpperCase();
  const strip = (n: string) => n.replace(/^0+(?=\d)/, ""); // "LEVEL 01" and "LEVEL 1" are one floor
  // A basement is LEVEL Bn however it is written ("BASEMENT 2", "BASEMENT LEVEL 2",
  // "LEVEL B2"); read as "LEVEL 2" it paired a basement plan with the second floor.
  const basement = /\bBASEMENT\s+(?:LEVEL\s+)?([0-9]{1,2})\b/.exec(upper);
  if (basement) return `LEVEL B${strip(basement[1] ?? "")}`;
  // "LOWER LEVEL 1" is not "LEVEL 1".
  const qualified = /\b(LOWER|UPPER)\s+LEVEL\s*([0-9]{1,3})\b/.exec(upper);
  if (qualified) return `${qualified[1]} LEVEL ${strip(qualified[2] ?? "")}`;
  const found = /\bLEVEL\s*([0-9]{1,3}|[A-Z]{1,2}\d?)\b/.exec(upper);
  return found ? `LEVEL ${strip(found[1] ?? "")}` : null;
}

/** A page's level: what its title-block box says, else what the scan read off
 * the whole page (`pages.level`). The box is often just the sheet number — UT
 * Law's structural box reads "Checked By S2.105 Checker" — and without the
 * fallback a Level 5 plan was never paired with the Level 5 architectural
 * plan. Undefined pages (no row) have no level. */
export function pageLevel(page: { sheetRegionText: string | null; level?: string | null } | undefined): string | null {
  if (!page) return null;
  return levelOf(page.sheetRegionText) ?? levelOf(page.level) ?? page.level ?? null;
}

export interface CorrespondencePage {
  combinedPageNumber: number | null;
  gridSummary?: unknown;
  scales?: unknown;
}

export function drawsGrid(summary: unknown): boolean {
  const axes = (summary ?? {}) as { x?: Record<string, unknown>; y?: Record<string, unknown> };
  return Object.keys(axes.x ?? {}).length >= 2 && Object.keys(axes.y ?? {}).length >= 2;
}

/** Order the other discipline's same-level sheets a review is given: a sheet
 * that DRAWS a grid first (it can be laid over the target), then one printing
 * the target's scale, then page order. On UT Law, Level 5 matched seven
 * architectural sheets and page order kept four exhibit and life-safety plans
 * with no grid while the floor plan A3.04 fell past the cap. */
export function rankCorrespondence<T extends CorrespondencePage>(target: CorrespondencePage | undefined, pages: T[]): T[] {
  const targetScales = new Set(Array.isArray(target?.scales) ? (target!.scales as unknown[]) : []);
  const key = (p: T) => [
    drawsGrid(p.gridSummary) ? 0 : 1,
    Array.isArray(p.scales) && (p.scales as unknown[]).some((s) => targetScales.has(s)) ? 0 : 1,
    p.combinedPageNumber ?? Number.MAX_SAFE_INTEGER,
  ];
  return [...pages].sort((a, b) => {
    const ka = key(a), kb = key(b);
    for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return ka[i]! - kb[i]!;
    return 0;
  });
}

/** A sheet number's SHAPE: its letters and how many digits follow. "A3.35"
 * and "A3.27" share one; "C6" (a column mark) does not share S2.105's. */
export function sheetShape(normalized: string): string | null {
  const m = /^([A-Z]{1,3})(\d+)([A-Z]?)$/.exec(normalized);
  return m ? `${m[1]}${m[2]!.length}${m[3] ? "x" : ""}` : null;
}

/**
 * Which identifiers a target's text uses that name another sheet of the set,
 * and which look like sheet numbers but name nothing in the project. Only an
 * identifier with the SHAPE of the set's own sheet numbers can be an
 * unresolved reference — otherwise every column mark would be one.
 */
export function referencedSheets(
  identifiers: ReadonlyMap<string, number>,
  sheets: ReadonlyMap<string, string[]>,
  exclude: ReadonlySet<string>,
): { resolved: { sheet: string; pageIds: string[]; mentions: number }[]; unresolved: string[] } {
  const shapes = new Set([...sheets.keys()].map(sheetShape).filter((s): s is string => !!s));
  const resolved = [];
  const unresolved = [];
  for (const [ident, mentions] of identifiers) {
    if (exclude.has(ident)) continue;
    const pageIds = sheets.get(ident);
    if (pageIds) resolved.push({ sheet: ident, pageIds, mentions });
    else if (shapes.has(sheetShape(ident) ?? "")) unresolved.push(ident);
  }
  resolved.sort((a, b) => b.mentions - a.mentions || a.sheet.localeCompare(b.sheet));
  return { resolved, unresolved: unresolved.sort() };
}

// --- What a question needs besides the target ---------------------------------------

/** A drawing the notes send the reader to by TITLE rather than sheet number:
 * "REFER TO ARCHITECTURAL SLAB DIMENSIONAL CONTROL PLAN FOR ALL SLAB EDGE AND
 * OPENING DIMENSIONS" on every UT Law forming plan. `referencedSheets` only
 * follows sheet numbers, so the openings review never saw that drawing and
 * never said it was missing (RFI 006). */
export interface TitleReference {
  /** The title as printed, words single-spaced: "SLAB DIMENSIONAL CONTROL PLAN". */
  title: string;
  /** The discipline the note names before it ("ARCHITECTURAL …"), or null. */
  discipline: string | null;
}

const NAMED_DISCIPLINES: Record<string, string> = {
  ARCHITECTURAL: "architectural",
  STRUCTURAL: "structural",
  CIVIL: "civil",
  MECHANICAL: "mechanical",
  ELECTRICAL: "electrical",
  PLUMBING: "plumbing",
  LANDSCAPE: "landscape",
};
// Words a title never runs through: a note continues past them ("… PLAN FOR
// ALL …"), and "SEE STRUCTURAL GENERAL NOTES" names no drawing.
// SEE/REFER/PER stop it too: "CIVIL WALL SEE PLAN" is two notes run together.
const TITLE_STOP = String.raw`(?:FOR|OF|AT|TO|ON|AND|WITH|IN|BY|FROM|THE|ALL|EACH|THIS|THESE|ANY|OR|SEE|REFER|REF|PER|NOTES?|DETAILS?|DRAWINGS?|SECTIONS?|SHEETS?|PLANS?|SCHEDULES?)`;
const TITLE_REFERENCE = new RegExp(
  String.raw`\b(?:REFER(?:ENCE)?\s+TO|SEE|PER)\s+(?:THE\s+)?(?:(${Object.keys(NAMED_DISCIPLINES).join("|")})\s+)?` +
    String.raw`((?:(?!${TITLE_STOP}\b)[A-Z][A-Z&/-]+\s+){1,5}(?:PLANS?|SCHEDULES?))\b`,
  "g",
);
// "SEE KEY PLAN" points at the thumbnail every sheet carries, and "SEE
// ELECTRICAL PLANS" / "SEE ENGINEERING PLANS" at a whole set of drawings, not one
// titled drawing: read as titles they put a gap in nearly every review plan.
const GENERIC_TITLE_WORDS = new Set([
  "KEY", "TYPICAL", ...Object.keys(NAMED_DISCIPLINES),
  "ENGINEERING", "ENGINEER'S", "ENGINEERS", "MEP", "CONSULTANT", "CONSULTANTS", "CONSULTANT'S",
  "SHOP", "VENDOR", "VENDORS", "MANUFACTURER", "MANUFACTURERS", "MANUFACTURER'S", "CONTRACT", "CONSTRUCTION",
]);

/** A reference to one discipline's drawing in a project holding none of that
 * discipline's sheets: not uploaded, which is not the same as not issued — a
 * note, never a gap that makes a review raise RFIs about it. Pure. */
export function disciplineNotUploaded(ref: TitleReference, pages: readonly { discipline: string | null }[]): boolean {
  return !!ref.discipline && !pages.some((p) => p.discipline === ref.discipline);
}
export const MAX_TITLE_REFERENCES = 5;

/** A note on a reviewed sheet that sends the reader to another sheet BY NUMBER
 * for something the element is about: Victaulic S1.1D's "INDICATES COLUMN BASE
 * PLATE, SEE S3.2." on a piers review whose element names "base plate larger than
 * pedestal". `referencedSheets` follows only the TARGET's own words, so S3.2 —
 * where the base plates are — reached the review as text only and RFI 005 (base
 * plate sizes) was raised in 3 of 10 runs. Only a line sharing two of the
 * element's own words counts, so a sheet's "SEE S0.1 FOR GENERAL NOTES" does not. */
const SHEET_POINTER = /\b(?:SEE|REFER\s+TO|PER)\s+(?:SHEETS?\s+|DWG\.?\s+)?(?:\d{1,3}\s*\/\s*)?([A-Z]{1,2}-?\d{1,3}(?:\.\d{1,3})?[A-Z]?)\b/g;
const POINTER_STOP = new Set([
  "see", "refer", "per", "sheet", "indicate", "indicates", "indicated", "typ", "typical", "note", "general", "detail",
  "the", "and", "for", "with", "all", "plan", "schedule", "section", "dimension", "size", "above", "below", "than",
  "larger", "smaller", "other", "each", "this", "that", "from", "not", "are",
]);
export const MAX_POINTED_SHEETS = 3;

/** The content words of a line, lower case, a plural's "s" dropped. Pure. */
export function pointerWords(text: string): Set<string> {
  const out = new Set<string>();
  for (const w of text.toLowerCase().match(/[a-z]{3,}/g) ?? []) {
    const stem = w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w;
    if (!POINTER_STOP.has(w) && !POINTER_STOP.has(stem)) out.add(stem);
  }
  return out;
}

export function pointedSheets(
  texts: readonly { text: string; from: string | null }[],
  wanted: ReadonlySet<string>,
  sheets: ReadonlyMap<string, string[]>,
  exclude: ReadonlySet<string>,
): { sheet: string; pageIds: string[]; from: string | null; words: string[] }[] {
  const best = new Map<string, { sheet: string; pageIds: string[]; from: string | null; words: string[] }>();
  for (const { text, from } of texts) {
    for (const line of text.toUpperCase().split(/\n|\|/)) {
      for (const m of line.matchAll(SHEET_POINTER)) {
        const sheet = normalizeSheet(m[1]!);
        const pageIds = sheets.get(sheet);
        if (!pageIds || exclude.has(sheet)) continue;
        const words = [...pointerWords(line)].filter((w) => wanted.has(w));
        if (words.length >= 2 && words.length > (best.get(sheet)?.words.length ?? 0)) best.set(sheet, { sheet, pageIds, from, words });
      }
    }
  }
  return [...best.values()].sort((a, b) => b.words.length - a.words.length || a.sheet.localeCompare(b.sheet)).slice(0, MAX_POINTED_SHEETS);
}

export function titleReferences(text: string): TitleReference[] {
  const upper = text.toUpperCase().replace(/\s+/g, " ");
  const out = new Map<string, TitleReference>();
  for (const m of upper.matchAll(TITLE_REFERENCE)) {
    const title = m[2]!.trim();
    const words = title.split(" ");
    if (words.slice(0, -1).every((w) => GENERIC_TITLE_WORDS.has(w))) continue;
    const discipline = m[1] ? NAMED_DISCIPLINES[m[1]]! : null;
    const key = `${discipline}|${title}`;
    if (!out.has(key) && out.size < MAX_TITLE_REFERENCES) out.set(key, { title, discipline });
  }
  return [...out.values()];
}

/** The title's words, matched across any whitespace and case. A note's word
 * may be an abbreviation of the title's ("COL SCHEDULE" for COLUMN SCHEDULE,
 * "ARCH" for ARCHITECTURAL), so each word matches a word it begins. */
export function titlePattern(title: string): string {
  return title
    .split(" ")
    .map((w) => w.replace(/[.*+?^${}()|[\]\\/-]/g, "\\$&") + String.raw`[A-Z]*`)
    .join(String.raw`\s+`);
}

export type TitleMention = { kind: "reference" } | { kind: "title" } | { kind: "index"; sheet: string };

/** How each occurrence of a title in one chunk reads: another note pointing
 * at it ("SEE … PLAN"), a sheet-index line naming its sheet ("A2.10 SLAB …
 * PLAN"), or the drawing's own title. */
export function titleMentions(text: string, title: string): TitleMention[] {
  const out: TitleMention[] = [];
  const re = new RegExp(titlePattern(title), "gi");
  for (const m of text.matchAll(re)) {
    const before = text.slice(Math.max(0, m.index! - 48), m.index!).toUpperCase();
    if (/\b(?:REFER(?:ENCE)?\s+TO|SEE|PER)\s+(?:THE\s+)?(?:[A-Z]+\s+)?$/.test(before)) {
      out.push({ kind: "reference" });
      continue;
    }
    const sheet = /\b([A-Z]{1,3}-?\d{1,3}(?:\.\d{1,3})?[A-Z]?)\s*[-–:|]?\s*$/.exec(before);
    out.push(sheet ? { kind: "index", sheet: sheet[1]! } : { kind: "title" });
  }
  return out;
}

const CHECK_VIEWS = new Map<string, readonly string[]>(RFI_REVIEW_CHECKS.map((c) => [c.id, c.views]));
const KIND_WORDS: Record<string, string> = { schedule: "SCHEDULES?", section: "SECTIONS?", elevation: "ELEVATIONS?" };

/** The sheet kinds each selected question needs (the catalogue's `views`)
 * that no page already in the plan is. A plan that PRINTS its own schedule —
 * "FDN-PIER SCHEDULE" on a foundation plan — has one; a schedule it only
 * points at ("SEE SCHEDULE") does not. */
export function missingViews(
  checkIds: readonly string[],
  haveKinds: ReadonlySet<string>,
  targetText: string,
): { checkId: string; kind: string }[] {
  const out: { checkId: string; kind: string }[] = [];
  for (const checkId of checkIds) {
    for (const kind of CHECK_VIEWS.get(checkId) ?? []) {
      if (haveKinds.has(kind)) continue;
      const word = KIND_WORDS[kind];
      if (kind === "schedule" && word && new RegExp(String.raw`(?<!\b(?:SEE|TO|PER)\s+(?:[A-Z-]+\s+){0,3})\b${word}\b`, "i").test(targetText)) continue;
      out.push({ checkId, kind });
    }
  }
  return out;
}

// --- Scope ------------------------------------------------------------------------

/** What may enter a review, in trust order (the plan's evidence hierarchy):
 * the sheet's own words, geometry measured from it, and — as context only —
 * a vision model's account of it. Summaries are never evidence. */
export const SCOPE_KINDS = ["text", "gridmarks", "description"] as const;

export interface ScopePage {
  pageId: string;
  documentId: string;
  pageNumber: number;
  combinedPageNumber: number | null;
  sheetNumber: string | null;
  discipline: string | null;
  pdfWidth: number | null;
  pdfHeight: number | null;
  role: string;
  /** Why the page is in the scope, in words. */
  reason: string;
  visual: boolean;
  /** Where to crop on this page: the boxes of its highest-ranked chunks,
   * decided here so the worker renders exactly what the plan priced. A
   * `drawing` slot has no box: the worker aims it at the drawing itself. */
  crops: { chunkId: string; bbox: Box | null; drawing?: true; grid?: true }[];
  /** Its words are drawn as lines (no text layer), so text pieces cannot aim its close-ups. */
  drawnText?: boolean;
}

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ScopeChunk {
  chunkId: string;
  pageId: string;
  kind: string;
  text: string;
  bbox: Box | null;
  tokenCount: number;
  /** Retrieval rank fused across the check queries; 0 for a target chunk
   * that no query surfaced. */
  score: number;
}

export interface ReviewScope {
  sides: { label: string; pageIds: string[] }[];
  pages: ScopePage[];
  chunks: ScopeChunk[];
  /** Pages that qualified but were left out by a cap. */
  omitted: { sheetNumber: string | null; reason: string }[];
  /** "By element": the library element and questions asked, in their words. */
  library?: {
    element: { id: string; name: string; variants: string; attributes: string; triggers: string };
    questions: { id: string; text: string; category: string | null; source: string; codeChecks: string[] }[];
  };
  /** Settings → Project scope topic ids (`RFI_SCOPE_TOPICS`): the worker raises no RFI about them. */
  outOfScope?: string[];
}

/**
 * The project searches a "By element" review makes in its OWN words: one per
 * question category (Elevation, Reinforcement…), the element's name first and
 * the chosen questions' text after, so an element linked to none of the 17
 * original questions still finds its schedule, section or detail. Without
 * this, 28 of the 62 elements searched nothing and read only the sheets
 * picked. No sheet numbers: the point is to find pages NOT already named.
 */
export function libraryQueries(library: ReviewScope["library"]): { label: string; query: string }[] {
  if (!library) return [];
  const byCategory = new Map<string, string[]>();
  for (const q of library.questions) {
    const key = q.category ?? "your questions";
    byCategory.set(key, [...(byCategory.get(key) ?? []), q.text]);
  }
  return [...byCategory].map(([category, texts]) => ({
    label: `${library.element.name}: ${category}`,
    query: [library.element.name, library.element.variants, ...texts].filter(Boolean).join(" ").slice(0, 600),
  }));
}

export type CandidateChunk = Omit<ScopeChunk, "score">;
export type CandidatePage = Omit<ScopePage, "role" | "visual" | "crops" | "reason">;

const RRF_K = 60;

export interface RankInput {
  depth: RfiReviewDepth;
  /** Each named side's pages, in the order the user named them. */
  sides: { label: string; pages: CandidatePage[] }[];
  /** Pages the target's element mark sits on (element targets). */
  elementPages?: CandidatePage[];
  /** Every chunk on the target pages. */
  targetChunks: CandidateChunk[];
  /** Chunks that carry the element's mark: kept, and cropped first. */
  elementChunkIds?: ReadonlySet<string>;
  /** Pages pulled in BEFORE ranking: sheets the target refers to, and
   * same-level plans of another discipline. Each with its reason. */
  forced?: { page: CandidatePage; role: "reference" | "correspondence"; reason: string }[];
  /** One ranked chunk-id list per check query, as retrieval returned it. */
  hitLists: string[][];
  /** Which check each hit list belongs to, parallel to hitLists. */
  hitChecks?: string[];
  /** Metadata for every chunk id that can appear in hitLists or targetChunks,
   * already filtered to live, analysable documents of this project. */
  chunks: Map<string, CandidateChunk>;
  pages: Map<string, CandidatePage>;
  /** By element: the library element's name. A related page carrying a detail TITLED with
   * it ("ELEVATOR PIT DETAIL") is rendered even past the depth's picture budget. */
  elementName?: string;
  /** The review asks a grid question (G01): the named sheets' free close-ups go to their grid dimension strips. */
  gridAsked?: boolean;
  /** Each page's floors (`pages.levels`) and sheet kind. With them, a plan the search found that is drawn
   * for other floors only is left out (`offFloorPage`) when a named sheet is a plan with a floor read. */
  floorsOf?: ReadonlyMap<string, { levels: readonly string[]; kind: string | null }>;
}

// Mirrors workers/src/rfi_review.py `_NOT_A_TITLE_WORD` / `TITLE_SYNONYMS` / `element_title_words`;
// both read packages/shared/fixtures/element-title-words.json, so the two cannot drift.
const NOT_A_TITLE_WORD = new Set(["and", "the", "with", "for", "on", "of"]);
const TITLE_SYNONYMS: Record<string, string[][]> = {
  "PILE CAP": [["PIER", "CAP"]],
  "RETAINING WALL": [["BASEMENT", "WALL"], ["BELOW", "GRADE", "WALL"], ["FOUNDATION", "WALL"]],
  "DRILLED PIER": [["DRILLED", "FOOTING"], ["DRILLED", "SHAFT"], ["CAISSON"]],
  "BASEMENT WALL": [["RETAINING", "WALL"], ["BELOW", "GRADE", "WALL"], ["FOUNDATION", "WALL"]],
  ISOLATED: [["PAD", "FOOTING"], ["COLUMN", "FOOTING"]],
  "SPREAD FOOTING": [["PAD", "FOOTING"], ["COLUMN", "FOOTING"]],
  "GRADE BEAM": [["TIE", "BEAM"]],
  "ELEVATED SLAB": [["FLAT", "PLATE"], ["FLAT", "SLAB"]],
  "SLAB DEPRESSION": [["SLAB", "STEP"], ["DEPRESSED", "SLAB"]],
  TURNDOWN: [["TURN", "DOWN"]],
  "ANCHOR BOLT": [["ANCHOR", "ROD"]],
  "EMBED PLATE WELD PLATE": [["EMBED", "PLATE"], ["EMBEDDED", "PLATE"], ["WELD", "PLATE"]],
};
const stem = (w: string) => w.replace(/(?<!S)S$/, "");

/** The words a detail TITLE about this element carries, per alternative:
 * "Drilled piers / caissons" → [[DRILLED, PIER], [CAISSON]], plus drafters' synonyms. Pure. */
export function elementTitleWords(name: string | null | undefined): string[][] {
  const out: string[][] = [];
  const has = (w: string[]) => out.some((o) => o.join(" ") === w.join(" "));
  for (const part of (name ?? "").replace(/\([^)]*\)/g, " ").split("/")) {
    const words = (part.toUpperCase().match(/[A-Z]{3,}/g) ?? []).filter((w) => !NOT_A_TITLE_WORD.has(w.toLowerCase())).map(stem);
    if (words.length && !has(words)) out.push(words);
  }
  for (const words of [...out]) for (const s of TITLE_SYNONYMS[words.join(" ")] ?? []) if (!has(s)) out.push(s);
  return out;
}

/** A short DETAIL or SECTION title naming the element ("ELEVATOR PIT DETAIL"), never a "SEE …" pointer
 * or a note. The worker's detail_regions also wants a SCALE line under it; text alone cannot see that. Pure. */
export function titlesElement(text: string, alternatives: string[][]): boolean {
  return text.split("\n").some((raw) => {
    const line = raw.trim().toUpperCase();
    if (!line || /^-?(SEE|REFER)\b/.test(line) || !/\b(DETAILS?|SECTIONS?)\b/.test(line)) return false;
    const words = line.match(/[A-Z]{3,}/g) ?? [];
    if (words.length > 6) return false;
    const tokens = new Set(words.map(stem));
    return alternatives.some((a) => a.every((w) => tokens.has(w)));
  });
}

/** How many sheets calling out a picked sheet's details a plan may add. */
export const MAX_CALLER_SHEETS = 2;
const DETAIL_NUMBER = String.raw`(?:[A-K]\d{1,2}|\d{1,3}[A-Z]?)`;

/** The sheets that call out a PICKED sheet's details about the element, when no picked sheet does: they
 * show where the detail is built. Navy tower A-541's stair landing detail is called out only on A-403,
 * whose stair section and plans give the wall and the height; three questions asked for exactly that
 * because a review of A-541 never opened A-403. Read from the pages' stored text, like the worker's
 * `detail_map.called_from`; a TYPICAL detail applies everywhere and is skipped. Pure. */
export function detailCallers(
  pages: readonly { pageId: string; sheet: string; text: string }[],
  picked: ReadonlySet<string>,
  elementName: string | null | undefined,
): { pageId: string; from: string; details: string[] }[] {
  const alternatives = elementTitleWords(elementName);
  if (!alternatives.length) return [];
  const about = (line: string) => {
    const words = line.toUpperCase().match(/[A-Z]{3,}/g) ?? [];
    if (!words.length || words.length > 8 || /\b(SEE|REFER|TYP|TYPICAL)\b/i.test(line)) return false;
    const tokens = new Set(words.map(stem));
    return alternatives.some((a) => a.filter((w) => tokens.has(w)).length >= Math.min(2, a.length));
  };
  const found = new Map<string, { pageId: string; from: string; details: string[] }>();
  for (const target of pages.filter((p) => picked.has(p.pageId))) {
    const lines = target.text.split("\n").map((l) => l.trim()).filter(Boolean);
    // The number is printed before its title on some sheets and after it on others: one habit a sheet,
    // or a title would also be read as the next detail's.
    const titledBy = (step: 1 | -1) => new Set(
      lines.filter((line, i) => new RegExp(`^${DETAIL_NUMBER}$`).test(line) && about(lines[i + step] ?? "")).map((l) => l.replace(/^0+/, "")),
    );
    const mine = titledBy(1).size ? titledBy(1) : titledBy(-1);
    if (!mine.size) continue;
    const symbol = new RegExp(
      String.raw`(?<![\w.-])(${DETAIL_NUMBER})\s*\/?\s*(?:SIM\.?|TYP\.?)?\s*${target.sheet.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?!-?\w|\.\d)`,
      "gi",
    );
    const calledBy = (p: { text: string }) =>
      new Set([...p.text.matchAll(symbol)].map((m) => m[1]!.toUpperCase().replace(/^0+/, "")).filter((n) => mine.has(n)));
    const others = pages.filter((p) => p.pageId !== target.pageId);
    const placed = new Set(others.filter((p) => picked.has(p.pageId)).flatMap((p) => [...calledBy(p)]));
    for (const p of others) {
      if (picked.has(p.pageId)) continue;
      const details = [...calledBy(p)].filter((n) => !placed.has(n)).map((n) => `${n}/${target.sheet}`).sort();
      if (details.length > (found.get(p.pageId)?.details.length ?? 0)) found.set(p.pageId, { pageId: p.pageId, from: target.sheet, details });
    }
  }
  return [...found.values()].sort((a, b) => b.details.length - a.details.length || a.pageId.localeCompare(b.pageId)).slice(0, MAX_CALLER_SHEETS);
}

/** How many related pages a titled detail may add to the depth's picture budget. */
export const TITLED_EXTRA_PAGES = 2;

/**
 * The bounded scope: which chunks and pages a review may use.
 *
 * Caps are CAPS: a chunk earns its place by rank, and an over-full plan drops
 * its weakest evidence rather than whatever the database returned last — and
 * says which pages it dropped. Never dropped for rank:
 *   - the pages the user named (sides, or the element's pages),
 *   - the chunks carrying the element's mark,
 *   - the geometry measured on the named pages (gridmarks), and
 *   - forced pages (references, same-level correspondences), which a reranker
 *     must not be allowed to discard, since the comparison IS them.
 */
const PLAN_KINDS = new Set(["plan", "enlarged_plan"]);

/** The floors a review is ABOUT: every floor a named plan draws. Empty when no named sheet is a plan
 * with a floor read, and then nothing is left out by floor. Mirrors the worker's `target_floors`. */
export function targetFloors(
  named: readonly { pageId: string }[],
  floorsOf: ReadonlyMap<string, { levels: readonly string[]; kind: string | null }> | undefined,
): Set<string> {
  const out = new Set<string>();
  for (const p of named) {
    const f = floorsOf?.get(p.pageId);
    if (f && f.kind && PLAN_KINDS.has(f.kind)) f.levels.forEach((l) => out.add(l));
  }
  return out;
}

/** A plan drawn for other floors only — not evidence about this review's floors. A page with no floor
 * read, a section, a detail, a schedule, or a plan drawn for several floors including one of these, is
 * never off-floor. UT Law: a review of S2.105 (Level 5) read A3.01–A3.08 through the library search,
 * and raised "S2.105's overall differs from A3.05's" with A3.05 the Level 6 plan. */
export function offFloorPage(
  floors: { levels: readonly string[]; kind: string | null } | undefined,
  here: ReadonlySet<string>,
): boolean {
  if (!here.size || !floors || !floors.kind || !PLAN_KINDS.has(floors.kind) || !floors.levels.length) return false;
  return !floors.levels.some((l) => here.has(l));
}

export function rankScope(input: RankInput): ReviewScope {
  const caps = RFI_REVIEW_DEPTHS[input.depth];
  const allowed = new Set<string>(SCOPE_KINDS);
  const named = [...input.sides.flatMap((s) => s.pages), ...(input.elementPages ?? [])];
  const targetPageIds = new Set(named.map((p) => p.pageId));
  const here = targetFloors(named, input.floorsOf);
  const forcedIds = new Set((input.forced ?? []).map((f) => f.page.pageId));
  const offFloor = (pageId: string) =>
    !targetPageIds.has(pageId) && !forcedIds.has(pageId) && offFloorPage(input.floorsOf?.get(pageId), here);
  const elementIds = input.elementChunkIds ?? new Set<string>();

  const score = new Map<string, number>();
  const foundBy = new Map<string, Set<string>>();
  input.hitLists.forEach((list, i) => {
    const check = input.hitChecks?.[i];
    list.forEach((id, rank) => {
      score.set(id, (score.get(id) ?? 0) + 1 / (RRF_K + rank + 1));
      if (check) {
        const page = input.chunks.get(id)?.pageId;
        if (page) {
          if (!foundBy.has(page)) foundBy.set(page, new Set());
          foundBy.get(page)!.add(check);
        }
      }
    });
  });

  const alternatives = elementTitleWords(input.elementName);
  // Detail titles of the element on pages nobody named: kept, and their pages rendered.
  const titleChunks = alternatives.length
    ? [...input.chunks.values()].filter((c) => c.kind === "text" && !targetPageIds.has(c.pageId) && input.pages.has(c.pageId) && !offFloor(c.pageId) && titlesElement(c.text, alternatives))
    : [];
  const titledPages = new Set(
    [...new Set(titleChunks.map((c) => c.pageId))]
      .sort((a, b) => Math.max(0, ...titleChunks.filter((c) => c.pageId === b).map((c) => score.get(c.chunkId) ?? 0))
        - Math.max(0, ...titleChunks.filter((c) => c.pageId === a).map((c) => score.get(c.chunkId) ?? 0)) || a.localeCompare(b))
      .slice(0, TITLED_EXTRA_PAGES),
  );
  const titleIds = new Set(titleChunks.filter((c) => titledPages.has(c.pageId)).map((c) => c.chunkId));
  const mustKeep = [
    ...input.targetChunks.filter((c) => c.kind === "gridmarks" || elementIds.has(c.chunkId)),
    ...titleChunks.filter((c) => titleIds.has(c.chunkId)),
  ];
  const mustIds = new Set(mustKeep.map((c) => c.chunkId));
  const pool = new Map<string, CandidateChunk>();
  for (const c of input.targetChunks) pool.set(c.chunkId, c);
  for (const id of score.keys()) {
    const c = input.chunks.get(id);
    if (c && !offFloor(c.pageId)) pool.set(id, c);
  }
  const ranked = [...pool.values()]
    .filter((c) => allowed.has(c.kind) && !mustIds.has(c.chunkId))
    // A target chunk no query surfaced still outranks nothing-at-all, but
    // not a related chunk that retrieval actually chose.
    .map((c) => ({ c, s: (score.get(c.chunkId) ?? 0) + (targetPageIds.has(c.pageId) ? 0.25 / RRF_K : 0) }))
    .sort((a, b) => b.s - a.s || a.c.chunkId.localeCompare(b.c.chunkId));

  const room = Math.max(0, caps.chunks - mustKeep.length);
  const chosen: ScopeChunk[] = [
    // Element chunks rank first so they are the first crops on their page.
    ...mustKeep.map((c) => ({ ...c, score: elementIds.has(c.chunkId) || titleIds.has(c.chunkId) ? 1 : (score.get(c.chunkId) ?? 0) })),
    ...ranked.slice(0, room).map(({ c, s }) => ({ ...c, score: s })),
  ];

  const pageOrder: { page: CandidatePage; role: string; reason: string }[] = [];
  const seen = new Set<string>();
  const add = (page: CandidatePage, role: string, reason: string) => {
    if (seen.has(page.pageId)) return;
    seen.add(page.pageId);
    pageOrder.push({ page, role, reason });
  };
  input.sides.forEach((side, i) => {
    for (const page of side.pages) {
      add(
        page,
        input.sides.length > 1 ? `side:${i}` : "target",
        input.sides.length > 1 ? `named in the comparison as "${side.label}"` : `the sheet you named ("${side.label}")`,
      );
    }
  });
  for (const page of input.elementPages ?? []) add(page, "element", "the element you named is drawn here");
  for (const f of input.forced ?? []) add(f.page, f.role, f.reason);

  const bestByPage = new Map<string, number>();
  for (const c of chosen) bestByPage.set(c.pageId, Math.max(bestByPage.get(c.pageId) ?? 0, c.score));
  const related = [...bestByPage.entries()]
    .filter(([id]) => !seen.has(id) && input.pages.has(id))
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  for (const [id] of related) {
    const checks = [...(foundBy.get(id) ?? [])].sort();
    const why = checks.length ? `found by the search for ${checks.join(", ")}` : "found by retrieval";
    add(input.pages.get(id)!, "related", titledPages.has(id) ? `carries a detail titled with ${input.elementName}; ${why}` : why);
  }

  // Pages retrieval matched whose every chunk lost the rank cut: said, not hidden.
  const omitted: { sheetNumber: string | null; reason: string }[] = [];
  for (const [pageId, checks] of foundBy) {
    if (seen.has(pageId) || !input.pages.has(pageId)) continue;
    if (offFloor(pageId)) {
      const levels = input.floorsOf!.get(pageId)!.levels;
      omitted.push({
        sheetNumber: input.pages.get(pageId)!.sheetNumber,
        reason: `matched ${[...checks].sort().join(", ")} but is a plan of ${levels.join(", ")}, not ${[...here].sort().join(", ")}`,
      });
      continue;
    }
    omitted.push({
      sheetNumber: input.pages.get(pageId)!.sheetNumber,
      reason: `matched ${[...checks].sort().join(", ")} but ranked below the ${caps.chunks}-piece cap of this depth`,
    });
  }

  let visualLeft = caps.visualPages;
  const pages: ScopePage[] = pageOrder.map(({ page, role, reason }) => {
    // Named and forced pages are always rendered; related pages while room remains.
    const titled = role === "related" && titledPages.has(page.pageId);
    const visual = role !== "related" || visualLeft > 0 || titled;
    if (visual && (!titled || visualLeft > 0)) visualLeft--; // a titled page past the budget is extra
    const anchors = cropAnchors(chosen.filter((c) => c.pageId === page.pageId), caps.cropsPerPage);
    const gridSlots = input.gridAsked && role !== "related" && role !== "reference" && role !== "correspondence";
    const crops = !visual ? [] : gridSlots ? withGridSlots(anchors, caps.cropsPerPage) : withDrawingSlots(page, anchors, caps.cropsPerPage);
    if (!visual) omitted.push({ sheetNumber: page.sheetNumber, reason: `text only, beyond the ${caps.visualPages} rendered pages of this depth` });
    return { ...page, role, reason, visual, crops };
  });

  return {
    sides: input.sides.map((s) => ({ label: s.label, pageIds: s.pages.map((p) => p.pageId) })),
    pages,
    chunks: chosen,
    omitted,
  };
}

/**
 * Where to crop a page: its best-ranked chunks with a usable box. A gridmarks
 * chunk's box is the whole grid's extent, which is the whole-page overview
 * again, so it is never a crop; neither is a chunk with no box.
 */
export function cropAnchors(chunks: ScopeChunk[], limit: number): { chunkId: string; bbox: Box }[] {
  return chunks
    .filter((c) => c.kind !== "gridmarks" && c.bbox && c.bbox.width > 0 && c.bbox.height > 0)
    .sort((a, b) => b.score - a.score || a.chunkId.localeCompare(b.chunkId))
    .slice(0, limit)
    .map((c) => ({ chunkId: c.chunkId, bbox: c.bbox! }));
}

/**
 * A sheet whose words are drawn as lines has almost no readable text, so its
 * text pieces fill few close-up slots and the drawing is seen only whole (~45
 * DPI on a 36x24 sheet): Victaulic S1.1A got one close-up, of its notes, and the
 * footing step of the client's RFI 003 was never legible. Its free slots go to
 * the drawing (the worker's `drawing_regions`), counted here so the price holds.
 */
export function withDrawingSlots(
  page: { drawnText?: boolean; pdfWidth?: number | null; pdfHeight?: number | null },
  crops: { chunkId: string; bbox: Box | null; drawing?: true; grid?: true }[],
  limit: number,
): { chunkId: string; bbox: Box | null; drawing?: true; grid?: true }[] {
  if (!page.drawnText) return crops;
  // Once the sheet's OCR lines are chunks, its NOTES are text pieces again, each a strip most of the sheet
  // wide: the 26 Nov paid run gave all three of S1.1A's slots to 2,000pt+ strips and none to the drawing,
  // so RFI 003's steps were again seen only whole. A piece over half the sheet's long side is no close-up.
  const side = Math.max(page.pdfWidth ?? 0, page.pdfHeight ?? 0);
  if (side > 0) crops = crops.filter((c) => !c.bbox || Math.max(c.bbox.width, c.bbox.height) <= side / 2);
  const free = Math.max(0, limit - crops.length);
  return [...crops, ...Array.from({ length: free }, (_, i) => ({ chunkId: `drawing:${i + 1}`, bbox: null, drawing: true as const }))];
}

/**
 * A grid question is answered by the dimension strings printed beside the grid
 * bubbles, and a whole sheet shows them at ~45 DPI: Victaulic RFI 007 (A1.3's
 * 13'-11 1/4" against S1.1D's 14'-0") was missed because A1.3's close-up went to
 * its bottom string and the disagreeing one runs down its right edge. A named
 * sheet's free slots go to its strips (the worker's `grid_strip_regions`; a sheet
 * whose grid it cannot read gets drawing windows instead), counted so the price holds.
 */
export function withGridSlots(
  crops: { chunkId: string; bbox: Box | null; drawing?: true; grid?: true }[],
  limit: number,
): { chunkId: string; bbox: Box | null; drawing?: true; grid?: true }[] {
  const free = Math.max(0, limit - crops.length);
  return [...crops, ...Array.from({ length: free }, (_, i) => ({ chunkId: `grid:${i + 1}`, bbox: null, grid: true as const }))];
}

/**
 * The identity of what a person approved. It covers everything the worker
 * will read — which checks, which pages (and which of them are rendered),
 * which chunks, which model and limits — so a re-plan that changes any of it
 * is a different hash, and `start` can prove the scope it queues is the one on
 * the screen.
 */
export function scopeHash(scope: ReviewScope, checkIds: readonly string[], depth: string, settings: object = {}): string {
  const body = JSON.stringify({
    checks: [...checkIds].sort(),
    depth,
    // Canonical: the settings come back from a JSONB column, which reorders
    // object keys, and a hash over the stored copy must equal the planned one.
    settings: canonical(settings),
    pages: scope.pages.map((p) => `${p.documentId}:${p.pageNumber}:${p.role}:${p.visual ? 1 : 0}`).sort(),
    crops: scope.pages.flatMap((p) => p.crops.map((c) => c.chunkId)).sort(),
    chunks: scope.chunks.map((c) => c.chunkId).sort(),
    // Only when present, so a plan made before library questions keeps its hash.
    ...(scope.library ? { library: canonical(scope.library) } : {}),
    ...(scope.outOfScope?.length ? { outOfScope: [...scope.outOfScope].sort() } : {}),
  });
  return createHash("sha256").update(body).digest("hex");
}

/** A value with every object's keys sorted, so equal data stringifies equally. */
export function canonical(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.keys(value).sort().map((k) => [k, canonical((value as Record<string, unknown>)[k])]));
  }
  return value;
}

// --- Estimate ---------------------------------------------------------------------

/** Rough per-image input tokens: ~1.15 megapixels on Claude (~1,600), and the
 * fixed per-part budget Gemini's ultra_high media resolution spends is the
 * same order. An estimate, not a quote. */
export const IMAGE_TOKENS = 1600;
const SYSTEM_TOKENS = 2500;
const PER_CHUNK_OVERHEAD = 40;
const OUTPUT = { discovery: 4000, reasoning: 2000, verification: 2000 } as const;
/** The output headroom the worker adds per call for an effort setting (the
 * same numbers workers/src/llm.py spends) — the top of the thinking range. */
const EFFORT_HEADROOM: Record<RfiReviewThinking, number> = { low: 1024, medium: 4096, high: 8192 };
/** A Gemini 3+ thinking LEVEL has no cap, so its headroom is what the model
 * actually spends — mirrors the worker's `_GEMINI_LEVEL_HEADROOM`. Measured:
 * Gemini 4 Neon at `medium` wrote up to 16,765 output tokens a call. */
const GEMINI_LEVEL_HEADROOM: Record<RfiReviewThinking, number> = { low: 8192, medium: 16384, high: 32768 };

function thinkingHeadroom(settings: Pick<EstimateSettings, "provider" | "model" | "thinkingEffort" | "maxThinkingTokens">): number {
  if (settings.maxThinkingTokens != null) return settings.maxThinkingTokens;
  return settings.provider === "gemini" && geminiTakesLevel(settings.model)
    ? GEMINI_LEVEL_HEADROOM[settings.thinkingEffort]
    : EFFORT_HEADROOM[settings.thinkingEffort];
}

export type CostOf = (row: { model: string; inputTokens: number; outputTokens: number; cacheReadTokens: number; cacheWriteTokens: number }) => number;

export interface EstimateSettings {
  provider: RfiReviewProvider;
  model: string;
  depth: RfiReviewDepth;
  maxInputTokens: number;
  thinkingEffort: RfiReviewThinking;
  maxThinkingTokens: number | null;
  /** Batch mode: every call at half the model's rate. */
  useBatch?: boolean;
  checkCount: number;
  pricingVersion: string;
  /** False when the model's price is a guess: the range is then null-priced. */
  priced: boolean;
  planning: { tokens: number; costUsd: number | null };
}

/**
 * What a plan will roughly cost, as a RANGE. Discovery sees everything,
 * split into as many calls as the input limit needs (capped at the depth's
 * batches); reasoning sees the observations (text only); verification re-sees
 * about half. The low end assumes no thinking and the images at their size;
 * the high end adds the full thinking headroom on every call — a model decides
 * how much it reasons, and a single number invented for it would be the one
 * line with nothing behind it.
 */
export function estimateReview(scope: ReviewScope, settings: EstimateSettings, costOf: CostOf): RfiReviewEstimateDto {
  const caps = RFI_REVIEW_DEPTHS[settings.depth];
  const chunkTokens = scope.chunks.reduce((sum, c) => sum + c.tokenCount + PER_CHUNK_OVERHEAD, 0);
  const visualPages = scope.pages.filter((p) => p.visual);
  // Side-by-side pairs exist only where two rendered sheets line up, which the
  // worker learns from the PDFs; priced at the most it may send.
  const pairImages = visualPages.length >= 2 ? 2 * caps.pairWindows : 0;
  const imageParts = visualPages.reduce((sum, p) => sum + 1 + p.crops.length, 0) + pairImages;
  const imageTokens = imageParts * IMAGE_TOKENS;
  const evidence = chunkTokens + imageTokens;
  const batches = Math.min(caps.maxBatches, Math.max(1, Math.ceil(evidence / Math.max(1, settings.maxInputTokens - SYSTEM_TOKENS))));
  const discoveryOut = OUTPUT.discovery + 250 * settings.checkCount;
  const discovery = batches * SYSTEM_TOKENS + Math.min(evidence, batches * settings.maxInputTokens);
  const reasoning = SYSTEM_TOKENS + discoveryOut * batches + scope.chunks.length * 15;
  const verification = SYSTEM_TOKENS + OUTPUT.reasoning + Math.round(evidence / 2);
  const inputTokens = discovery + reasoning + verification;
  const calls = batches + 2;
  const outputTokens = discoveryOut * batches + OUTPUT.reasoning + OUTPUT.verification;
  const thinkingPerCall = thinkingHeadroom(settings);
  const cost = (input: number, output: number) =>
    costOf({ model: settings.model, inputTokens: input, outputTokens: output, cacheReadTokens: 0, cacheWriteTokens: 0 }) * (settings.useBatch ? 0.5 : 1);
  const assumptions = [
    `~${IMAGE_TOKENS} input tokens per image (${imageParts} images, including up to ${pairImages} side-by-side)`,
    `${batches} discovery call(s) at up to ${settings.maxInputTokens.toLocaleString()} input tokens each`,
    `thinking up to ${thinkingPerCall.toLocaleString()} tokens per call on the high end, none on the low end`,
    "the model decides how much it reasons and writes; the actual cost is shown after the run",
    ...(settings.useBatch ? ["batch mode: half price, and each call can take minutes rather than seconds"] : []),
  ];
  if (evidence > caps.maxBatches * settings.maxInputTokens) {
    assumptions.push(`the evidence exceeds ${caps.maxBatches} call(s) at this input limit; the rest is omitted and the run is marked partial`);
  }
  return {
    modelCalls: calls,
    inputTokens,
    outputTokens,
    imageParts,
    costUsd: settings.priced ? cost(inputTokens, outputTokens) : null,
    costLowUsd: settings.priced ? cost(Math.round(inputTokens * 0.8), Math.round(outputTokens * 0.5)) : null,
    costHighUsd: settings.priced ? cost(Math.round(inputTokens * 1.2), outputTokens + thinkingPerCall * calls) : null,
    model: settings.model,
    provider: settings.provider,
    pricingVersion: settings.priced ? settings.pricingVersion : "no published price for this model, cost unknown",
    planningCostUsd: settings.planning.costUsd,
    planningTokens: settings.planning.tokens,
    assumptions,
  };
}

/**
 * A named RFI's price when its elements' reviews READ TOGETHER (the worker's
 * `rfi_review._discover_together`): each element's own estimate, less its own
 * reading, plus ONE reading of the evidence the reviews hold between them —
 * a chunk once, a sheet picture once, each distinct close-up once. Reasoning
 * and verification stay per element. Pure; the same model and settings for
 * every element (the worker reads together only reviews that share them).
 */
export function estimateSharedReading(
  parts: { scope: ReviewScope; checkCount: number; estimate: { costLowUsd: number | null; costHighUsd: number | null } }[],
  settings: EstimateSettings,
  costOf: CostOf,
): { costLowUsd: number | null; costHighUsd: number | null; separateLowUsd: number | null; separateHighUsd: number | null } {
  const separateLow = parts.reduce<number | null>((n, p) => (n == null || p.estimate.costLowUsd == null ? null : n + p.estimate.costLowUsd), 0);
  const separateHigh = parts.reduce<number | null>((n, p) => (n == null || p.estimate.costHighUsd == null ? null : n + p.estimate.costHighUsd), 0);
  if (!parts.length || !settings.priced || separateLow == null || separateHigh == null) {
    return { costLowUsd: separateLow, costHighUsd: separateHigh, separateLowUsd: separateLow, separateHighUsd: separateHigh };
  }
  const caps = RFI_REVIEW_DEPTHS[settings.depth];
  const thinkingPerCall = thinkingHeadroom(settings);
  const reading = (chunkTokens: number, imageParts: number, checkCount: number, maxBatches: number) => {
    const evidence = chunkTokens + imageParts * IMAGE_TOKENS;
    const batches = Math.min(maxBatches, Math.max(1, Math.ceil(evidence / Math.max(1, settings.maxInputTokens - SYSTEM_TOKENS))));
    return {
      batches,
      input: batches * SYSTEM_TOKENS + Math.min(evidence, batches * settings.maxInputTokens),
      output: (OUTPUT.discovery + 250 * checkCount) * batches,
    };
  };
  const pairImages = (scope: ReviewScope) => (scope.pages.filter((p) => p.visual).length >= 2 ? 2 * caps.pairWindows : 0);
  const own = parts.map((p) =>
    reading(
      p.scope.chunks.reduce((sum, c) => sum + c.tokenCount + PER_CHUNK_OVERHEAD, 0),
      p.scope.pages.filter((pg) => pg.visual).reduce((sum, pg) => sum + 1 + pg.crops.length, 0) + pairImages(p.scope),
      p.checkCount,
      caps.maxBatches,
    ),
  );
  const chunks = new Map(parts.flatMap((p) => p.scope.chunks.map((c) => [c.chunkId, c.tokenCount + PER_CHUNK_OVERHEAD] as const)));
  const sheets = new Set(parts.flatMap((p) => p.scope.pages.filter((pg) => pg.visual).map((pg) => pg.pageId)));
  const crops = new Set(parts.flatMap((p) => p.scope.pages.filter((pg) => pg.visual).flatMap((pg) => pg.crops.map((c) => `${pg.pageId}:${c.chunkId}`))));
  const shared = reading(
    [...chunks.values()].reduce((a, b) => a + b, 0),
    sheets.size + crops.size + Math.max(...parts.map((p) => pairImages(p.scope))),
    parts.reduce((n, p) => n + p.checkCount, 0),
    caps.maxBatches * parts.length,
  );
  const cost = (input: number, output: number) =>
    costOf({ model: settings.model, inputTokens: input, outputTokens: output, cacheReadTokens: 0, cacheWriteTokens: 0 }) * (settings.useBatch ? 0.5 : 1);
  // The readings each element no longer makes, at the same low/high rules estimateReview prices with.
  const ownIn = own.reduce((n, r) => n + r.input, 0);
  const ownOut = own.reduce((n, r) => n + r.output, 0);
  const ownCalls = own.reduce((n, r) => n + r.batches, 0);
  const low = separateLow - cost(Math.round(ownIn * 0.8), Math.round(ownOut * 0.5)) + cost(Math.round(shared.input * 0.8), Math.round(shared.output * 0.5));
  const high = separateHigh - cost(Math.round(ownIn * 1.2), ownOut + thinkingPerCall * ownCalls)
    + cost(Math.round(shared.input * 1.2), shared.output + thinkingPerCall * shared.batches);
  return {
    costLowUsd: Math.max(0, Math.min(low, separateLow)),
    costHighUsd: Math.max(0, Math.min(high, separateHigh)),
    separateLowUsd: separateLow,
    separateHighUsd: separateHigh,
  };
}

// --- Lifecycle --------------------------------------------------------------------

/**
 * A review presumed dead: queued or running, with no heartbeat for this long.
 * Keyed on the heartbeat (the worker touches it every few seconds while it
 * works) rather than the start time, because a deep review can legitimately
 * run long — the same rule summaries use.
 */
export const STALE_REVIEW_MS = 15 * 60 * 1000;

export function reviewIsActive(
  run: { status: RfiReviewStatus; createdAt: Date; startedAt: Date | null; heartbeatAt: Date | null },
  now: Date,
  /** The queue's view of a QUEUED review's job; undefined when not asked. A
   * review waiting its turn has no heartbeat yet, and timed from its plan it
   * was reported "the worker stopped responding" while still in the queue —
   * most of a twelve-element RFI on one busy worker. */
  job?: QueueJob,
): boolean {
  if (run.status !== "queued" && run.status !== "running") return false;
  if (run.status === "queued" && job !== undefined) return jobAlive(job);
  const since = (run.heartbeatAt ?? run.startedAt ?? run.createdAt).getTime();
  return now.getTime() - since < STALE_REVIEW_MS;
}

/**
 * Why a planned scope can no longer be started, or null when it still can.
 * A document revised since planning (superseded or a new revision number),
 * taken out of RFI analysis, or re-ingested (its chunk ids re-minted) means
 * the approved evidence is not what the project now says — analysing it would
 * be analysing old drawings.
 */
export function staleReason(
  scope: ReviewScope,
  live: { documentIds: Set<string>; chunkIds: Set<string>; revisions?: Map<string, number> },
  planned: Record<string, number> = {},
): string | null {
  const docs = new Set(scope.pages.map((p) => p.documentId));
  for (const id of docs) {
    if (!live.documentIds.has(id)) {
      return "a document in this plan was revised, removed or excluded from RFI analysis since it was planned";
    }
    const now = live.revisions?.get(id);
    if (planned[id] !== undefined && now !== undefined && now !== planned[id]) {
      return "a document in this plan has a new revision since it was planned";
    }
  }
  const missing = scope.chunks.filter((c) => !live.chunkIds.has(c.chunkId)).length;
  if (missing) return `${missing} piece(s) of evidence in this plan were re-processed since it was planned`;
  return null;
}

// --- Comparison -------------------------------------------------------------------

/**
 * Whether two runs' costs may be compared as like for like. A different
 * target, check set, drawing revision or coverage means a cheaper run may
 * simply have looked at less — the caveats say which.
 */
export function comparability(
  a: { target: unknown; checkIds: string[]; sourceRevisions: Record<string, number>; complete: boolean },
  b: { target: unknown; checkIds: string[]; sourceRevisions: Record<string, number>; complete: boolean },
): { sameTarget: boolean; sameChecks: boolean; sameRevisions: boolean; sameCoverage: boolean; caveats: string[] } {
  const sameTarget = JSON.stringify(a.target) === JSON.stringify(b.target);
  const sameChecks = [...a.checkIds].sort().join() === [...b.checkIds].sort().join();
  const sameRevisions = JSON.stringify(sortKeys(a.sourceRevisions)) === JSON.stringify(sortKeys(b.sourceRevisions));
  const sameCoverage = a.complete === b.complete;
  const caveats: string[] = [];
  if (!sameTarget) caveats.push("the two runs reviewed different targets");
  if (!sameChecks) caveats.push("the two runs ran different checks");
  if (!sameRevisions) caveats.push("the drawings changed between the two runs");
  if (!sameCoverage) caveats.push("one run was partial, so it looked at less");
  if (!caveats.length) caveats.push("same target, checks and drawings: the difference is the model and settings. It says nothing about which found more");
  return { sameTarget, sameChecks, sameRevisions, sameCoverage, caveats };
}

function sortKeys(o: Record<string, number>): [string, number][] {
  return Object.entries(o).sort(([x], [y]) => x.localeCompare(y));
}

/** Absolute and percentage difference, only when both are known and the
 * base is non-zero — never a percentage of nothing. */
export function costDifference(base: number | null, other: number | null): { usd: number | null; percent: number | null } {
  if (base === null || other === null) return { usd: null, percent: null };
  return { usd: other - base, percent: base > 0 ? ((other - base) / base) * 100 : null };
}
