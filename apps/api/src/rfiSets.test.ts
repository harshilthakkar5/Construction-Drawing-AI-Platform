import { describe, expect, it } from "vitest";
import { RFI_SETTINGS_DEFAULTS, sheetTitleFrom } from "@cdip/shared";
import { buildLibrary, library, questionIdsOf, resolveLibraryChoice } from "./rfiLibrary.js";
import { changedElements, pricedChecks, setCost, setPlanRequest, typicalScope } from "./rfiSets.js";
import { estimateReview } from "./rfiReviewRules.js";

const { file, version } = library();
const mine = [{ id: "11111111-1111-4111-8111-111111111111", packageId: "03", name: "Helical piles" }];
const lib = buildLibrary(file, version, [], mine);
const review = RFI_SETTINGS_DEFAULTS.review;

describe("a project's own element", () => {
  it("sits in its package after the library's, with the universal questions", () => {
    const pkg = lib.packages.find((p) => p.id === "03")!;
    const el = pkg.elements.at(-1)!;
    expect([el.id, el.name, el.custom]).toEqual([mine[0]!.id, "Helical piles", true]);
    expect(el.questions.length).toBe(file.universal.length);
    expect(el.questions[0]!.text).toContain("Helical piles");
  });

  it("takes questions and resolves for a review like a library element", () => {
    const customs = [{ id: "c1", elementId: mine[0]!.id, parentId: null, category: null, text: "Helix diameter?" }];
    expect(questionIdsOf(file, mine[0]!.id, customs, mine)?.has("c1")).toBe(true);
    expect(questionIdsOf(file, mine[0]!.id, customs)).toBeNull();
    const scope = resolveLibraryChoice(file, customs, mine[0]!.id, ["c1"], mine);
    expect(scope.element.name).toBe("Helical piles");
    expect(scope.questions.map((q) => q.text)).toEqual(["Helix diameter?"]);
  });

  it("is dropped when its package is not the library's", () => {
    const stray = buildLibrary(file, version, [], [{ id: "x", packageId: "99", name: "Stray" }]);
    expect(stray.packages.flatMap((p) => p.elements).some((e) => e.id === "x")).toBe(false);
  });
});

describe("setPlanRequest (one element of a named RFI)", () => {
  const grids = lib.packages[0]!.elements[0]!;

  it("asks the chosen questions over one sheet, or the sheets compared", () => {
    const one = setPlanRequest(["S2.30-B"], { elementId: grids.id, questionIds: ["CE-01-01-Q01"] }, lib, review, false);
    expect(one.target).toEqual({ type: "sheet", value: "S2.30-B" });
    expect(one.checkIds).toEqual(["G01"]);
    expect(one.library).toEqual({ elementId: grids.id, questionIds: ["CE-01-01-Q01"] });
    const two = setPlanRequest(["S2.30-B", "A2.30"], { elementId: grids.id, questionIds: ["CE-01-01-Q01"] }, lib, review, false);
    expect(two.target).toEqual({ type: "compare", values: ["S2.30-B", "A2.30"] });
  });

  it("sends a thinking ceiling only where the model honours one", () => {
    const capped = { ...review, maxThinkingTokens: 4000 };
    const item = { elementId: grids.id, questionIds: ["CE-01-01-Q01"] };
    expect(setPlanRequest(["S1"], item, lib, capped, false)).not.toHaveProperty("maxThinkingTokens");
    expect(setPlanRequest(["S1"], item, lib, capped, true).maxThinkingTokens).toBe(4000);
  });

  it("refuses an element or question that is not there", () => {
    expect(() => setPlanRequest(["S1"], { elementId: "nope", questionIds: ["q"] }, lib, review, false)).toThrow(/not in the library/);
    expect(() => setPlanRequest(["S1"], { elementId: grids.id, questionIds: ["CE-02-01-Q01"] }, lib, review, false)).toThrow(/no question/);
  });
});

describe("setCost", () => {
  it("sums the ranges, and is unknown as soon as one review is", () => {
    expect(setCost([{ costLowUsd: 0.1, costHighUsd: 0.3 }, { costLowUsd: 0.2, costHighUsd: 0.5 }])).toEqual({ costLowUsd: 0.1 + 0.2, costHighUsd: 0.8 });
    expect(setCost([{ costLowUsd: 0.1, costHighUsd: 0.3 }, null])).toEqual({ costLowUsd: null, costHighUsd: null });
    expect(setCost([])).toEqual({ costLowUsd: null, costHighUsd: null });
  });
});

describe("sheetTitleFrom", () => {
  it("takes the words after SHEET TITLE and drops the sheet number", () => {
    // Leland's title-block readings, as stored in pages.sheetRegionText.
    expect(sheetTitleFrom("SHEET NUMBER SHEET TITLE S8.02 CONCRETE COLUMN SCHEDULE - AREA B", "S8.02"))
      .toBe("CONCRETE COLUMN SCHEDULE - AREA B");
    expect(sheetTitleFrom("A N SHEET NUMBER SHEET TITLE A2.41-B BASEMENT 1 REFLECTED CEILING PLAN - AREA B © 2024 Kirksey", "A2.41-B"))
      .toBe("BASEMENT 1 REFLECTED CEILING PLAN - AREA B");
  });
  it("keeps the whole reading when the box has no SHEET TITLE label", () => {
    expect(sheetTitleFrom("S2.105\n FORMING PLAN -  LEVEL 5", "S2.105")).toBe("FORMING PLAN - LEVEL 5");
  });
});

describe("the quick price while choosing (typicalScope)", () => {
  const settings = (checkCount: number) => ({
    provider: "claude" as const, model: "claude-sonnet-5-5", depth: "standard" as const, maxInputTokens: 120_000,
    thinkingEffort: "low" as const, maxThinkingTokens: null, checkCount, pricingVersion: "t", priced: true,
    planning: { tokens: 0, costUsd: null },
  });
  const perMillion = ({ inputTokens, outputTokens }: { inputTokens: number; outputTokens: number }) => (inputTokens * 3 + outputTokens * 15) / 1e6;
  it("fills the depth's caps, so the price does not hang on which sheets were picked", () => {
    const scope = typicalScope("standard", 500);
    expect(scope.pages).toHaveLength(8);
    expect(scope.pages.every((p) => p.visual && p.crops.length === 3)).toBe(true);
    expect(scope.chunks).toHaveLength(48);
    expect(scope.chunks.every((c) => c.tokenCount === 500)).toBe(true);
  });
  it("a question costs a small part of what reading the sheets costs", () => {
    const scope = typicalScope("standard", 500);
    const base = estimateReview(scope, settings(pricedChecks(4, 0)), perMillion).costUsd!;
    const more = estimateReview(scope, settings(pricedChecks(4, 30)), perMillion).costUsd!;
    const perQuestion = (more - base) / 30;
    expect(perQuestion).toBeGreaterThan(0);
    expect(perQuestion * 20).toBeLessThan(base);
  });
  it("prices library questions at three to a check, as the planner does", () => {
    expect(pricedChecks(4, 0)).toBe(4);
    expect(pricedChecks(4, 1)).toBe(5);
    expect(pricedChecks(4, 6)).toBe(6);
  });
});

describe("changedElements (what an edit re-prices)", () => {
  const items = [{ elementId: "A", questionIds: ["a1", "a2"] }, { elementId: "B", questionIds: ["b1"] }];
  it("re-prices only an element whose questions changed or that was removed", () => {
    expect(changedElements(["S1"], items, ["S1"], [{ elementId: "A", questionIds: ["a2", "a1"] }])).toEqual(new Set(["B"]));
    expect(changedElements(["S1"], items, ["S1"], [{ elementId: "A", questionIds: ["a1"] }, items[1]!])).toEqual(new Set(["A"]));
  });
  it("re-prices everything when the sheets change", () => {
    expect(changedElements(["S1"], items, ["S1", "S2"], items)).toBe("all");
    expect(changedElements(["S1", "S2"], items, ["S2", "S1"], items)).toEqual(new Set());
  });
});
