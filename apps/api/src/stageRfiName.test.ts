import { describe, expect, it } from "vitest";
import { stageRfiName } from "@cdip/shared";

describe("a stage's default RFI name", () => {
  it("is the stage's name", () => expect(stageRfiName("Deep Foundations", "Level 1", [])).toBe("Deep Foundations"));
  it("adds the levels only when the name is taken, ignoring case", () =>
    expect(stageRfiName("Deep Foundations", "Level 1", ["deep foundations "])).toBe("Deep Foundations, Level 1"));
  it("numbers it when the levels are taken too, or none were picked", () => {
    expect(stageRfiName("Deep Foundations", "Level 1", ["Deep Foundations", "Deep Foundations, Level 1"])).toBe("Deep Foundations (2)");
    expect(stageRfiName("Deep Foundations", "", ["Deep Foundations", "Deep Foundations (2)"])).toBe("Deep Foundations (3)");
  });
});
