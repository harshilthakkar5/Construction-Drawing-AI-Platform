import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import ExcelJS from "exceljs";
import { describe, expect, it } from "vitest";
import {
  RFI_CHECK_LABELS,
  RFI_REVIEW_CHECKS,
  compareAcrossNeeds,
  defaultQuestionIds,
  headingScore,
  libraryCatalogueIds,
  elementLevel,
  missingSheetKinds,
  suggestForElement,
  typicalFloors,
  suggestSheets,
  scheduleHeadings,
  scheduleSubject,
  type LibrarySheet,
  type RfiLibraryQuestionDto,
} from "@cdip/shared";
import { buildLibrary, library, questionIdsOf, resolveLibraryChoice, type CustomQuestionRow } from "./rfiLibrary.js";
import { readLibrary, tierOf } from "./rfiLibraryImport.js";

const { file, version } = library();
// The shipped library now has every element on; one switched off by hand
// keeps the "an element that is off stays hidden" rule tested.
const offFile = {
  ...file,
  elements: file.elements.map((e) => (e.id === "CE-01-04" ? { ...e, active: false } : e)),
  questions: file.questions.map((q) => (q.elementId === "CE-01-04" ? { ...q, active: false } : q)),
};

describe("the shipped library (the client's workbook)", () => {
  it("has every element and question on, the client's red rows included", () => {
    expect(file.elements.filter((e) => e.active)).toHaveLength(120);
    expect(file.questions.filter((q) => q.active && !q.added)).toHaveLength(572);
    expect(file.packages.filter((p) => !p.active)).toEqual([]);
  });

  it("carries the client's 18 Dec tiers: 191 primary (green), 197 tertiary (red), the rest secondary", () => {
    const n = (t: string) => file.questions.filter((q) => !q.added && q.tier === t).length;
    expect([n("primary"), n("secondary"), n("tertiary")]).toEqual([191, 184, 197]);
  });

  it("has unique ids and no question outside an element", () => {
    const ids = [...file.elements, ...file.questions, ...file.universal].map((x) => x.id);
    expect(new Set(ids).size).toBe(ids.length);
    const elements = new Set(file.elements.map((e) => e.id));
    expect(file.questions.filter((q) => !elements.has(q.elementId))).toEqual([]);
  });

  it("links only real catalogue questions and code checks, and every original question is reachable", () => {
    const catalogue = new Set<string>(RFI_REVIEW_CHECKS.map((c) => c.id));
    const linked = [...file.elements, ...file.questions].filter((x) => x.active).flatMap((x) => x.catalogue);
    expect(linked.filter((id) => !catalogue.has(id))).toEqual([]);
    expect([...catalogue].filter((id) => !linked.includes(id as never))).toEqual([]);
    const checks = [...file.elements, ...file.questions, ...file.universal].flatMap((x) => x.codeChecks ?? []);
    expect(checks.filter((c) => !(c in RFI_CHECK_LABELS))).toEqual([]);
  });
});

const find = (qs: RfiLibraryQuestionDto[], id: string): RfiLibraryQuestionDto | undefined => {
  for (const q of qs) {
    if (q.id === id) return q;
    const hit = find(q.children, id);
    if (hit) return hit;
  }
  return undefined;
};

describe("buildLibrary", () => {
  const customs: CustomQuestionRow[] = [
    { id: "c1", elementId: "CE-01-01", parentId: "CE-01-01-Q02", category: null, text: "Grid D to E only?" },
    { id: "c2", elementId: "CE-01-01", parentId: "c1", category: null, text: "On level 3?" },
    { id: "c3", elementId: "CE-01-01", parentId: null, category: "Location", text: "Own top-level question" },
    { id: "c4", elementId: "CE-01-01", parentId: "gone", category: null, text: "Parent deleted" },
    { id: "c5", elementId: "CE-01-04", parentId: null, category: null, text: "On an element that is off" },
  ];
  const dto = buildLibrary(offFile, version, customs);
  const grids = dto.packages[0]!.elements[0]!;

  it("shows active packages and elements only, in review order", () => {
    expect(dto.packages.map((p) => p.id)).toEqual(["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"]);
    expect(dto.packages[0]!.elements.map((e) => e.name).slice(0, 3)).toEqual(["Grid lines", "Levels / elevations", "Project datum & survey control"]);
    expect(dto.packages.flatMap((p) => p.elements).some((e) => e.id === "CE-01-04")).toBe(false);
  });

  it("nests follow-ups to any depth and keeps an orphan rather than losing it", () => {
    expect(find(grids.questions, "CE-01-01-Q02")!.children.map((q) => q.id)).toEqual(["c1"]);
    expect(find(grids.questions, "c1")!.children.map((q) => q.id)).toEqual(["c2"]);
    const top = grids.questions.map((q) => q.id);
    expect(top).toContain("c3");
    expect(top).toContain("c4");
    expect(JSON.stringify(dto)).not.toContain("On an element that is off");
  });

  it("expands universal questions per element and carries the links", () => {
    const u = find(grids.questions, "CE-01-01-U-02")!;
    expect(u.source).toBe("universal");
    expect(u.text).toContain("Grid lines");
    expect(u.text).not.toContain("{element}");
    expect(find(grids.questions, "CE-01-01-Q01")!.codeChecks).toEqual(["grid_mismatch"]);
    expect(grids.questions.filter((q) => q.source === "library")).toHaveLength(10);
    expect(u.tier).toBe("secondary");
    expect(find(grids.questions, "CE-01-01-Q01")!.tier).toBe("primary");
    expect(find(grids.questions, "c3")!.tier).toBe("primary"); // a project's own question is wanted
  });

  it("starts a picked element with its primary questions, else its secondary ones, else all", () => {
    const q = (id: string, tier: RfiLibraryQuestionDto["tier"], children: RfiLibraryQuestionDto[] = []): RfiLibraryQuestionDto =>
      ({ id, tier, source: "library", category: null, text: id, whereToLook: [], catalogue: [], codeChecks: [], children });
    expect(defaultQuestionIds([q("a", "primary", [q("a1", "primary")]), q("b", "secondary"), q("c", "tertiary")])).toEqual(["a", "a1"]);
    expect(defaultQuestionIds([q("b", "secondary"), q("c", "tertiary")])).toEqual(["b"]);
    expect(defaultQuestionIds([q("c", "tertiary"), q("d", "tertiary")])).toEqual(["c", "d"]);
    expect(defaultQuestionIds([])).toEqual([]);
    const picked = defaultQuestionIds(grids.questions);
    expect(picked).toContain("CE-01-01-Q01"); // green in the workbook
    expect(picked).toContain("c3"); // the project's own question
    expect(picked).not.toContain("CE-01-01-Q05"); // white: secondary
    expect(picked).not.toContain("CE-01-01-U-02"); // asked of every element: secondary
  });

  it("allows follow-ups only under a question of the same active element", () => {
    const ids = questionIdsOf(file, "CE-01-01", customs)!;
    expect(ids.has("CE-01-01-Q02") && ids.has("CE-01-01-U-01") && ids.has("c1")).toBe(true);
    expect(ids.has("CE-01-02-Q01")).toBe(false);
    expect(questionIdsOf(offFile, "CE-01-04", customs)).toBeNull();
    expect(questionIdsOf(file, "nope", customs)).toBeNull();
  });
});

describe("readLibrary (the importer)", () => {
  async function workbook(): Promise<string> {
    const book = new ExcelJS.Workbook();
    const el = book.addWorksheet("Element Library");
    el.addRow(["ID", "Review Seq", "Package", "Element", "Variants", "Compare Across", "Attributes", "Triggers"]);
    el.addRow(["CE-01-01", 1, "01 Setup", "Grid lines", "Primary", "Arch plans, Struct plans", "Labels", "Mismatch"]);
    const red = el.addRow(["CE-02-01", 2, "02 Subgrade", "Mud mat", "", "", "", ""]);
    red.getCell(1).fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFFF0000" } };
    const qb = book.addWorksheet("Question Bank");
    qb.addRow(["Q-ID", "Element ID", "Package", "Element", "Category", "Question", "Where"]);
    const banded = (row: ExcelJS.Row, argb: string) =>
      row.eachCell((c) => { c.fill = { type: "pattern", pattern: "solid", fgColor: { argb } }; });
    const green = qb.addRow(["CE-01-01-Q01", "CE-01-01", "01 Setup", "Grid lines", "Coordination", "Do labels match?", "Arch plans"]);
    banded(green, "FFF2F2F2");
    green.getCell(6).fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF92D050" } };
    const redQ = qb.addRow(["CE-02-01-Q01", "CE-02-01", "02 Subgrade", "Mud mat", "Geometry", "Thickness?", ""]);
    redQ.getCell(1).fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFFF0000" } };
    banded(qb.addRow(["CE-02-01-Q02", "CE-02-01", "02 Subgrade", "Mud mat", "Geometry", "Strength?", ""]), "FFFFFFFF");
    const u = book.addWorksheet("Universal Questions");
    u.addRow(["U-ID", "Category", "Template"]);
    u.addRow(["U-01", "Missing", "Is every {element} tagged?"]);
    u.addRow(["Category legend: Location"]);
    const path = join(mkdtempSync(join(tmpdir(), "lib-")), "lib.xlsx");
    await book.xlsx.writeFile(path);
    return path;
  }

  it("imports red rows ON, their questions with them, and keeps the links", async () => {
    const lib = await readLibrary(await workbook(), {
      "CE-01-01-Q01": { codeChecks: ["grid_mismatch"] }, "CE-02-01": { codeChecks: ["footing_size_conflict"] },
    }, []);
    expect(lib.elements.map((e) => e.codeChecks)).toEqual([undefined, ["footing_size_conflict"]]);
    expect(lib.packages).toEqual([{ id: "01", name: "Setup", active: true }, { id: "02", name: "Subgrade", active: true }]);
    expect(lib.elements.map((e) => [e.id, e.active])).toEqual([["CE-01-01", true], ["CE-02-01", true]]);
    expect(lib.elements[0]!.compareAcross).toEqual(["Arch plans", "Struct plans"]);
    expect(lib.questions.map((q) => [q.id, q.active])).toEqual([["CE-01-01-Q01", true], ["CE-02-01-Q01", true], ["CE-02-01-Q02", true]]);
    expect(lib.questions[0]!.codeChecks).toEqual(["grid_mismatch"]);
    expect(lib.universal.map((x) => x.id)).toEqual(["U-01"]);
  });

  it("reads the client's colours: green primary, red tertiary, banding and anything else secondary", async () => {
    const lib = await readLibrary(await workbook(), {}, []);
    expect(lib.questions.map((q) => [q.id, q.tier])).toEqual([
      ["CE-01-01-Q01", "primary"], ["CE-02-01-Q01", "tertiary"], ["CE-02-01-Q02", "secondary"],
    ]);
    expect(tierOf([])).toBe("secondary");
    expect(tierOf(["FFF2F2F2", "FFFFFFFF", "FFD9D9D9"])).toBe("secondary"); // white and greys are no colour
    expect(tierOf(["FF00B050"])).toBe("primary"); // another green
    expect(tierOf(["FFC00000"])).toBe("tertiary"); // dark red
    expect(tierOf(["FFFFC000"])).toBe("secondary"); // orange
    expect(tierOf(["FF00B0F0"])).toBe("secondary"); // blue
  });

  it("appends our own questions, marked, and refuses one on an element the workbook dropped", async () => {
    const ours = { id: "CE-01-01-X01", elementId: "CE-01-01", category: "Missing", text: "Every level?", whereToLook: [], codeChecks: ["missing_plan_level" as const], tier: "secondary" as const };
    const lib = await readLibrary(await workbook(), {}, [ours]);
    const q = lib.questions.find((x) => x.id === "CE-01-01-X01");
    expect(q).toMatchObject({ elementId: "CE-01-01", added: true, active: true, codeChecks: ["missing_plan_level"] });
    expect(lib.questions.find((x) => x.id === "CE-01-01-Q01")?.added).toBeUndefined();
    await expect(readLibrary(await workbook(), {}, [{ ...ours, elementId: "CE-09-09" }])).rejects.toThrow(/CE-09-09/);
    await expect(readLibrary(await workbook(), {}, [{ ...ours, id: "CE-01-01-Q01" }])).rejects.toThrow(/already uses/);
  });

  it("ships a question asking whether every level has its plan, answered by the missing-level check", () => {
    const ours = file.questions.filter((q) => q.added);
    expect(ours.map((q) => q.id).sort()).toEqual(["CE-01-02-X01", "CE-08-01-X01"]);
    expect(ours.every((q) => q.codeChecks.includes("missing_plan_level"))).toBe(true);
  });

  it("refuses a link to an id the new workbook dropped", async () => {
    await expect(readLibrary(await workbook(), { "CE-09-09": { catalogue: ["G01"] } }, [])).rejects.toThrow(/CE-09-09/);
  });
});

describe("sheet suggestions for an element", () => {
  const sheet = (sheetNumber: string, discipline: LibrarySheet["discipline"], sheetKind: LibrarySheet["sheetKind"], n = 1): LibrarySheet => ({
    combinedPageNumber: n, sheetNumber, discipline, sheetKind,
  });
  const set = [
    sheet("A0.01", "architectural", "cover", 1),
    sheet("A1.01", "architectural", "plan", 2),
    sheet("S0.01", "structural", "notes", 3),
    sheet("S2.01", "structural", "plan", 4),
    sheet("S5.01", "structural", "schedule", 5),
    sheet("M1.01", "mechanical", null, 6),
  ];

  it("reads the client's wording: a kind alone belongs to the discipline before it, anything else is outside", () => {
    const { needs, outside } = compareAcrossNeeds(["Struct plan", "pile cap schedule", "details", "Geotech", "Specs Div 03"]);
    expect(needs.map((n) => [n.entry, n.disciplines, n.kinds])).toEqual([
      ["Struct plan", ["structural"], ["plan", "enlarged_plan"]],
      ["pile cap schedule", ["structural"], ["schedule"]],
      ["details", ["structural"], ["detail"]],
    ]);
    expect(outside).toEqual(["Geotech", "Specs Div 03"]);
  });

  it("suggests one sheet per entry, the matching kind first, a page never read as a fallback", () => {
    expect(suggestSheets(["Arch plans", "Struct plans", "Civil site plan", "MEP plans"], set)).toMatchObject({
      sheets: ["A1.01", "S2.01", "M1.01"],
      missing: ["Civil site plan"],
      outside: [],
    });
    expect(suggestSheets(["Struct plan", "pile cap schedule", "Geotech"], set)).toMatchObject({
      sheets: ["S2.01", "S5.01"],
      missing: [],
      outside: ["Geotech"],
    });
  });

  it("prefers a floor plan over a cover or notes sheet, a plan over an enlarged one, and one floor throughout", () => {
    const floors: LibrarySheet[] = [
      { ...sheet("A0.10", "architectural", "plan", 1), level: null },
      { ...sheet("A2.83.01", "architectural", "enlarged_plan", 2), level: "LEVEL 1" },
      { ...sheet("A1.02", "architectural", "plan", 3), level: "LEVEL 2" },
      { ...sheet("S0.00", "structural", "plan", 4), level: null },
      { ...sheet("S2.21", "structural", "plan", 5), level: "LEVEL 1" },
      { ...sheet("S2.23", "structural", "plan", 6), level: "LEVEL 2" },
    ];
    expect(suggestSheets(["Arch plans", "Struct plans"], floors).sheets).toEqual(["A1.02", "S2.23"]);
  });

  it("reads a bare discipline as its plan, falling back to other kinds", () => {
    expect(suggestSheets(["Struct", "Arch"], set).sheets).toEqual(["S2.01", "A1.01"]);
    expect(suggestSheets(["Struct"], [sheet("S0.01", "structural", "notes", 1)]).sheets).toEqual(["S0.01"]);
  });

  it("reads schedule headings, joining a title broken over two lines and skipping notes that point at one", () => {
    expect(scheduleHeadings("CONCRETE COLUMN\nSCHEDULE - AREA B\nSEE BEAM SCHEDULE\nCOLUMN SCHEDULE LEGEND\nSCHEDULE")).toEqual([
      "CONCRETE COLUMN SCHEDULE - AREA B",
      "COLUMN SCHEDULE LEGEND",
    ]);
    expect(scheduleSubject("pile cap schedule")).toEqual({ words: ["PILE", "CAP"], all: true });
    expect(scheduleSubject("schedule", "Drilled piers / caissons / drilled shafts")).toEqual({ words: ["PIER", "CAISSON", "SHAFT"], all: false });
  });

  it("suggests the schedule named for the element, even printed on a plan (Leland)", () => {
    const leland: LibrarySheet[] = [
      { ...sheet("S0.01", "structural", "schedule", 2), level: "ROOF", headings: ["COLUMN/STUDPACK SCHEDULE", "STUDWALL SCHEDULE"] },
      { ...sheet("S2.20", "structural", "plan", 15), level: "LEVEL B2" },
      { ...sheet("S2.30-A", "structural", "plan", 24), level: "LEVEL B2", headings: ["PIER SCHEDULE"] },
      { ...sheet("S8.01", "structural", "schedule", 92), headings: ["COLUMN SCHEDULE LEGEND", "CONCRETE COLUMN SCHEDULE - AREA A"] },
      { ...sheet("S9.01", "structural", "schedule", 99), headings: ["BEAM SCHEDULE"] },
    ];
    expect(suggestSheets(["Struct plan", "column schedule"], leland).sheets).toEqual(["S2.20", "S8.01"]);
    expect(suggestSheets(["Struct foundation plan", "schedule"], leland, Infinity, "Drilled piers / caissons").sheets).toEqual(["S2.20", "S2.30-A"]);
    // Nothing named: the first schedule sheet, as before.
    expect(suggestSheets(["Struct plan", "pile cap schedule"], leland).sheets).toEqual(["S2.20", "S0.01"]);
    // A drafter's name for it: PIER CAP SCHEDULE answers "pile cap schedule" — but PILE alone never takes a pier schedule.
    const withPierCap = [...leland, { ...sheet("S3.01", "structural", "schedule", 95), headings: ["PIER CAP SCHEDULE"] }];
    expect(suggestSheets(["Struct plan", "pile cap schedule"], withPierCap).sheets).toEqual(["S2.20", "S3.01"]);
    expect(headingScore(withPierCap[5]!, scheduleSubject("pile schedule"))).toBe(0);
  });

  it("prefers the sheet whose title names the work, and a code or finishes plan last", () => {
    // Leland's level B2: a composite plan first in page order, the foundation plan
    // after it, and an architectural life safety plan before the floor plan.
    const titled = (n: string, d: LibrarySheet["discipline"], page: number, title: string): LibrarySheet => ({
      ...sheet(n, d, "plan", page), level: "LEVEL B2", titleBlock: `SHEET NUMBER SHEET TITLE ${n} ${title}`,
    });
    const b2 = [
      titled("S2.20", "structural", 15, "COMPOSITE FLOOR PLAN - LEVEL B2"),
      titled("S2.30-A", "structural", 24, "BASEMENT 2 - FOUNDATION PLAN - AREA A"),
      titled("A0.31", "architectural", 40, "LIFE SAFETY PLAN - LEVEL B2 © 2024 Kirksey"),
      titled("A2.20", "architectural", 60, "COMPOSITE FLOOR PLAN - LEVEL B2"),
    ];
    expect(suggestSheets(["Struct foundation plan", "Arch plans"], b2).sheets).toEqual(["S2.30-A", "A2.20"]);
    // The stage's words count too: "Deep Foundations" names the foundation plan.
    expect(suggestSheets(["Struct plans"], b2, Infinity, "Pile caps", "Deep Foundations").sheets).toEqual(["S2.30-A"]);
    // Nothing named: page order, as before, but never the life safety plan first.
    expect(suggestSheets(["Struct plans", "Arch plans"], b2, Infinity, "Beams").sheets).toEqual(["S2.20", "A2.20"]);
  });

  describe("a full set per floor (UT Law's shape)", () => {
    const at = (n: string, d: LibrarySheet["discipline"], kind: LibrarySheet["sheetKind"], page: number, title: string, levels: string[] = [], sheetRefs: string[] = []): LibrarySheet => ({
      ...sheet(n, d, kind, page), levels, level: levels[0] ?? null, title, sheetRefs,
    });
    const ut = [
      at("A1.52", "architectural", "plan", 40, "FIRE EXTINGUISHER EXHIBIT - LEVEL 5", ["LEVEL 5"]),
      at("A3.00", "architectural", "plan", 88, "BUILDING PLAN - LEVEL 1", ["LEVEL 1"]),
      at("A3.04", "architectural", "plan", 92, "BUILDING PLAN - LEVEL 5", ["LEVEL 5"]),
      at("S0.121", "structural", "detail", 210, "Typical Pile Cap Details"),
      at("S0.305", "structural", "plan", 224, "Loading Plan - Level 5", ["LEVEL 5"]),
      at("S0.315", "structural", "plan", 228, "Forming Plan - Roof", ["ROOF"]),
      at("S1.101", "structural", "plan", 230, "Foundation Plan - Level 1", ["LEVEL 1"], ["S0.121", "S9.99"]),
      at("S1.111", "structural", "plan", 233, "Enlarged Foundation Plans"),
      at("S2.105", "structural", "plan", 236, "Forming Plan - Level 5", ["LEVEL 5"]),
      at("S2.201", "structural", "plan", 241, "Enlarged Forming Plans", ["LEVEL 1", "LEVEL 5"]),
      at("S5.100", "structural", "schedule", 300, "CIP Concrete Column Schedule"),
    ];

    it("puts foundations on the lowest planned level and roof items on the roof", () => {
      expect(elementLevel("Pile caps", "Deep Foundations", ut)).toBe("LEVEL 1");
      expect(elementLevel("Equipment curbs & roof curbs", "", ut)).toBe("ROOF");
      expect(elementLevel("Beams", "Elevated Structure", ut)).toBeNull();
    });

    it("lets the chosen floor win over a title match, and skips exhibit and loading plans", () => {
      const r = suggestSheets(["Struct plan", "Arch plans"], ut, Infinity, "Pile caps", "Deep Foundations", "LEVEL 5");
      expect(r.sheets).toEqual(["S2.105", "A3.04"]);
      expect(r.why).toEqual({ "S2.105": "Struct plan", "A3.04": "Arch plans" });
    });

    it("gives each sheet a reason: the plan, its enlarged plans, and what it points to about the element", () => {
      const r = suggestForElement({ name: "Pile caps", compareAcross: ["Struct plan"] }, ut, { stageName: "Deep Foundations" });
      expect(r).toMatchObject({ level: "LEVEL 1", levelChosenBy: "element" });
      expect(r.suggestions).toEqual([
        { sheetNumber: "S1.101", reasons: ["Structural plan · Level 1"] },
        // The stage's words count, and an enlarged plan with no floor read may come: "Enlarged Foundation Plans" first.
        { sheetNumber: "S1.111", reasons: ["Enlarged plan, titled for this work (no floor read)"] },
        { sheetNumber: "S2.201", reasons: ["Enlarged plan of S1.101"] },
        { sheetNumber: "S0.121", reasons: ["S1.101 points to it"] },
      ]);
      const mine = suggestForElement({ name: "Pile caps", compareAcross: ["Struct plan"] }, ut, { stageName: "Deep Foundations", level: "LEVEL 5" });
      expect(mine).toMatchObject({ level: "LEVEL 5", levelChosenBy: "you" });
      expect(mine.suggestions.map((s) => s.sheetNumber)).toEqual(["S2.105", "S1.111", "S2.201"]);
    });

    it("never lets a sheet on another floor beat the schedule titled for the element", () => {
      const set2 = [
        { ...sheet("S1.01", "structural", "plan", 1), level: "LEVEL 1", levels: ["LEVEL 1"] },
        { ...sheet("S0.01", "structural", "schedule", 2), level: "ROOF", levels: ["ROOF"], titleBlock: "SHEET TITLE S0.01 GENERAL NOTES" },
        { ...sheet("S5.01", "structural", "schedule", 3), titleBlock: "SHEET TITLE S5.01 PILE CAP SCHEDULE" },
      ];
      expect(suggestSheets(["Struct plan", "pile cap schedule"], set2, Infinity, "Pile caps").sheets).toEqual(["S1.01", "S5.01"]);
    });

    it("warns about a schedule or detail the sheets to read lack, naming one the project has", () => {
      const pc = { name: "Pile caps", compareAcross: ["Struct plan", "pile cap schedule", "details"] };
      const by = (...n: string[]) => ut.filter((s) => n.includes(s.sheetNumber));
      expect(missingSheetKinds(pc, by("S1.101"), ut)).toEqual([
        { entry: "pile cap schedule", inProject: "S5.100" },
        { entry: "details", inProject: "S0.121" },
      ]);
      expect(missingSheetKinds(pc, by("S1.101", "S5.100", "S0.121"), ut)).toEqual([]);
      expect(missingSheetKinds(pc, by("S1.101"), by("S1.101"))).toEqual([
        { entry: "pile cap schedule", inProject: null },
        { entry: "details", inProject: null },
      ]);
    });

    it("groups typical floors by the coordination plan drawn for several levels", () => {
      const floors = [
        at("S2.107", "structural", "plan", 1, "Forming Plan - Level 7-9", ["LEVEL 7", "LEVEL 8", "LEVEL 9"]),
        at("S0.307", "structural", "plan", 2, "Loading Plan - Level 7-9", ["LEVEL 7", "LEVEL 8", "LEVEL 9"]),
        at("A1.43", "architectural", "plan", 3, "LIFE SAFETY EXHIBIT - LEVEL 6-9", ["LEVEL 6", "LEVEL 7", "LEVEL 8", "LEVEL 9"]),
        at("S2.207", "structural", "plan", 4, "Enlarged Forming Plans", ["LEVEL 6", "LEVEL 7", "LEVEL 8", "LEVEL 9"]),
        at("A3.07", "architectural", "plan", 5, "BUILDING PLAN - LEVEL 7", ["LEVEL 7"]),
        at("A3.08", "architectural", "plan", 6, "BUILDING PLAN - LEVEL 8", ["LEVEL 8"]),
        at("A3.09", "architectural", "plan", 7, "BUILDING PLAN - LEVEL 9", ["LEVEL 9"]),
      ];
      // Exhibits, loading and enlarged plans never define a group; only the forming plan does.
      expect(typicalFloors(floors)).toEqual([{
        levels: ["LEVEL 7", "LEVEL 8", "LEVEL 9"],
        label: "Levels 7–9",
        sheets: ["S2.107", "S0.307", "A1.43", "S2.207", "A3.07"],
        leftOut: ["A3.08", "A3.09"],
      }]);
    });
  });

  it("never suggests a sheet twice, and one per entry unless capped", () => {
    const r = suggestSheets(["Struct", "Struct plan", "Arch", "Arch plans", "MEP", "Struct"], set);
    expect(new Set(r.sheets).size).toBe(r.sheets.length);
    expect(r.sheets.length).toBeLessThanOrEqual(6);
    expect(suggestSheets(["Struct", "Arch", "MEP"], set, 2).sheets).toHaveLength(2);
  });

  it("asks a chosen question through its own link, or its element's when it has none", () => {
    expect(libraryCatalogueIds({ catalogue: ["C01"] }, [{ catalogue: ["C03"] }])).toEqual(["C03"]);
    expect(libraryCatalogueIds({ catalogue: ["C01"] }, [{ catalogue: ["C03"] }, { catalogue: [] }]).sort()).toEqual(["C01", "C03"]);
    expect(libraryCatalogueIds({ catalogue: [] }, [{ catalogue: [] }])).toEqual([]);
  });

  it("every active element of the shipped library maps to at least one drawing discipline", () => {
    const none = file.elements.filter((e) => e.active && compareAcrossNeeds(e.compareAcross).needs.length === 0);
    expect(none.map((e) => e.id)).toEqual([]);
  });
});

describe("resolveLibraryChoice (what a By element review is asked)", () => {
  const customs: CustomQuestionRow[] = [
    { id: "c1", elementId: "CE-03-01", parentId: "CE-03-01-Q01", category: null, text: "Which mark is the pier at A1/BK?" },
  ];

  it("resolves the element's own words, a follow-up with its parent's, and the linked code checks", () => {
    const s = resolveLibraryChoice(file, customs, "CE-03-01", ["CE-03-01-Q01", "c1", "CE-03-01-U-01"]);
    expect(s.element.name).toBe("Drilled piers / caissons / drilled shafts");
    expect(s.questions.map((q) => q.id)).toEqual(["CE-03-01-Q01", "c1", "CE-03-01-U-01"]);
    expect(s.questions[1]!.text).toBe(`${s.questions[0]!.text} → Which mark is the pier at A1/BK?`);
    expect(s.questions[1]!.source).toBe("custom");
    expect(s.questions[2]!.codeChecks).toEqual(["unscheduled_mark", "unmarked_element"]);
  });

  it("runs an element's own code checks whichever questions are ticked", () => {
    const wall = ["existing_wall_new_footing", "wall_without_section", "wall_material_conflict", "footing_size_conflict", "wall_layout_conflict", "wall_place_conflict",
      "wall_thickness_conflict", "section_extent_unclear"];
    expect(resolveLibraryChoice(file, [], "CE-04-08", ["CE-04-08-U-02"]).element.codeChecks).toEqual(wall);
    expect(resolveLibraryChoice(file, [], "CE-01-01", ["CE-01-01-Q01"]).element).not.toHaveProperty("codeChecks");
  });

  it("refuses another element's question, an element that is off, and an unknown id", () => {
    expect(() => resolveLibraryChoice(file, customs, "CE-03-01", ["CE-01-01-Q01"])).toThrow(/not questions of/);
    expect(() => resolveLibraryChoice(offFile, customs, "CE-01-04", ["CE-01-04-Q01"])).toThrow(/not in the library/);
    expect(() => resolveLibraryChoice(file, customs, "CE-03-01", ["nope"])).toThrow(/nope/);
  });
});
