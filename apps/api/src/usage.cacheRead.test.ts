import { describe, expect, it } from "vitest";
import { cacheReadShare, estimateCostUsd } from "./usage.js";

describe("cache reads are priced at each model's own share", () => {
  it("is 0.05x on Sonnet 5.5, 0.025x on Fable 5.2 and 0.1x elsewhere", () => {
    expect(cacheReadShare("claude-sonnet-5-5")).toBe(0.05);
    expect(cacheReadShare("claude-sonnet-5-6-batch")).toBe(0.05);
    expect(cacheReadShare("claude-sonnet-5-5-batch")).toBe(0.05);
    expect(cacheReadShare("claude-fable-5-2")).toBe(0.025);
    expect(cacheReadShare("claude-haiku-5-5")).toBe(0.1);
    expect(cacheReadShare("gemini-3.6-flash")).toBe(0.1);
  });
  it("a million cached tokens on Sonnet 5.5 batch cost $0.05, not $0.10", () => {
    const row = { model: "claude-sonnet-5-5-batch", inputTokens: 0, outputTokens: 0, cacheReadTokens: 1_000_000, cacheWriteTokens: 0 };
    expect(estimateCostUsd(row)).toBeCloseTo(0.05, 6);
  });
});
