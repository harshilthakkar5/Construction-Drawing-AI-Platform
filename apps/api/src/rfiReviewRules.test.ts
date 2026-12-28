import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { RFI_REVIEW_CHECK_IDS, RFI_REVIEW_DEPTHS } from "@cdip/shared";
import {
  checkQuery,
  comparability,
  costDifference,
  cropAnchors,
  withDrawingSlots,
  withGridSlots,
  elementFamily,
  estimateReview,
  estimateSharedReading,
  levelOf,
  missingViews,
  pageLevel,
  titleMentions,
  titleReferences,
  pointedSheets,
  detailCallers,
  pointerWords,
  disciplineNotUploaded,
  rankCorrespondence,
  drawsGrid,
  mentions,
  normalizeSheet,
  offFloorPage,
  targetFloors,
  referencedSheets,
  sheetShape,
  rankScope,
  reviewIsActive,
  scopeHash,
  selectRfiChecks,
  staleReason,
  STALE_REVIEW_MS,
  type CandidateChunk,
  type CandidatePage,
  type EstimateSettings,
  type RankInput,
} from "./rfiReviewRules.js";

const page = (id: string, sheet: string, over: Partial<CandidatePage> = {}): CandidatePage => ({
  pageId: id,
  documentId: `doc-${id}`,
  pageNumber: 1,
  combinedPageNumber: 1,
  sheetNumber: sheet,
  discipline: null,
  pdfWidth: 2592,
  pdfHeight: 1728,
  ...over,
});
const chunk = (id: string, pageId: string, over: Partial<CandidateChunk> = {}): CandidateChunk => ({
  chunkId: id,
  pageId,
  kind: "text",
  text: `text ${id}`,
  bbox: { x: 10, y: 10, width: 100, height: 40 },
  tokenCount: 100,
  ...over,
});

describe("normalizeSheet", () => {
  it("treats separators and case as one sheet", () => {
    expect(normalizeSheet("a-3.27")).toBe(normalizeSheet("A3.27"));
    expect(normalizeSheet(" S2.105 ")).toBe("S2105");
  });
});

describe("selectRfiChecks", () => {
  it("auto always runs G01 and G02 and says why", () => {
    const { checkIds, reasons } = selectRfiChecks("TYPICAL COLUMN AT GRID", "auto");
    expect(checkIds.slice(0, 2)).toEqual(["G01", "G02"]);
    expect(reasons.G01).toMatch(/every plan/);
  });

  it("auto adds a family when the target names it, and leaves the rest out WITH a reason", () => {
    const { checkIds, reasons, plan } = selectRfiChecks("TYP. SHEAR WALL SW-3 AT CORE", "auto");
    expect(checkIds).toContain("C02");
    expect(reasons.C02).toMatch(/SHEAR WALL|CORE|SW-/);
    expect(checkIds).not.toContain("F04");
    expect(plan.F04).toMatchObject({ selected: false, applicability: "unknown" });
    expect(plan.F04!.reason).toMatch(/Custom|All original/);
  });

  it("auto runs every objective when the target names no family at all", () => {
    const { checkIds, plan } = selectRfiChecks("S2.105", "auto");
    expect(checkIds).toEqual(RFI_REVIEW_CHECK_IDS);
    expect(plan.B02!.reason).toMatch(/does not say/);
  });

  it("auto matches keywords as WORDS, not inside other words", () => {
    expect(selectRfiChecks("COLOR LEGEND MATERIAL SPC", "auto").plan.C01!.applicability).toBe("unknown");
    expect(selectRfiChecks("COLOR LEGEND MATERIAL SPC", "auto").plan.F03!.applicability).toBe("unknown");
    expect(selectRfiChecks("core wall", "auto").checkIds).toContain("C02");
  });

  it("an element mark seeds its family's checks", () => {
    const { checkIds, reasons } = selectRfiChecks("", "auto", [], "PC1");
    expect(checkIds).toEqual(["G01", "G02", "F04"]);
    expect(reasons.F04).toMatch(/pile/);
    expect(selectRfiChecks("", "auto", [], "C-6").checkIds).toEqual(["G01", "G02", "C01", "C03"]);
  });

  it("custom runs exactly what was asked, in catalogue order, and marks the rest not selected", () => {
    const { checkIds, plan } = selectRfiChecks("", "custom", ["C02", "G01"]);
    expect(checkIds).toEqual(["G01", "C02"]);
    expect(plan.G02).toMatchObject({ selected: false });
  });

  it("custom refuses an id the catalogue does not have, and an empty choice", () => {
    expect(() => selectRfiChecks("", "custom", ["G01", "X99"])).toThrow(/X99/);
    expect(() => selectRfiChecks("", "custom", [])).toThrow(/at least one/);
  });

  it("all_original runs all 17 and still reports applicability", () => {
    const { checkIds, plan } = selectRfiChecks("BEAM FRAMING", "all_original");
    expect(checkIds).toEqual(RFI_REVIEW_CHECK_IDS);
    expect(plan.B01!.applicability).toBe("applicable");
    expect(plan.F03!.applicability).toBe("unknown");
    expect(Object.keys(plan)).toHaveLength(17);
  });
});

describe("mentions", () => {
  it("needs a word edge, except after a mark prefix", () => {
    expect(mentions("SEE COL SCHEDULE", "COL")).toBe(true);
    expect(mentions("COLOR", "COL")).toBe(false);
    expect(mentions("AT C-6", "C-")).toBe(true);
    expect(mentions("ABC-6", "C-")).toBe(false);
    expect(mentions("SLOPE 2%", "%")).toBe(true);
  });
});

describe("elementFamily", () => {
  it("reads the family off the mark's shape", () => {
    expect(elementFamily("C-6")!.family).toBe("column");
    expect(elementFamily("PC1")!.family).toBe("pile or pile cap");
    expect(elementFamily("WF2")!.family).toBe("wall footing");
    expect(elementFamily("F3")!.family).toBe("footing");
    expect(elementFamily("SW-3")!.family).toBe("shear or core wall");
    expect(elementFamily("B12")!.family).toBe("beam");
    expect(elementFamily("BW-2")!.family).toBe("shear or core wall");
    expect(elementFamily("PIER-4")!.family).toBe("pile or pile cap");
    expect(elementFamily("MP-1")!.family).toBe("pile or pile cap");
    expect(elementFamily("PED-1")!.family).toBe("column");
    expect(elementFamily("TB-3")!.family).toBe("beam");
    expect(elementFamily("SR-4")).toBeNull();
    expect(elementFamily("DOOR")).toBeNull();
  });
});

describe("pageLevel", () => {
  it("prefers the title-block box, then the scan's reading of the page", () => {
    expect(pageLevel({ sheetRegionText: "DRAWING NO. A3.04 LEVEL 5", level: "LEVEL 6" })).toBe("LEVEL 5");
    // UT Law's structural box holds only the sheet number.
    expect(pageLevel({ sheetRegionText: "Checked By S2.105 Checker", level: "LEVEL 5" })).toBe("LEVEL 5");
    expect(pageLevel({ sheetRegionText: null, level: "GROUND" })).toBe("GROUND");
    expect(pageLevel({ sheetRegionText: "Checked By S5.200 Checker", level: null })).toBeNull();
    expect(pageLevel(undefined)).toBeNull();
  });
});

describe("rankCorrespondence", () => {
  const grid = { x: { A: 1, B: 2 }, y: { "1": 1, "2": 2 } };
  const noGrid = { x: {}, y: {} };
  it("puts a sheet that draws a grid first, then one at the target's scale, then page order", () => {
    const target = { combinedPageNumber: 236, scales: [9] };
    const pages = [
      { id: "A1.42 exhibit", combinedPageNumber: 33, gridSummary: noGrid, scales: [9] },
      { id: "A1.52 no scale", combinedPageNumber: 40, gridSummary: noGrid, scales: [] },
      { id: "A3.20 corridor", combinedPageNumber: 108, gridSummary: grid, scales: [13.5] },
      { id: "A3.04 floor plan", combinedPageNumber: 92, gridSummary: grid, scales: [9] },
    ];
    expect(rankCorrespondence(target, pages).map((p) => p.id)).toEqual([
      "A3.04 floor plan",
      "A3.20 corridor",
      "A1.42 exhibit",
      "A1.52 no scale",
    ]);
  });
  it("needs both axes to call it a grid, and tolerates missing facts", () => {
    expect(drawsGrid({ x: { A: 1, B: 2 }, y: {} })).toBe(false);
    expect(drawsGrid(null)).toBe(false);
    expect(rankCorrespondence(undefined, [{ combinedPageNumber: 2 }, { combinedPageNumber: 1 }]).map((p) => p.combinedPageNumber)).toEqual([1, 2]);
  });
});

describe("levelOf and sheetShape", () => {
  it("finds the level a title names", () => {
    expect(levelOf("LEVEL 14 FLOOR PLAN")).toBe("LEVEL 14");
    expect(levelOf("level 5 forming plan")).toBe("LEVEL 5");
    expect(levelOf("FOUNDATION PLAN")).toBeNull();
  });

  // The worker's column overlay reads levels with the same rule
  // (rfi_columns.level_of); both read this fixture so the two cannot drift.
  it("agrees with the shared sheet-level fixture", () => {
    const fixture = JSON.parse(
      readFileSync(new URL("../../../packages/shared/fixtures/sheet-level.json", import.meta.url), "utf8"),
    ) as { cases: { text: string; level: string | null }[] };
    for (const c of fixture.cases) expect([c.text, levelOf(c.text)]).toEqual([c.text, c.level]);
  });

  it("gives sheets of one numbering the same shape and a column mark another", () => {
    expect(sheetShape("A335")).toBe(sheetShape("A327"));
    expect(sheetShape("C6")).not.toBe(sheetShape("S2105"));
  });
});

describe("referencedSheets", () => {
  const sheets = new Map([
    ["S2105", ["p1"]],
    ["A301", ["p2"]],
    ["S6001", ["p3"]],
  ]);

  it("resolves the sheets the target names, most-mentioned first, and never the target itself", () => {
    const got = referencedSheets(new Map([["A301", 1], ["S6001", 3], ["S2105", 9]]), sheets, new Set(["S2105"]));
    expect(got.resolved.map((r) => r.sheet)).toEqual(["S6001", "A301"]);
  });

  it("calls a sheet-shaped identifier that is not in the project unresolved, and a column mark nothing", () => {
    const got = referencedSheets(new Map([["S5001", 1], ["C6", 4]]), sheets, new Set());
    expect(got.unresolved).toEqual(["S5001"]);
  });
});

describe("checkQuery", () => {
  it("puts the sheet numbers first so the exact-identifier arm sees them", () => {
    expect(checkQuery("C01", ["S2.105", "A3.01"]).startsWith("S2.105 A3.01 column")).toBe(true);
  });

  it("every catalogue check has a query", () => {
    for (const id of RFI_REVIEW_CHECK_IDS) expect(checkQuery(id, []).length).toBeGreaterThan(5);
  });
});

function input(over: Partial<RankInput> = {}): RankInput {
  const t = page("t", "S2.105");
  const r1 = page("r1", "S6.01");
  const r2 = page("r2", "A3.01");
  const chunks = new Map<string, CandidateChunk>([
    ["h1", chunk("h1", "r1")],
    ["h2", chunk("h2", "r2")],
    ["t1", chunk("t1", "t")],
  ]);
  return {
    depth: "standard",
    sides: [{ label: "S2.105", pages: [t] }],
    targetChunks: [chunk("t1", "t"), chunk("tg", "t", { kind: "gridmarks" }), chunk("ts", "t", { kind: "summary" })],
    hitLists: [["h1", "t1", "h2"]],
    chunks,
    pages: new Map([
      ["r1", r1],
      ["r2", r2],
    ]),
    ...over,
  };
}

describe("rankScope", () => {
  it("keeps the target page and its measured geometry whatever the ranking says", () => {
    const scope = rankScope(input({ hitLists: [] }));
    expect(scope.pages.map((p) => [p.pageId, p.role])).toEqual([["t", "target"]]);
    expect(scope.chunks.map((c) => c.chunkId)).toContain("tg");
  });

  it("never lets a kind outside the evidence hierarchy in", () => {
    expect(rankScope(input()).chunks.map((c) => c.chunkId)).not.toContain("ts");
  });

  it("adds the pages retrieval found, best-ranked first", () => {
    const scope = rankScope(input());
    expect(scope.pages.map((p) => [p.pageId, p.role])).toEqual([
      ["t", "target"],
      ["r1", "related"],
      ["r2", "related"],
    ]);
  });

  it("caps chunks by rank, not by arrival order, and still keeps the target geometry", () => {
    const many = new Map<string, CandidateChunk>();
    const list: string[] = [];
    for (let i = 0; i < 100; i++) {
      many.set(`h${i}`, chunk(`h${i}`, "r1"));
      list.push(`h${i}`);
    }
    const scope = rankScope(input({ chunks: many, hitLists: [list] }));
    const cap = RFI_REVIEW_DEPTHS.standard.chunks;
    expect(scope.chunks.length).toBe(cap);
    const ids = scope.chunks.map((c) => c.chunkId);
    expect(ids).toContain("tg");
    expect(ids).toContain("h0");
    expect(ids).not.toContain("h99");
  });

  it("renders target pages always and related pages only while room remains", () => {
    const pages = new Map<string, CandidatePage>();
    const chunks = new Map<string, CandidateChunk>();
    const list: string[] = [];
    for (let i = 0; i < 12; i++) {
      pages.set(`r${i}`, page(`r${i}`, `S${i}`));
      chunks.set(`h${i}`, chunk(`h${i}`, `r${i}`));
      list.push(`h${i}`);
    }
    const scope = rankScope(input({ pages, chunks, hitLists: [list] }));
    const visual = scope.pages.filter((p) => p.visual);
    expect(visual.length).toBe(RFI_REVIEW_DEPTHS.standard.visualPages);
    expect(visual[0]!.pageId).toBe("t");
    expect(scope.pages.filter((p) => !p.visual).length).toBeGreaterThan(0);
  });

  it("keeps each side of a comparison labelled apart", () => {
    const a = page("a", "S2.105");
    const b = page("b", "A3.01");
    const scope = rankScope(
      input({
        sides: [
          { label: "S2.105", pages: [a] },
          { label: "A3.01", pages: [b] },
        ],
        targetChunks: [],
        hitLists: [],
      }),
    );
    expect(scope.sides).toEqual([
      { label: "S2.105", pageIds: ["a"] },
      { label: "A3.01", pageIds: ["b"] },
    ]);
    expect(scope.pages.map((p) => p.role)).toEqual(["side:0", "side:1"]);
  });
});

describe("rankScope — forced pages, element pages and omissions", () => {
  it("keeps a forced reference page with its reason, whatever retrieval ranked", () => {
    const ref = page("ref", "S6.01");
    const scope = rankScope(input({ forced: [{ page: ref, role: "reference", reason: "the target refers to S6.01" }], hitLists: [] }));
    const got = scope.pages.find((p) => p.pageId === "ref")!;
    expect(got).toMatchObject({ role: "reference", visual: true, reason: "the target refers to S6.01" });
  });

  it("puts an element's pages in the scope and its mark's chunks first", () => {
    const e = page("e", "S2.105");
    const scope = rankScope(
      input({
        sides: [],
        elementPages: [e],
        targetChunks: [chunk("m", "e"), chunk("other", "e")],
        elementChunkIds: new Set(["m"]),
        hitLists: [],
      }),
    );
    expect(scope.pages[0]).toMatchObject({ pageId: "e", role: "element" });
    expect(scope.pages[0]!.crops[0]!.chunkId).toBe("m");
  });

  it("says which matched pages the cap left out, and why", () => {
    const many = new Map<string, CandidateChunk>();
    const pages = new Map<string, CandidatePage>();
    const list: string[] = [];
    for (let i = 0; i < 80; i++) {
      many.set(`h${i}`, chunk(`h${i}`, `p${i}`));
      pages.set(`p${i}`, page(`p${i}`, `S${i}`));
      list.push(`h${i}`);
    }
    const scope = rankScope(input({ chunks: many, pages, hitLists: [list], hitChecks: ["C01"] }));
    const capped = scope.omitted.filter((o) => /cap/.test(o.reason));
    expect(capped.length).toBeGreaterThan(0);
    expect(capped[0]!.reason).toMatch(/C01/);
    expect(scope.omitted.some((o) => /text only/.test(o.reason))).toBe(true);
  });

  it("gives every related page a reason naming the check that found it", () => {
    const scope = rankScope(input({ hitChecks: ["C01"] }));
    expect(scope.pages.find((p) => p.pageId === "r1")!.reason).toMatch(/C01/);
  });
});

describe("withDrawingSlots", () => {
  it("gives a sheet whose words are drawn as lines its full close-ups, aimed at the drawing and priced", () => {
    // Victaulic S1.1A: one text piece (its notes), so one close-up, and the step of RFI 003 never legible.
    const drawn = page("s11a", "S1.1A", { drawnText: true });
    const scope = rankScope(input({ sides: [{ label: "S1.1A", pages: [drawn] }], targetChunks: [chunk("notes", "s11a")], hitLists: [] }));
    const got = scope.pages.find((p) => p.pageId === "s11a")!;
    const perPage = RFI_REVIEW_DEPTHS.standard.cropsPerPage;
    expect(got.crops.map((c) => c.chunkId)).toEqual(["notes", ...Array.from({ length: perPage - 1 }, (_, i) => `drawing:${i + 1}`)]);
    expect(got.crops.slice(1).every((c) => c.drawing && c.bbox === null)).toBe(true);
    const est = estimateReview(scope, settings(), () => 1);
    expect(est.imageParts).toBe(scope.pages.filter((p) => p.visual).reduce((n, p) => n + 1 + p.crops.length, 0));
    // A sheet with readable text is unchanged, and no slot is ever added past the depth's cap.
    expect(withDrawingSlots({}, [], 3)).toEqual([]);
    expect(withDrawingSlots({ drawnText: true }, cropAnchors(["a", "b", "c"].map((id) => ({ ...chunk(id, "p"), score: 1 })), 3), 3)).toHaveLength(3);
  });

  it("does not spend a picture sheet's close-ups on OCR'd note strips most of the sheet wide", () => {
    // The 26 Nov paid run: S1.1A's three slots went to 2189x498, 2022x553 and 2359x375 notes strips.
    const strip = (id: string, width: number, height: number) => ({ chunkId: id, bbox: { x: 0, y: 0, width, height } });
    const s11a = { drawnText: true, pdfWidth: 2592, pdfHeight: 1728 };
    const got = withDrawingSlots(s11a, [strip("n1", 2189, 498), strip("n2", 2022, 553), strip("tag", 300, 200)], 3);
    expect(got.map((c) => c.chunkId)).toEqual(["tag", "drawing:1", "drawing:2"]);
    // A sheet with a text layer keeps its pieces, whatever their size.
    expect(withDrawingSlots({ pdfWidth: 2592, pdfHeight: 1728 }, [strip("n1", 2189, 498)], 3)).toHaveLength(1);
  });
});

describe("withGridSlots", () => {
  it("gives the named sheets of a grid review their free close-ups for the grid strips, priced", () => {
    // Victaulic RFI 007: A1.3's one close-up went to its bottom string; the grids disagree down its right edge.
    const a13 = page("a13", "A1.3");
    const scope = rankScope(input({
      sides: [{ label: "A1.3", pages: [a13] }],
      targetChunks: [chunk("bottom", "a13"), chunk("near", "x")],
      hitLists: [["near"]],
      gridAsked: true,
    }));
    const perPage = RFI_REVIEW_DEPTHS.standard.cropsPerPage;
    const got = scope.pages.find((p) => p.pageId === "a13")!;
    expect(got.crops.map((c) => c.chunkId)).toEqual(["bottom", ...Array.from({ length: perPage - 1 }, (_, i) => `grid:${i + 1}`)]);
    expect(got.crops.slice(1).every((c) => c.grid && c.bbox === null)).toBe(true);
    // A related sheet keeps its text close-ups; without a grid question nothing changes.
    expect(scope.pages.find((p) => p.pageId === "x")?.crops.some((c) => c.grid) ?? false).toBe(false);
    const plain = rankScope(input({ sides: [{ label: "A1.3", pages: [a13] }], targetChunks: [chunk("bottom", "a13")], hitLists: [] }));
    expect(plain.pages[0]!.crops.map((c) => c.chunkId)).toEqual(["bottom"]);
    const est = estimateReview(scope, settings(), () => 1);
    expect(est.imageParts).toBe(scope.pages.filter((p) => p.visual).reduce((n, p) => n + 1 + p.crops.length, 0));
    expect(withGridSlots(cropAnchors(["a", "b", "c"].map((id) => ({ ...chunk(id, "p"), score: 1 })), 3), 3)).toHaveLength(3);
  });
});

describe("cropAnchors", () => {
  it("crops around the best chunks with a box, never a grid-extent or boxless chunk", () => {
    const anchors = cropAnchors(
      [
        { ...chunk("a", "t"), score: 0.1 },
        { ...chunk("b", "t"), score: 0.3 },
        { ...chunk("g", "t", { kind: "gridmarks" }), score: 0.9 },
        { ...chunk("n", "t", { bbox: null }), score: 0.8 },
      ],
      3,
    );
    expect(anchors.map((a) => a.chunkId)).toEqual(["b", "a"]);
  });
});

describe("scopeHash", () => {
  const scope = rankScope(input());
  const base = scopeHash(scope, ["G01", "C01"], "standard");

  it("is stable for the same scope, whatever order the checks were listed in", () => {
    expect(scopeHash(scope, ["C01", "G01"], "standard")).toBe(base);
  });

  it("changes when the checks, the pages or the chunks change", () => {
    expect(scopeHash(scope, ["G01"], "standard")).not.toBe(base);
    expect(scopeHash({ ...scope, pages: scope.pages.slice(1) }, ["G01", "C01"], "standard")).not.toBe(base);
    expect(scopeHash({ ...scope, chunks: scope.chunks.slice(1) }, ["G01", "C01"], "standard")).not.toBe(base);
  });

  it("does not depend on the order a JSON column hands the settings back in", () => {
    expect(scopeHash(scope, ["G01"], "standard", { model: "a", limits: { b: 1, a: 2 } })).toBe(
      scopeHash(scope, ["G01"], "standard", { limits: { a: 2, b: 1 }, model: "a" }),
    );
  });

  it("changes when the model or limits change", () => {
    expect(scopeHash(scope, ["G01", "C01"], "standard", { model: "a" })).not.toBe(scopeHash(scope, ["G01", "C01"], "standard", { model: "b" }));
  });
});

const settings = (over: Partial<EstimateSettings> = {}): EstimateSettings => ({
  provider: "claude",
  model: "claude-sonnet-5",
  depth: "standard",
  maxInputTokens: 120_000,
  thinkingEffort: "medium",
  maxThinkingTokens: null,
  checkCount: 3,
  pricingVersion: "test rates",
  priced: true,
  planning: { tokens: 12, costUsd: 0.001 },
  ...over,
});

describe("estimateReview", () => {
  it("prices stored token counts and images as a range", () => {
    const scope = rankScope(input());
    const est = estimateReview(scope, settings(), (row) => row.inputTokens / 1e6 + row.outputTokens / 1e5);
    expect(est.modelCalls).toBe(3);
    expect(est.costLowUsd!).toBeLessThan(est.costUsd!);
    expect(est.costHighUsd!).toBeGreaterThan(est.costUsd!);
    expect(est).toMatchObject({ model: "claude-sonnet-5", provider: "claude", pricingVersion: "test rates", planningTokens: 12 });
    const visual = scope.pages.filter((p) => p.visual);
    const pairs = visual.length >= 2 ? 2 * RFI_REVIEW_DEPTHS.standard.pairWindows : 0;
    expect(est.imageParts).toBe(visual.reduce((n, p) => n + 1 + p.crops.length, 0) + pairs);
  });

  it("gives a Gemini thinking LEVEL its uncapped headroom on the high end", () => {
    // Gemini 4 Neon at medium wrote ~41k output tokens on a review priced for ~11k.
    const scope = rankScope(input());
    const out = (row: { outputTokens: number }) => row.outputTokens;
    const claude = estimateReview(scope, settings({ thinkingEffort: "medium" }), out);
    const level = estimateReview(scope, settings({ provider: "gemini", model: "models/gemini-4-neon", thinkingEffort: "medium" }), out);
    const budget = estimateReview(scope, settings({ provider: "gemini", model: "gemini-2.5-pro", thinkingEffort: "medium" }), out);
    expect(level.costHighUsd! - claude.costHighUsd!).toBe((16384 - 4096) * claude.modelCalls);
    expect(budget.costHighUsd).toBe(claude.costHighUsd);
    expect(level.costLowUsd).toBe(claude.costLowUsd);
  });

  it("prices batch mode at half, and says it is slower", () => {
    const cost = (row: { inputTokens: number; outputTokens: number }) => row.inputTokens / 1e6 + row.outputTokens / 1e5;
    const direct = estimateReview(rankScope(input()), settings(), cost);
    const batch = estimateReview(rankScope(input()), settings({ useBatch: true }), cost);
    expect(batch.costUsd).toBeCloseTo(direct.costUsd! / 2);
    expect(batch.costHighUsd).toBeCloseTo(direct.costHighUsd! / 2);
    expect(batch.inputTokens).toBe(direct.inputTokens);
    expect(batch.assumptions.join(" ")).toMatch(/batch mode: half price/);
    expect(direct.assumptions.join(" ")).not.toMatch(/batch/);
  });

  it("leaves an unknown price unknown rather than quoting a guess", () => {
    const est = estimateReview(rankScope(input()), settings({ priced: false, planning: { tokens: 0, costUsd: null } }), () => 1);
    expect(est.costUsd).toBeNull();
    expect(est.costLowUsd).toBeNull();
    expect(est.costHighUsd).toBeNull();
    expect(est.planningCostUsd).toBeNull();
    expect(est.pricingVersion).toMatch(/unknown/);
  });

  it("a thinking ceiling moves the high end, not the low end", () => {
    const cost = (row: { outputTokens: number }) => row.outputTokens;
    const low = estimateReview(rankScope(input()), settings({ maxThinkingTokens: 1024 }), cost);
    const high = estimateReview(rankScope(input()), settings({ maxThinkingTokens: 32_000 }), cost);
    expect(high.costHighUsd!).toBeGreaterThan(low.costHighUsd!);
    expect(high.costLowUsd).toBe(low.costLowUsd);
  });

  it("splits discovery into more calls when the input limit is small, up to the depth's cap", () => {
    const big = new Map<string, CandidateChunk>();
    const list: string[] = [];
    for (let i = 0; i < 60; i++) {
      big.set(`h${i}`, chunk(`h${i}`, "r1", { tokenCount: 3000 }));
      list.push(`h${i}`);
    }
    const scope = rankScope(input({ chunks: big, hitLists: [list] }));
    const wide = estimateReview(scope, settings({ maxInputTokens: 400_000 }), () => 0);
    const narrow = estimateReview(scope, settings({ maxInputTokens: 20_000 }), () => 0);
    expect(wide.modelCalls).toBe(3);
    expect(narrow.modelCalls).toBe(RFI_REVIEW_DEPTHS.standard.maxBatches + 2);
    expect(narrow.assumptions.join(" ")).toMatch(/partial/);
  });

  it("prices side-by-side pairs only when two sheets are rendered", () => {
    const one = estimateReview(rankScope(input({ hitLists: [] })), settings(), () => 0);
    expect(one.imageParts).toBe(1 + (rankScope(input({ hitLists: [] })).pages[0]?.crops.length ?? 0));
  });

  it("grows with the evidence it has to read", () => {
    const small = estimateReview(rankScope(input({ hitLists: [] })), settings(), () => 0);
    const large = estimateReview(rankScope(input()), settings(), () => 0);
    expect(large.inputTokens).toBeGreaterThan(small.inputTokens);
  });
});

describe("comparability", () => {
  const run = { target: { type: "sheet", value: "S2.105" }, checkIds: ["G01", "C01"], sourceRevisions: { d: 1 }, complete: true };

  it("says outright when two runs are like for like — and that cost says nothing about findings", () => {
    const got = comparability(run, { ...run, checkIds: ["C01", "G01"] });
    expect(got).toMatchObject({ sameTarget: true, sameChecks: true, sameRevisions: true, sameCoverage: true });
    expect(got.caveats[0]).toMatch(/says nothing/);
  });

  it("names each thing that differs", () => {
    const got = comparability(run, { ...run, sourceRevisions: { d: 2 }, complete: false });
    expect(got.caveats.join(" ")).toMatch(/drawings changed/);
    expect(got.caveats.join(" ")).toMatch(/partial/);
  });

  it("never shows a percentage of nothing, nor a difference with an unknown", () => {
    expect(costDifference(0, 1)).toEqual({ usd: 1, percent: null });
    expect(costDifference(null, 1)).toEqual({ usd: null, percent: null });
    expect(costDifference(2, 3)).toEqual({ usd: 1, percent: 50 });
  });
});

describe("staleReason", () => {
  const scope = rankScope(input());
  const docs = new Set(scope.pages.map((p) => p.documentId));
  const chunks = new Set(scope.chunks.map((c) => c.chunkId));

  it("is null while every document and chunk is still live", () => {
    expect(staleReason(scope, { documentIds: docs, chunkIds: chunks })).toBeNull();
  });

  it("names a revised or excluded document", () => {
    const gone = new Set([...docs].slice(1));
    expect(staleReason(scope, { documentIds: gone, chunkIds: chunks })).toMatch(/revised/);
  });

  it("names a document whose revision number moved", () => {
    const id = [...docs][0]!;
    expect(staleReason(scope, { documentIds: docs, chunkIds: chunks, revisions: new Map([[id, 2]]) }, { [id]: 1 })).toMatch(/new revision/);
  });

  it("names re-processed evidence", () => {
    expect(staleReason(scope, { documentIds: docs, chunkIds: new Set() })).toMatch(/re-processed/);
  });
});

describe("reviewIsActive", () => {
  const now = new Date("2026-09-29T12:00:00Z");
  const run = (status: "queued" | "running" | "ready", beat: number) => ({
    status,
    createdAt: new Date(now.getTime() - 3_600_000),
    startedAt: new Date(now.getTime() - 3_600_000),
    heartbeatAt: new Date(now.getTime() - beat),
  });

  it("is live while the heartbeat is fresh, however long the run has taken", () => {
    expect(reviewIsActive(run("running", 5_000), now)).toBe(true);
  });

  it("is dead once the heartbeat goes quiet", () => {
    expect(reviewIsActive(run("running", STALE_REVIEW_MS + 1), now)).toBe(false);
  });

  it("is never active once finished", () => {
    expect(reviewIsActive(run("ready", 0), now)).toBe(false);
  });
});

describe("titleReferences", () => {
  it("reads a drawing the notes defer to by title, with the discipline named before it", () => {
    const note = "2. REFER TO ARCHITECTURAL SLAB DIMENSIONAL CONTROL PLAN FOR ALL SLAB\nEDGE AND OPENING DIMENSIONS NOT SHOWN, TYPICAL.";
    expect(titleReferences(note)).toEqual([{ title: "SLAB DIMENSIONAL CONTROL PLAN", discipline: "architectural" }]);
    expect(titleReferences("SEE FOUNDATION PLAN; refer to pile cap schedule")).toEqual([
      { title: "FOUNDATION PLAN", discipline: null },
      { title: "PILE CAP SCHEDULE", discipline: null },
    ]);
  });

  it("ignores a pointer that names no drawing", () => {
    for (const text of [
      "TOP OF CONCRETE = SEE PLAN",
      "SEE KEY PLAN",
      "REFER TO ARCHITECTURAL DRAWINGS AND DETAILS FOR DIMENSIONAL CONTROL OF MASONRY",
      "SEE STRUCTURAL GENERAL NOTES",
      "SEE 5/S-501",
      // a whole discipline's set, not one titled drawing
      "SEE ELECTRICAL PLANS FOR ALL CONDUIT",
      "COORDINATE SLEEVES, SEE ENGINEERING PLANS",
      "SEE MEP PLANS",
    ]) {
      expect(titleReferences(text), text).toEqual([]);
    }
    // ...while a titled drawing of that discipline still counts.
    expect(titleReferences("SEE ELECTRICAL SITE PLAN")).toEqual([{ title: "SITE PLAN", discipline: "electrical" }]);
  });

  it("calls a drawing of a discipline with no sheets in the project not uploaded", () => {
    const ref = { title: "SLAB DIMENSIONAL CONTROL PLAN", discipline: "architectural" };
    expect(disciplineNotUploaded(ref, [{ discipline: "structural" }])).toBe(true);
    expect(disciplineNotUploaded(ref, [{ discipline: "structural" }, { discipline: "architectural" }])).toBe(false);
    expect(disciplineNotUploaded({ title: "FOUNDATION PLAN", discipline: null }, [{ discipline: "structural" }])).toBe(false);
  });
});

describe("titleMentions", () => {
  const title = "SLAB DIMENSIONAL CONTROL PLAN";
  it("tells a pointer, a sheet-index line and the drawing's own title apart", () => {
    expect(titleMentions("REFER TO ARCHITECTURAL SLAB DIMENSIONAL CONTROL PLAN FOR ALL", title)).toEqual([{ kind: "reference" }]);
    expect(titleMentions("A2.10 SLAB DIMENSIONAL CONTROL PLAN - LEVEL 2", title)).toEqual([{ kind: "index", sheet: "A2.10" }]);
    expect(titleMentions("Slab Dimensional\nControl Plan - Level 2 Sheet Title", title)).toEqual([{ kind: "title" }]);
  });
});

describe("missingViews", () => {
  it("names the sheet kind a question needs and the plan lacks", () => {
    expect(missingViews(["F04", "C03"], new Set(["plan"]), "")).toEqual([{ checkId: "F04", kind: "schedule" }]);
    expect(missingViews(["F04"], new Set(["plan", "schedule"]), "")).toEqual([]);
  });

  it("counts a schedule the plan prints, never one it only points at", () => {
    expect(missingViews(["F04"], new Set(["plan"]), "FDN-PIER SCHEDULE\nMARK SIZE")).toEqual([]);
    expect(missingViews(["F04"], new Set(["plan"]), "FOR PILE CAPS SEE SCHEDULE ON S3.100")).toEqual([
      { checkId: "F04", kind: "schedule" },
    ]);
  });

  it("asks nothing of a question answered on plans alone", () => {
    expect(missingViews(["G01", "C03", "B01", "FL01"], new Set(), "")).toEqual([]);
  });
});

describe("titleReferences on a second set", () => {
  it("does not read two notes run together as a title, nor a one-letter word", () => {
    expect(titleReferences("CIVIL WALL SEE PLAN")).toEqual([]);
    expect(titleReferences("CIVIL B SEE PLAN")).toEqual([]);
    expect(titleReferences("ARCH SEE PLAN")).toEqual([]);
  });

  it("matches an abbreviated title against the sheet's full one", () => {
    expect(titleReferences("SEE COL SCHEDULE")).toEqual([{ title: "COL SCHEDULE", discipline: null }]);
    expect(titleMentions("COLUMN SCHEDULE", "COL SCHEDULE")).toEqual([{ kind: "title" }]);
  });
});

describe("reviewIsActive asks the queue about a queued review", () => {
  const planned = new Date("2026-10-21T10:00:00Z");
  const run = { status: "queued" as const, createdAt: planned, startedAt: null, heartbeatAt: null };
  const hourLater = new Date(planned.getTime() + 60 * 60 * 1000);

  it("keeps a review waiting its turn alive, however long ago it was planned", () => {
    expect(reviewIsActive(run, hourLater, { state: "waiting", processedOn: null })).toBe(true);
    expect(reviewIsActive(run, hourLater, { state: "active", processedOn: hourLater.getTime() })).toBe(true);
  });

  it("calls it dead when its job is gone or failed, and uses time when the queue was not asked", () => {
    expect(reviewIsActive(run, hourLater, null)).toBe(false);
    expect(reviewIsActive(run, hourLater, { state: "failed", processedOn: 1 })).toBe(false);
    expect(reviewIsActive(run, hourLater)).toBe(false);
    expect(reviewIsActive(run, new Date(planned.getTime() + 60_000))).toBe(true);
  });

  it("judges a running review by its heartbeat, as before", () => {
    const beat = new Date(hourLater.getTime() - 30_000);
    expect(reviewIsActive({ ...run, status: "running", heartbeatAt: beat }, hourLater, null)).toBe(true);
  });
});

describe("detail titles of the library element", () => {
  it("reads an element's title words exactly as the worker does (shared fixture)", async () => {
    const { readFileSync } = await import("node:fs");
    const { elementTitleWords } = await import("./rfiReviewRules.js");
    const fixture = JSON.parse(readFileSync(new URL("../../../packages/shared/fixtures/element-title-words.json", import.meta.url), "utf8"));
    for (const c of fixture.cases) expect(elementTitleWords(c.name), c.name).toEqual(c.words);
  });

  it("knows a detail title from a pointer, a note or a plan title", async () => {
    const { elementTitleWords, titlesElement } = await import("./rfiReviewRules.js");
    const pit = elementTitleWords("Elevator pits");
    expect(titlesElement("WATERPROOFING\nELEVATOR PIT DETAIL\nSCALE: 3/4\" = 1'-0\"", pit)).toBe(true);
    expect(titlesElement("SECTION DETAIL @ ELEVATOR PIT", pit)).toBe(true);
    expect(titlesElement("SEE ELEVATOR PIT DETAIL", pit)).toBe(false);
    expect(titlesElement("PROVIDE LADDER, LIGHTING AND SUMP PUMP AT ELEVATOR PIT DETAIL AREA PER ARCH", pit)).toBe(false);
    expect(titlesElement("ELEVATOR PIT WATERPROOFING", pit)).toBe(false); // no DETAIL or SECTION
    expect(titlesElement("LEVEL 2 - FOUNDATION PLAN", elementTitleWords("Levels / elevations"))).toBe(false);
    expect(titlesElement("TYPICAL PIER CAP DETAIL", elementTitleWords("Pile caps"))).toBe(true);
  });

  it("renders a related page carrying the element's detail past the picture budget (Leland RFI 007)", async () => {
    const { rankScope, TITLED_EXTRA_PAGES } = await import("./rfiReviewRules.js");
    const page = (id: string, n: number) => ({ pageId: id, documentId: "d", pageNumber: n, combinedPageNumber: n, sheetNumber: id.toUpperCase(), discipline: "structural", pdfWidth: 3456, pdfHeight: 2592 });
    const chunk = (id: string, pageId: string, text: string) => ({ chunkId: id, pageId, kind: "text", text, bbox: { x: 1, y: 1, width: 100, height: 50 }, tokenCount: 10 });
    const named = Array.from({ length: 9 }, (_, i) => page(`n${i}`, i + 1)); // more than the standard budget of 8
    const s400 = page("s4.00", 73);
    const chunks = new Map([
      ["t1", chunk("t1", "s4.00", "ELEVATOR PIT DETAIL\nSCALE: 3/4\" = 1'-0\"")],
      ["x1", chunk("x1", "x", "SEE ELEVATOR PIT DETAIL")],
    ]);
    const pages = new Map([["s4.00", s400], ["x", page("x", 80)]]);
    const input = {
      depth: "standard" as const,
      sides: [{ label: "S2.20", pages: named }],
      targetChunks: [], hitLists: [["x1"]], chunks, pages,
    };
    const without = rankScope(input);
    expect(without.pages.some((p) => p.pageId === "s4.00")).toBe(false);
    const withName = rankScope({ ...input, elementName: "Elevator pits" });
    const s4 = withName.pages.find((p) => p.pageId === "s4.00")!;
    expect(s4.visual).toBe(true);
    expect(s4.crops.map((c) => c.chunkId)).toEqual(["t1"]);
    expect(s4.reason).toContain("detail titled with Elevator pits");
    expect(withName.pages.find((p) => p.pageId === "x")?.visual ?? false).toBe(false); // a pointer earns nothing
    expect(TITLED_EXTRA_PAGES).toBe(2);
  });
});

describe("pointedSheets", () => {
  // Victaulic: S1.1D sends base plates to S3.2; the piers element names "base plate larger than pedestal".
  const sheets = new Map([["S32", ["p32"]], ["S01", ["p01"]], ["S31", ["p31"]], ["S35", ["p35"]]]);
  const wanted = pointerWords("Piers / pedestals Column pedestals, pier caps above footings Size, height, anchor bolt pattern fit Base plate larger than pedestal; T.O. pedestal vs grout bed thickness");
  const s11d = { from: "S1.1D", text: "1. FOR GENERAL NOTES SEE S0.1\nINDICATES FOOTING STEP, SEE 8/S3.1.\nIDICATES COLUMN BASE PLATE, SEE S3.2." };

  it("follows a note that sends the element's own words to a sheet", () => {
    const got = pointedSheets([s11d], wanted, sheets, new Set(["S35"]));
    expect(got.map((r) => r.sheet)).toEqual(["S32"]);
    expect(got[0]!.words.sort()).toEqual(["base", "column", "plate"]);
  });

  it("ignores pointers for something else, and the sheet under review", () => {
    expect(pointedSheets([{ from: "S1.1D", text: "GENERAL NOTES SEE S0.1\nFOOTING STEP, SEE 8/S3.1" }], wanted, sheets, new Set())).toEqual([]);
    expect(pointedSheets([s11d], wanted, sheets, new Set(["S32"]))).toEqual([]);
    expect(pointedSheets([{ from: "x", text: "COLUMN BASE PLATE, SEE S9.9" }], wanted, sheets, new Set())).toEqual([]);
  });
});

describe("detailCallers", () => {
  // Navy tower: A-541's landing detail is called out only on A-403; A-424 is picked and calls out A-543.
  const a541 = { pageId: "p541", sheet: "A-541", text: "1 1/2\"\nA4\nMETAL PAN STAIR LANDING ANCHOR AT WALL\nC1\nDOOR HEAD - ELEVATOR\nB2\nTYPICAL PAN STAIR NOSING" };
  const a424 = { pageId: "p424", sheet: "A-424", text: "STAIR SECTION\nB3\nA-543" };
  const a403 = { pageId: "p403", sheet: "A-403", text: "14 EQ RISERS\n8' - 0\"\nA4\nSim\nA-541" };
  const a401 = { pageId: "p401", sheet: "A-401", text: "C1\nA-541\nB2\nA-541" };
  const element = "Concrete-filled metal pan stairs";
  const picked = new Set(["p541", "p424"]);

  it("adds the sheet that calls out a picked sheet's detail of the element", () => {
    expect(detailCallers([a541, a424, a403, a401], picked, element)).toEqual([{ pageId: "p403", from: "A-541", details: ["A4/A-541"] }]);
  });

  it("adds nothing when a picked sheet calls it out, or the callout is to another sheet or detail", () => {
    expect(detailCallers([a541, { ...a424, text: "A4\nA-541" }, a403], picked, element)).toEqual([]);
    expect(detailCallers([a541, a424, { ...a403, text: "A4\nA-541.1 A4 / A-5410 A14 A-541" }, a401], picked, element)).toEqual([]);
    expect(detailCallers([a541, a424, a403], picked, null)).toEqual([]);
  });

  it("stops at two sheets, the ones calling out most first", () => {
    const more = ["a", "b", "c"].map((id) => ({ pageId: id, sheet: id, text: "A4 / A-541" }));
    expect(detailCallers([a541, ...more], picked, element).map((c) => c.pageId)).toEqual(["a", "b"]);
  });
});

describe("a named RFI read together", () => {
  const cost = (row: { inputTokens: number; outputTokens: number }) => row.inputTokens / 1e6 + row.outputTokens / 1e5;

  it("prices one reading of the evidence the elements share, not one each", () => {
    const scope = rankScope(input());
    const one = estimateReview(scope, settings(), cost);
    const parts = Array.from({ length: 7 }, () => ({ scope, checkCount: 3, estimate: one }));
    const got = estimateSharedReading(parts, settings(), cost);
    expect(got.separateLowUsd).toBeCloseTo(7 * one.costLowUsd!);
    expect(got.separateHighUsd).toBeCloseTo(7 * one.costHighUsd!);
    // Seven elements over identical sheets: the reading is paid once; each element's
    // reasoning and verification are still its own.
    expect(got.costLowUsd!).toBeLessThan(got.separateLowUsd! * 0.65);
    expect(got.costHighUsd!).toBeLessThan(got.separateHighUsd! * 0.65);
    expect(got.costLowUsd!).toBeGreaterThan(one.costLowUsd!);
  });

  it("never prices the shared reading above reading alone, and keeps an unknown price unknown", () => {
    const scope = rankScope(input());
    const one = estimateReview(scope, settings(), cost);
    const single = estimateSharedReading([{ scope, checkCount: 3, estimate: one }], settings(), cost);
    expect(single.costHighUsd!).toBeLessThanOrEqual(one.costHighUsd! + 1e-9);
    const unknown = estimateSharedReading([{ scope, checkCount: 3, estimate: { costLowUsd: null, costHighUsd: null } }], settings(), cost);
    expect(unknown.costLowUsd).toBeNull();
  });
});


describe("the related-pages search stays on the review's floor", () => {
  // UT Law: a review of S2.105 (Level 5) read A3.01-A3.08 through the library search and raised
  // "S2.105's overall differs from A3.05's" — A3.05 is the Level 6 plan.
  const floorsOf = new Map([
    ["t", { levels: ["LEVEL 5"], kind: "plan" }],
    ["l5", { levels: ["LEVEL 5"], kind: "plan" }],
    ["l6", { levels: ["LEVEL 6"], kind: "plan" }],
    ["many", { levels: ["LEVEL 2", "LEVEL 5", "LEVEL 9"], kind: "enlarged_plan" }],
    ["sec", { levels: [], kind: "section" }],
    ["ref6", { levels: ["LEVEL 6"], kind: "plan" }],
  ]);
  const pages = new Map(["t", "l5", "l6", "many", "sec", "ref6"].map((id) => [id, page(id, id.toUpperCase())]));
  const chunks = new Map(["l5", "l6", "many", "sec", "ref6"].map((id) => [`c-${id}`, chunk(`c-${id}`, id)]));
  chunks.set("c-t", chunk("c-t", "t"));
  const base = (over: Partial<RankInput> = {}): RankInput => ({
    depth: "standard",
    sides: [{ label: "S2.105", pages: [pages.get("t")!] }],
    targetChunks: [chunks.get("c-t")!],
    hitLists: [["c-l6", "c-l5", "c-many", "c-sec"]],
    hitChecks: ["Grid lines: Location"],
    chunks,
    pages,
    floorsOf,
    ...over,
  });

  it("knows the floors a named plan draws, and none for a named section", () => {
    expect([...targetFloors([{ pageId: "t" }], floorsOf)]).toEqual(["LEVEL 5"]);
    expect(targetFloors([{ pageId: "sec" }], floorsOf).size).toBe(0);
    expect(targetFloors([{ pageId: "t" }], undefined).size).toBe(0);
  });

  it("calls a plan off-floor only when it draws none of this review's floors", () => {
    const here = new Set(["LEVEL 5"]);
    expect(offFloorPage(floorsOf.get("l6"), here)).toBe(true);
    expect(offFloorPage(floorsOf.get("l5"), here)).toBe(false);
    expect(offFloorPage(floorsOf.get("many"), here)).toBe(false);
    expect(offFloorPage(floorsOf.get("sec"), here)).toBe(false);
    expect(offFloorPage({ levels: [], kind: "plan" }, here)).toBe(false);
    expect(offFloorPage(floorsOf.get("l6"), new Set())).toBe(false);
  });

  it("leaves another floor's plan out of what the search found, and says so", () => {
    const scope = rankScope(base());
    const ids = scope.pages.map((p) => p.pageId);
    expect(ids).toEqual(expect.arrayContaining(["t", "l5", "many", "sec"]));
    expect(ids).not.toContain("l6");
    expect(scope.chunks.map((c) => c.chunkId)).not.toContain("c-l6");
    expect(scope.omitted).toContainEqual({ sheetNumber: "L6", reason: expect.stringMatching(/plan of LEVEL 6, not LEVEL 5/) });
  });

  it("keeps a sheet the target refers to, whatever its floor, and changes nothing without floors", () => {
    const forced = [{ page: pages.get("ref6")!, role: "reference" as const, reason: "the target refers to REF6" }];
    expect(rankScope(base({ forced, hitLists: [["c-ref6"]] })).pages.map((p) => p.pageId)).toContain("ref6");
    expect(rankScope(base({ floorsOf: undefined })).pages.map((p) => p.pageId)).toContain("l6");
  });

  it("lets a person who names a Level 6 plan too review both floors", () => {
    const sides = [{ label: "S2.105", pages: [pages.get("t")!] }, { label: "A3.05", pages: [pages.get("ref6")!] }];
    expect(rankScope(base({ sides })).pages.map((p) => p.pageId)).toContain("l6");
  });
});
