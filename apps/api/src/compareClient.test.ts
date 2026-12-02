import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./auth.js", () => ({ createInternalCompareTicket: async (projectId: string) => `ticket-for-${projectId}` }));

const { changeRfiText, compareCall, CompareNotFound, CompareUnavailable } = await import("./compareClient.js");

const change = { id: "C004", key: [1, 1, 4], type: "DIMENSION / VALUE", oldText: "12'-0\"", newText: "14'-6\"", verdict: "approved" as const, bbox: null };

describe("an approved drawing change as an RFI", () => {
  it("says what changed, where, between which sets, and asks one question", () => {
    const { subject, question } = changeRfiText("S101", change, "IFC set.pdf", "Rev 1 set.pdf");
    expect(subject).toBe("S101: dimension / value change C004");
    expect(question).toBe(
      "Between IFC set.pdf and Rev 1 set.pdf, S101 changes 12'-0\" to 14'-6\" (dimension / value change C004). " +
        "Please confirm the change is intended and coordinated with the other drawings.",
    );
  });

  it("without printed values it points at the marked location", () => {
    expect(changeRfiText("A101", { ...change, oldText: "", newText: "", type: "" }, null, null).question).toBe(
      "A101 shows a drawing change at the marked location (change C004). " +
        "Please confirm the change is intended and coordinated with the other drawings.",
    );
  });
});

describe("calls to Drawing Compare's server", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("carry a ticket for the one project they ask about", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ comparisons: [] })));
    vi.stubGlobal("fetch", fetchMock);
    await compareCall("p-1", "DELETE", "", { document: "d-1" });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [URL, RequestInit];
    expect(url.pathname).toBe("/internal/comparisons");
    expect(url.searchParams.get("project")).toBe("p-1");
    expect(url.searchParams.get("document")).toBe("d-1");
    expect((init.headers as Record<string, string>)["x-arcaligned-ticket"]).toBe("ticket-for-p-1");
  });

  it("say plainly when it is missing, refusing or not running", async () => {
    vi.stubGlobal("fetch", async () => new Response("", { status: 404 }));
    await expect(compareCall("p", "GET", "/x/changes")).rejects.toBeInstanceOf(CompareNotFound);
    vi.stubGlobal("fetch", async () => new Response("", { status: 403 }));
    await expect(compareCall("p", "GET", "")).rejects.toBeInstanceOf(CompareUnavailable);
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("fetch failed");
    });
    await expect(compareCall("p", "GET", "")).rejects.toBeInstanceOf(CompareUnavailable);
  });
});
