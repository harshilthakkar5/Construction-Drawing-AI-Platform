import {
  RFI_REVIEW_DEPTHS,
  libraryCatalogueIds,
  type RfiReviewDepth,
  type RfiLibraryDto,
  type RfiLibraryQuestionDto,
  type RfiProjectSettings,
  type RfiReviewThinking,
  type RfiSetItem,
} from "@cdip/shared";
import type { ReviewScope } from "./rfiReviewRules.js";

/**
 * A named RFI's plan request for ONE of its elements: the RFI's sheets (one
 * sheet alone, or the sheets compared), the element's chosen questions, and
 * the catalogue questions they link to — exactly what "By element" sends for
 * the same choice — on the project's review settings. Pure.
 */
export function setPlanRequest(
  sheets: string[],
  item: RfiSetItem,
  library: RfiLibraryDto,
  review: RfiProjectSettings["review"],
  budgetHonoured: boolean,
) {
  const element = library.packages.flatMap((p) => p.elements).find((e) => e.id === item.elementId);
  if (!element) throw new Error(`element ${item.elementId} is not in the library`);
  const flat = (qs: RfiLibraryQuestionDto[]): RfiLibraryQuestionDto[] => qs.flatMap((q) => [q, ...flat(q.children)]);
  const chosen = flat(element.questions).filter((q) => item.questionIds.includes(q.id));
  if (!chosen.length) throw new Error(`no question chosen for ${element.name}`);
  return {
    target: sheets.length === 1 ? { type: "sheet" as const, value: sheets[0]! } : { type: "compare" as const, values: sheets },
    checkMode: "custom" as const,
    checkIds: libraryCatalogueIds(element, chosen),
    depth: review.depth,
    thinking: review.thinking as RfiReviewThinking,
    ...(review.provider && review.model ? { provider: review.provider, model: review.model } : {}),
    ...(review.maxInputTokens != null ? { maxInputTokens: review.maxInputTokens } : {}),
    ...(review.useBatch ? { useBatch: true } : {}),
    // A numeric thinking ceiling only where the model honours one, as the plan form does.
    ...(budgetHonoured && review.maxThinkingTokens != null ? { maxThinkingTokens: review.maxThinkingTokens } : {}),
    excludePageIds: [] as string[],
    library: { elementId: element.id, questionIds: chosen.map((q) => q.id) },
  };
}

/** Sum of the reviews' price ranges; null as soon as one is unpriced. Pure. */
export function setCost(estimates: ({ costLowUsd: number | null; costHighUsd: number | null } | null)[]): {
  costLowUsd: number | null;
  costHighUsd: number | null;
} {
  if (!estimates.length) return { costLowUsd: null, costHighUsd: null };
  let low = 0;
  let high = 0;
  for (const e of estimates) {
    if (e?.costLowUsd == null || e.costHighUsd == null) return { costLowUsd: null, costHighUsd: null };
    low += e.costLowUsd;
    high += e.costHighUsd;
  }
  return { costLowUsd: low, costHighUsd: high };
}

/**
 * The scope an element's review TYPICALLY has, for a price shown while a person
 * is still ticking (no plan, no search, nothing stored): planning fills the
 * depth's caps with the picked sheets, the sheets they point to and related
 * pages, so the caps are what gets priced, at the project's average chunk size.
 * The exact price comes from the plan made on Create. Pure.
 */
export function typicalScope(depth: RfiReviewDepth, avgChunkTokens: number): ReviewScope {
  const caps = RFI_REVIEW_DEPTHS[depth];
  const pages = Array.from({ length: caps.visualPages }, (_, i) => ({
    pageId: `p${i}`,
    documentId: "",
    pageNumber: i + 1,
    combinedPageNumber: null,
    sheetNumber: null,
    discipline: null,
    pdfWidth: null,
    pdfHeight: null,
    role: "related",
    reason: "",
    visual: true,
    crops: Array.from({ length: caps.cropsPerPage }, (_, j) => ({ chunkId: `p${i}c${j}`, bbox: null })),
  }));
  const chunks = Array.from({ length: caps.chunks }, (_, i) => ({
    chunkId: `c${i}`,
    pageId: `p${i % caps.visualPages}`,
    kind: "text",
    text: "",
    bbox: null,
    tokenCount: Math.max(1, Math.round(avgChunkTokens)),
    score: 0,
  }));
  return { sides: [], pages, chunks, omitted: [] };
}

/** How many checks a review of `questions` library questions is priced at: the
 * catalogue questions they link to, plus the library questions themselves at
 * about three to a check's prompt weight — the planner's own count. Pure. */
export const pricedChecks = (catalogue: number, questions: number) => catalogue + Math.ceil(questions / 3);

/** The elements an edit changes the price of: "all" when the sheets changed,
 * else those removed or whose questions changed. Order does not count. Pure. */
export function changedElements(
  oldSheets: string[], oldItems: RfiSetItem[], sheets: string[], items: RfiSetItem[],
): "all" | Set<string> {
  const same = (a: string[], b: string[]) => a.length === b.length && [...a].sort().join("|") === [...b].sort().join("|");
  if (!same([...new Set(oldSheets)], [...new Set(sheets)])) return "all";
  const now = new Map(items.map((i) => [i.elementId, i.questionIds]));
  return new Set(oldItems.filter((i) => !now.has(i.elementId) || !same(i.questionIds, now.get(i.elementId)!)).map((i) => i.elementId));
}
