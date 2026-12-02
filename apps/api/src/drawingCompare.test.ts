import { describe, expect, it, vi } from "vitest";

const pages: Record<string, { pageNumber: number; sheetNumber: string | null }[]> = {
  old: [
    { pageNumber: 1, sheetNumber: "S2.105" },
    { pageNumber: 2, sheetNumber: "A3.01" },
  ],
  new: [
    { pageNumber: 1, sheetNumber: "A3.01" },
    { pageNumber: 2, sheetNumber: "S2.105" },
  ],
};
vi.mock("./db.js", () => ({
  prisma: {
    document: {
      findMany: async () => ["old", "new"].map((id) => ({ id, filename: `${id}.pdf`, spacesKey: id, revision: 1 })),
    },
    page: { findMany: async ({ where }: { where: { documentId: string } }) => pages[where.documentId] },
    project: { findUnique: async () => ({ name: "Job" }) },
  },
}));
vi.mock("./s3.js", () => ({ presignGetObjectInternal: async () => "url" }));

const { pairSheets, compareSpec } = await import("./drawingCompare.js");

describe("Compare drawings can take only the sheets a person ticks", () => {
  it("every sheet in both sets by default", async () => {
    const spec = await compareSpec("p", "old", "new");
    expect(spec?.pairs.map((p) => p.sheet)).toEqual(["A3.01", "S2.105"]);
    expect(spec?.name).toBe("Job - old vs new");
  });

  it("one ticked sheet is its old and new page, named after it", async () => {
    const spec = await compareSpec("p", "old", "new", ["s2.105 "]);
    expect(spec?.pairs).toEqual([{ sheet: "S2.105", oldPage: 1, newPage: 2 }]);
    expect(spec?.name).toBe("Job - old vs new (S2.105)");
  });

  it("a ticked sheet in neither set leaves nothing to compare", async () => {
    expect(await compareSpec("p", "old", "new", ["X9"])).toBeNull();
  });
});

describe("Compare drawings pairs two sets by sheet number", () => {
  it("pairs printed sheet numbers, in the new set's order, whatever the page order", () => {
    const old = [
      { pageNumber: 1, sheetNumber: "S2.105" },
      { pageNumber: 2, sheetNumber: "A3.01" },
      { pageNumber: 3, sheetNumber: "S0.100" },
    ];
    const neu = [
      { pageNumber: 1, sheetNumber: "a3.01 " },
      { pageNumber: 2, sheetNumber: null },
      { pageNumber: 3, sheetNumber: "S2.105" },
      { pageNumber: 4, sheetNumber: "S2.106" },
    ];
    expect(pairSheets(old, neu)).toEqual({
      pairs: [
        { sheet: "a3.01", oldPage: 2, newPage: 1 },
        { sheet: "S2.105", oldPage: 1, newPage: 3 },
      ],
      newOnly: 1,
      oldOnly: 1,
    });
  });

  it("a sheet number printed twice keeps its first page", () => {
    const pages = [
      { pageNumber: 5, sheetNumber: "S1" },
      { pageNumber: 2, sheetNumber: "S1" },
    ];
    expect(pairSheets(pages, pages).pairs).toEqual([{ sheet: "S1", oldPage: 2, newPage: 2 }]);
  });
});
