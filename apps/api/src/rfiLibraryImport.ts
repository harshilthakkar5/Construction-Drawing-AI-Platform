/**
 * Turns the client's "Concrete Scope Element Library" workbook into
 * packages/shared/data/rfi-library.json — the question library the app ships.
 * Run by a developer when the client sends a new version; users never upload
 * the workbook. Commit the JSON it writes.
 *
 *   npx tsx apps/api/src/rfiLibraryImport.ts path/to/library.xlsx
 *
 * Every row is imported ON. The client fills rows red for "not for now"; at
 * their request (21 Oct) those are enabled too. Ids are the client's own
 * (CE-04-01, CE-04-01-Q03, U-02), so a re-import updates by id.
 *
 * LINKS is ours, not the client's: which of the original 17 questions and
 * which code checks answer each element or question. It lives here so a
 * re-import keeps it; a link to an id the new workbook dropped fails the import.
 *
 * ADDED is ours too: questions the workbook does not ask, appended to an
 * element and marked `added`. Ids end in -X01.. so they never collide with
 * the client's -Q01..; an element the workbook dropped fails the import.
 *
 * Each question's TIER is the client's colour on its row (18 Dec): green =
 * primary (ticked by default in Create RFI), red = tertiary, any other colour
 * secondary. White and the light grey of the row banding are no colour.
 */
import { writeFileSync } from "node:fs";
import { LIBRARY_URL } from "./rfiLibrary.js";
import { fileURLToPath } from "node:url";
import ExcelJS from "exceljs";
import type { RfiCheckType, RfiLibraryFile, RfiQuestionTier, RfiReviewCheckId } from "@cdip/shared";

type Link = { catalogue?: RfiReviewCheckId[]; codeChecks?: RfiCheckType[] };
type Added = { id: string; elementId: string; category: string; text: string; whereToLook: string[]; codeChecks: RfiCheckType[]; tier: RfiQuestionTier };

/** Questions of ours. No question in the workbook asks whether every level has
 * its plan, so the client's RFI 007 ("provide the forming plan at level 6") was
 * found by the project scan and by no element review. */
export const ADDED: Added[] = [
  {
    id: "CE-01-02-X01",
    elementId: "CE-01-02",
    category: "Documentation / Missing Info",
    text: "Does every plan series (forming, framing, floor plans) have a plan for each level it covers, with no level missing from the set or listed in the sheet index but not issued?",
    whereToLook: ["Sheet index", "Struct plans", "Arch plans"],
    codeChecks: ["missing_plan_level"],
    tier: "secondary",
  },
  {
    id: "CE-08-01-X01",
    elementId: "CE-08-01",
    category: "Documentation / Missing Info",
    text: "Is there a forming or framing plan for every elevated level, with no level skipped in the plan series?",
    whereToLook: ["Sheet index", "Struct framing plans"],
    codeChecks: ["missing_plan_level"],
    tier: "secondary",
  },
];

/** id → { catalogue: original question ids, codeChecks: RFI_CHECK_LABELS keys }. */
export const LINKS: Record<string, Link> = {
  // Element-level: a chosen question with no link of its own is asked through these.
  "CE-01-01": { catalogue: ["G01"] },
  "CE-01-02": { catalogue: ["G02"] },
  "CE-03-05": { catalogue: ["F04"], codeChecks: ["footing_without_piles"] },
  "CE-04-02": { catalogue: ["F01"] },
  "CE-04-03": { catalogue: ["F01"] },
  "CE-04-05": { catalogue: ["F01", "F02"] },
  "CE-04-07": { catalogue: ["B01", "B02", "B03"] },
  // On the element, not a question: these are about the wall itself, and its default ticks are the
  // universal questions only. Warner Park bidder Q26, Q27, Q35, Q36, Q38.
  "CE-04-08": { codeChecks: ["existing_wall_new_footing", "wall_without_section", "wall_material_conflict", "footing_size_conflict", "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict", "section_extent_unclear"] },
  "CE-04-09": { catalogue: ["C02"], codeChecks: ["wall_without_section", "footing_size_conflict", "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict", "section_extent_unclear"] },
  "CE-04-10": { catalogue: ["C01"] },
  "CE-04-12": { codeChecks: ["unscheduled_mark", "footing_size_conflict", "wall_thickness_conflict", "wall_top_missing", "element_value_conflict"] },
  "CE-06-02": { catalogue: ["FL03"], codeChecks: ["slab_recess_not_structural"] },
  "CE-07-02": { catalogue: ["C01"] },
  // A masonry wall mark (MW-2) with no schedule row, 9361 garage bidder Q27: on the element, since the
  // questions these two start with ask about elevations and connections.
  "CE-07-06": { catalogue: ["C02"], codeChecks: ["unscheduled_mark", "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict", "empty_tag", "element_value_conflict"] },
  "CE-08-04": { catalogue: ["B01", "B02", "B03"] },
  "CE-08-05": { catalogue: ["B01", "B02", "B03"] },
  "CE-12-01": { codeChecks: ["unscheduled_mark"] },
  "CE-12-02": { codeChecks: ["unscheduled_mark"] },
  "CE-12-04": { catalogue: ["O01"] },
  "CE-01-01-Q01": { catalogue: ["G01"], codeChecks: ["grid_mismatch"] },
  "CE-01-01-Q02": { catalogue: ["G01"], codeChecks: ["grid_spacing"] },
  "CE-01-01-Q08": { codeChecks: ["grid_mismatch", "grid_spacing"] },
  "CE-01-02-Q01": { catalogue: ["G02"] },
  "CE-01-02-Q03": { catalogue: ["G02"], codeChecks: ["level_elevation_conflict"] },
  "CE-03-01": { catalogue: ["F04"], codeChecks: ["footing_without_piles"] },
  "CE-03-03": { catalogue: ["F04"], codeChecks: ["footing_without_piles"] },
  "CE-03-04": { catalogue: ["F04"], codeChecks: ["footing_without_piles"] },
  "CE-03-01-Q01": { codeChecks: ["unscheduled_mark", "unmarked_element"] },
  "CE-03-01-Q03": { codeChecks: ["pier_above_grade_beam", "tag_missing_length"] },
  "CE-03-01-Q05": { codeChecks: ["pier_off_grid"] },
  "CE-03-05-Q01": { codeChecks: ["unscheduled_mark", "unmarked_element"] },
  "CE-03-05-Q02": { codeChecks: ["twin_column_cap", "untagged_pile_cap"] },
  "CE-07-02-Q02": { codeChecks: ["pilaster_width", "detail_location", "deferred_at_grid"] },
  "CE-04-01": { catalogue: ["F01"], codeChecks: ["footing_without_piles"] },
  "CE-04-01-Q01": { codeChecks: ["unscheduled_mark", "unmarked_element"] },
  "CE-04-04": { catalogue: ["F02"], codeChecks: ["existing_wall_new_footing", "footing_removal_narrow", "footing_top_at_slab"] },
  "CE-04-06": { catalogue: ["F03"], codeChecks: ["element_value_conflict"] },
  "CE-04-07-Q01": { codeChecks: ["unscheduled_mark"] },
  "CE-04-10-Q01": { codeChecks: ["unscheduled_mark"] },
  "CE-06-01": { catalogue: ["FL02"] },
  // Slab thickenings and thickened edges: a TS mark with no row, a note pointing at the wrong detail.
  "CE-06-03": { codeChecks: ["unscheduled_mark", "missing_detail", "concrete_item_no_detail"] },
  "CE-04-11": { codeChecks: ["unscheduled_mark", "missing_detail", "concrete_item_no_detail"] },
  "CE-06-06": { catalogue: ["FL04"], codeChecks: ["trench_drain_missing"] },
  "CE-07-01": { catalogue: ["C01"] },
  "CE-07-01-Q01": { codeChecks: ["unscheduled_mark", "unmarked_element", "unsized_column"] },
  "CE-07-01-Q02": { codeChecks: ["column_mismatch"] },
  "CE-07-01-Q03": { catalogue: ["C03"], codeChecks: ["column_mismatch"] },
  "CE-07-03": { catalogue: ["C02"], codeChecks: ["wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict", "empty_tag"] },
  "CE-07-05": { catalogue: ["O01"], codeChecks: ["opening_wider_than_lintels"] },
  // parapets.py: navy-tower bidder Q30, Q31.
  "CE-07-08": { codeChecks: ["parapet_not_structural"] },
  // roof_plans.py: 9361 garage bidder Q8.
  "CE-08-08": { codeChecks: ["roof_plan_missing"] },
  "CE-08-01": { catalogue: ["FL02"] },
  "CE-08-03-Q01": { codeChecks: ["unscheduled_mark"] },
  "CE-08-03-Q02": { catalogue: ["B02"] },
  "CE-08-03-Q07": { catalogue: ["B01"] },
  "CE-08-03-Q08": { catalogue: ["B03"] },
  "CE-08-09-Q01": { catalogue: ["FL01"] },
  "CE-08-10": { catalogue: ["O01"] },
  "CE-08-11": { catalogue: ["FL03"] },
  "CE-08-13": { catalogue: ["FL04"] },
  "CE-08-14": { catalogue: ["FL04"], codeChecks: ["roof_plan_missing"] },
  "CE-12-05": { catalogue: ["O01"] },
  // The client's red rows, enabled 21 Oct: linked where one of the 17 asks about the element.
  // Not linked (none of the 17 covers them): CE-01-04 mix, 01-05 rebar general, 01-07 typical
  // details, 02-05 flowable fill, 06-08 flatness, 10-02 curb & gutter, 10-12..10-15 storm,
  // thrust blocks, duct banks, culverts, 11-05 finishes, 12-08 waterstops,
  // 12-10 grounding, 12-11 waterproofing.
  "CE-01-06": { catalogue: ["FL01"], codeChecks: ["expansion_joint_no_floor"] },
  "CE-01-06-Q03": { codeChecks: ["expansion_joint_no_floor"] },
  "CE-02-01": { catalogue: ["FL02"], codeChecks: ["element_value_conflict"] },
  "CE-02-02": { catalogue: ["FL02"], codeChecks: ["element_value_conflict"] },
  "CE-02-03": { catalogue: ["FL02"], codeChecks: ["element_value_conflict"] },
  "CE-02-04": { catalogue: ["FL02"], codeChecks: ["element_value_conflict"] },
  "CE-03-02": { catalogue: ["F04"], codeChecks: ["footing_without_piles"] },
  "CE-03-06": { catalogue: ["F04"] },
  "CE-06-07": { catalogue: ["FL02", "FL03"], codeChecks: ["slab_recess_not_structural"] },
  "CE-06-09": { catalogue: ["FL01", "FL03"] },
  "CE-07-10": { catalogue: ["C02", "O01"] },
  "CE-07-07": { codeChecks: ["unscheduled_mark", "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict"] },
  "CE-07-11": { catalogue: ["C02"], codeChecks: ["unscheduled_mark", "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict", "empty_tag", "element_value_conflict"] },
  // stairs.py: concrete steps no sheet details, a flight whose risers do not add up.
  "CE-09-01": { catalogue: ["G02", "FL02"], codeChecks: ["stair_gap"] },
  "CE-09-02": { catalogue: ["FL02"], codeChecks: ["stair_gap"] },
  // no_detail.py: an item called for and sized on no sheet.
  "CE-09-03": { catalogue: ["FL03"], codeChecks: ["concrete_item_no_detail"] },
  "CE-09-04": { catalogue: ["FL03"] },
  "CE-09-05": { catalogue: ["FL03"] },
  "CE-09-06": { catalogue: ["F01"] },
  "CE-09-07": { catalogue: ["F01"], codeChecks: ["concrete_item_no_detail"] },
  "CE-09-07-Q02": { codeChecks: ["concrete_item_no_detail"] },
  "CE-09-08": { catalogue: ["C01"] },
  "CE-09-09": { catalogue: ["C01"] },
  "CE-09-10": { catalogue: ["F01", "F04"] },
  "CE-10-01": { catalogue: ["FL02", "FL04"], codeChecks: ["element_value_conflict"] },
  "CE-10-03": { catalogue: ["FL02", "FL04"] },
  "CE-10-04": { catalogue: ["FL02", "FL04"] },
  "CE-10-05": { catalogue: ["FL04"] },
  "CE-10-06": { catalogue: ["FL02"], codeChecks: ["concrete_item_no_detail"] },
  "CE-10-07": { catalogue: ["F02"], codeChecks: ["unscheduled_mark", "footing_size_conflict", "wall_thickness_conflict", "wall_top_missing", "element_value_conflict"] },
  "CE-10-07-Q01": { codeChecks: ["wall_top_missing"] },
  "CE-04-12-Q02": { codeChecks: ["wall_top_missing"] },
  "CE-10-08": { catalogue: ["FL03"], codeChecks: ["wall_top_missing"] },
  "CE-10-09": { catalogue: ["FL02"], codeChecks: ["concrete_item_no_detail"] },
  "CE-10-09-Q03": { codeChecks: ["concrete_item_no_detail"] },
  "CE-10-10": { catalogue: ["F01"], codeChecks: ["concrete_item_no_detail"] },
  "CE-10-10-Q02": { codeChecks: ["concrete_item_no_detail"] },
  "CE-10-11": { catalogue: ["F01"] },
  "CE-11-01": { catalogue: ["C02", "FL02", "O01"] },
  "CE-11-02": { catalogue: ["FL02", "FL03"] },
  "CE-11-03": { catalogue: ["C02"] },
  "CE-11-04": { catalogue: ["F03"] },
  "CE-08-17": { codeChecks: ["topping_conflict"] },
  // trench_drains.py: 9782 Ops bidder question, drains in the garage slab on the plumbing plans alone.
  "CE-05-03": { codeChecks: ["trench_drain_missing"] },
  // pits.py: 7528 bidder Q34 and Q38, a fire test pit on the architect's site sheet alone.
  "CE-05-05": { codeChecks: ["design_delegated_drawn", "pit_base_missing"] },
  // floor_finishes.py: 9782 Ops bidder Q21-Q24, a coating that differs between finish plan and schedule.
  "CE-11-06": { codeChecks: ["floor_finish_conflict"] },
  "CE-11-07": { catalogue: ["FL02"], codeChecks: ["topping_conflict"] },
  "CE-11-08": { catalogue: ["C02", "FL02", "O01"] },
  "CE-11-09": { catalogue: ["B01", "B03"] },
  "CE-12-03": { catalogue: ["C01", "C02"] },
  "CE-12-06": { catalogue: ["FL01"] },
  "CE-12-07": { catalogue: ["FL02", "O01"] },
  "CE-12-09": { catalogue: ["FL01"] },
  "CE-12-12": { catalogue: ["FL02", "C01", "C02"] },
  // pit_depths.py: a pit given two depths by two disciplines.
  "CE-05-01-Q01": { codeChecks: ["pit_depth_conflict"] },
  "CE-05-02-Q02": { codeChecks: ["pit_depth_conflict"] },
  "CE-05-04-Q01": { codeChecks: ["pit_depth_conflict"] },
  // sog_thickness.py: an architectural slab on grade thickness structural never gives.
  "CE-06-01-Q01": { catalogue: ["FL02"], codeChecks: ["slab_thickness_conflict"] },
  // Backlog 15: checks these elements already answered but ran only when a tertiary question was ticked.
  // datums.py: the project's zero tied to two civil elevations.
  "CE-01-03": { codeChecks: ["datum_conflict"] },
  "CE-01-03-Q04": { codeChecks: ["datum_conflict"] },
  "CE-01-04": { codeChecks: ["element_value_conflict"] },
  "CE-01-07-Q01": { codeChecks: ["missing_detail"] },
  // A below-grade room's walls are basement walls.
  "CE-05-06": { codeChecks: ["wall_without_section", "wall_layout_conflict", "wall_place_conflict", "wall_thickness_conflict", "section_extent_unclear"] },
  // two_values.py: one element's strength, pad thickness or insulation given two values.
  "CE-01-04-Q01": { codeChecks: ["element_value_conflict"] },
  "CE-02-03-Q02": { catalogue: ["FL02"], codeChecks: ["element_value_conflict"] },
  "CE-09-03-Q02": { catalogue: ["FL03"], codeChecks: ["element_value_conflict", "concrete_item_no_detail"] },
  "CE-10-01-Q02": { catalogue: ["FL02", "FL04"], codeChecks: ["element_value_conflict"] },
  "CE-08-08-Q01": { codeChecks: ["element_value_conflict"] },
  // level_elevations.py: one named level marked at two heights.
  "CE-08-01-Q03": { catalogue: ["FL02"], codeChecks: ["level_elevation_conflict"] },
  "CE-08-13-Q02": { catalogue: ["FL04"], codeChecks: ["level_elevation_conflict"] },
  "U-01": { codeChecks: ["unscheduled_mark", "unmarked_element"] },
  "U-07": { codeChecks: ["dangling_reference", "missing_detail"] },
};

const text = (cell: ExcelJS.Cell): string => {
  const v = cell.value;
  if (v == null) return "";
  if (typeof v === "object" && "richText" in v) return v.richText.map((r) => r.text).join("").trim();
  if (typeof v === "object" && "result" in v) return String(v.result ?? "").trim();
  if (typeof v === "object" && "text" in v) return String(v.text).trim();
  return String(v).trim();
};
/** A row's tier from its cells' solid fills (ARGB hex). Pure. */
export function tierOf(fills: string[]): RfiQuestionTier {
  const rgb = fills.map((f) => f.slice(-6)).filter((f) => /^[0-9A-F]{6}$/i.test(f))
    .map((f) => [0, 2, 4].map((i) => parseInt(f.slice(i, i + 2), 16)) as [number, number, number])
    .filter(([r, g, b]) => Math.max(r, g, b) - Math.min(r, g, b) > 40); // white and greys are no colour
  if (rgb.some(([r, g, b]) => g > r && g > b)) return "primary";
  if (rgb.some(([r, g, b]) => r > g + 80 && r > b + 80)) return "tertiary";
  return "secondary";
}
const fillsOf = (row: ExcelJS.Row): string[] => {
  const out: string[] = [];
  row.eachCell((c) => {
    const f = c.fill;
    if (f?.type === "pattern" && f.pattern === "solid" && f.fgColor?.argb) out.push(f.fgColor.argb);
  });
  return out;
};
const list = (s: string): string[] => s.split(",").map((x) => x.trim()).filter(Boolean);

function rows(sheet: ExcelJS.Worksheet): ExcelJS.Row[] {
  const out: ExcelJS.Row[] = [];
  sheet.eachRow((row, n) => {
    if (n > 1 && text(row.getCell(1))) out.push(row);
  });
  return out;
}

export async function readLibrary(
  path: string,
  links: Record<string, Link> = LINKS,
  added: Added[] = ADDED,
): Promise<RfiLibraryFile> {
  const book = new ExcelJS.Workbook();
  await book.xlsx.readFile(path);
  const need = (name: string): ExcelJS.Worksheet => {
    const s = book.getWorksheet(name);
    if (!s) throw new Error(`the workbook has no "${name}" sheet`);
    return s;
  };

  const packages = new Map<string, RfiLibraryFile["packages"][number]>();
  const elements = rows(need("Element Library")).map((r) => {
    const [, pkgId, pkgName] = /^(\d+)\s+(.*)$/.exec(text(r.getCell(3))) ?? [];
    if (!pkgId || !pkgName) throw new Error(`row ${r.number}: package "${text(r.getCell(3))}" has no number`);
    const id = text(r.getCell(1));
    const active = true;
    const pkg = packages.get(pkgId) ?? { id: pkgId, name: pkgName, active: false };
    pkg.active ||= active;
    packages.set(pkgId, pkg);
    return {
      id,
      seq: Number(text(r.getCell(2))),
      packageId: pkgId,
      name: text(r.getCell(4)),
      variants: text(r.getCell(5)),
      compareAcross: list(text(r.getCell(6))),
      attributes: text(r.getCell(7)),
      triggers: text(r.getCell(8)),
      active,
      catalogue: links[id]?.catalogue ?? [],
      ...(links[id]?.codeChecks && { codeChecks: links[id].codeChecks }),
    };
  });
  const byId = new Map(elements.map((e) => [e.id, e]));

  const questions: RfiLibraryFile["questions"] = rows(need("Question Bank")).map((r) => {
    const id = text(r.getCell(1));
    const element = byId.get(text(r.getCell(2)));
    if (!element) throw new Error(`question ${id}: unknown element "${text(r.getCell(2))}"`);
    return {
      id,
      elementId: element.id,
      parentId: null,
      category: text(r.getCell(5)),
      text: text(r.getCell(6)),
      whereToLook: list(text(r.getCell(7))),
      active: element.active,
      catalogue: links[id]?.catalogue ?? [],
      codeChecks: links[id]?.codeChecks ?? [],
      tier: tierOf(fillsOf(r)),
    };
  });

  const universal = rows(need("Universal Questions"))
    .filter((r) => /^U-\d+$/.test(text(r.getCell(1))))
    .map((r) => ({
      id: text(r.getCell(1)),
      category: text(r.getCell(2)),
      template: text(r.getCell(3)),
      codeChecks: links[text(r.getCell(1))]?.codeChecks ?? [],
    }));

  for (const q of added) {
    const element = byId.get(q.elementId);
    if (!element) throw new Error(`added question ${q.id}: the workbook has no element ${q.elementId}`);
    if (questions.some((x) => x.id === q.id)) throw new Error(`added question ${q.id}: the workbook already uses that id`);
    questions.push({ ...q, parentId: null, active: element.active, catalogue: [], added: true });
  }

  const ids = new Set([...byId.keys(), ...questions.map((q) => q.id), ...universal.map((u) => u.id)]);
  const stale = Object.keys(links).filter((id) => !ids.has(id));
  if (stale.length) throw new Error(`LINKS names ids the workbook no longer has: ${stale.join(", ")}`);
  const dupes = questions.map((q) => q.id).filter((id, i, all) => all.indexOf(id) !== i);
  if (dupes.length) throw new Error(`duplicate question ids: ${dupes.join(", ")}`);

  return {
    source: path.split(/[\\/]/).pop() ?? path,
    packages: [...packages.values()].sort((a, b) => a.id.localeCompare(b.id)),
    elements: elements.sort((a, b) => a.seq - b.seq),
    questions,
    universal,
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const path = process.argv[2];
  if (!path) {
    console.error("usage: npx tsx apps/api/src/rfiLibraryImport.ts <workbook.xlsx>");
    process.exit(2);
  }
  const lib = await readLibrary(path);
  const out = fileURLToPath(LIBRARY_URL);
  writeFileSync(out, JSON.stringify(lib, null, 1) + "\n");
  const on = (xs: { active: boolean }[]) => xs.filter((x) => x.active).length;
  console.log(`wrote ${out}: ${lib.packages.length} packages, ${lib.elements.length} elements (${on(lib.elements)} active), ` +
    `${lib.questions.length} questions (${on(lib.questions)} active), ${lib.universal.length} universal`);
}
