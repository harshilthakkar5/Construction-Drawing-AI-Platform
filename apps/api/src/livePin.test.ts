import { describe, expect, it } from "vitest";
import { livePin, type ManifestEntryDto } from "@cdip/shared";

const entry = (documentId: string, pageNumber: number, combinedPageNumber: number, sheetNumber: string) =>
  ({ documentId, pageNumber, combinedPageNumber, sheetNumber }) as ManifestEntryDto;

describe("livePin", () => {
  // Set A was replaced by A2; set B came after A, so its pages moved up when A left.
  const entries = [entry("B", 1, 1, "M1.01"), entry("A2", 1, 2, "S1.01"), entry("A2", 2, 3, "S1.02")];

  it("follows its own page when renumbering moved it", () => {
    expect(livePin(entries, { documentId: "B", pageNumber: 1, sheetNumber: "M1.01", combinedPageNumber: 3 }))
      .toEqual({ page: 1, revised: false });
  });

  it("opens the same sheet in the new revision once its set is replaced", () => {
    expect(livePin(entries, { documentId: "A", pageNumber: 2, sheetNumber: "S1.02", combinedPageNumber: 2 }))
      .toEqual({ page: 3, revised: true });
  });

  it("opens nothing rather than the wrong sheet when the revision dropped it", () => {
    expect(livePin(entries, { documentId: "A", pageNumber: 3, sheetNumber: "S1.03", combinedPageNumber: 3 }))
      .toEqual({ page: null, revised: true });
  });

  it("keeps the stored page until the manifest has loaded", () => {
    expect(livePin(undefined, { documentId: "A", pageNumber: 1, sheetNumber: null, combinedPageNumber: 7 }))
      .toEqual({ page: 7, revised: false });
  });
});
