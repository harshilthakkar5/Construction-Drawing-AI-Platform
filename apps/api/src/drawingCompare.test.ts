import { describe, expect, it, vi } from "vitest";

vi.mock("./db.js", () => ({ prisma: {} }));
vi.mock("./s3.js", () => ({ presignGetObjectInternal: async () => "url" }));

const { pairSheets } = await import("./drawingCompare.js");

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
