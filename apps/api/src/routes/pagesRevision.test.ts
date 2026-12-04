import { describe, expect, it } from "vitest";
import { replacingRevisions } from "./pages.js";

describe("a revision waiting for its earlier set to retire", () => {
  it("is left out of the viewer while that set is still live, and only then", () => {
    const docs = [
      { id: "old", previousVersionId: null },
      { id: "rev", previousVersionId: "old" },
      { id: "other", previousVersionId: "gone" }, // its earlier set is already superseded
    ];
    expect([...replacingRevisions(docs)]).toEqual(["rev"]);
    expect([...replacingRevisions(docs.slice(1))]).toEqual([]);
  });
});
