import { describe, expect, it, vi } from "vitest";

const store = new Map<string, string>();
vi.mock("./redis.js", () => ({
  redis: {
    set: async (k: string, v: string, _ex: string, ttl: number) => {
      expect(ttl).toBe(60);
      store.set(k, v);
    },
    getdel: async (k: string) => {
      const v = store.get(k) ?? null;
      store.delete(k);
      return v;
    },
  },
}));
vi.mock("./db.js", () => ({
  prisma: { user: { findUnique: async ({ where }: { where: { id: string } }) => ({ id: where.id }) } },
}));

const { createCompareTicket, createInternalCompareTicket, redeemCompareTicket } = await import("./auth.js");

describe("Drawing Compare sign-in ticket", () => {
  it("names its user once, then is spent", async () => {
    const ticket = await createCompareTicket("user-1");
    expect(ticket).toMatch(/^[a-f0-9]{64}$/);
    expect(await redeemCompareTicket(ticket)).toEqual({ user: { id: "user-1" } });
    expect(await redeemCompareTicket(ticket)).toBeNull();
  });

  it("carries what to open", async () => {
    const compare = { projectId: "p", oldDocumentId: "a", newDocumentId: "b" };
    const ticket = await createCompareTicket("user-1", compare);
    expect(await redeemCompareTicket(ticket)).toEqual({ user: { id: "user-1" }, compare });
  });

  it("a server-to-server ticket names only its project, and no person", async () => {
    const ticket = await createInternalCompareTicket("p-9");
    expect(await redeemCompareTicket(ticket)).toEqual({ internal: "p-9" });
    expect(await redeemCompareTicket(ticket)).toBeNull();
  });

  it("refuses anything not shaped like a ticket without asking Redis", async () => {
    store.set("compare-ticket:*", JSON.stringify({ userId: "user-2" }));
    expect(await redeemCompareTicket("*")).toBeNull();
    expect(store.has("compare-ticket:*")).toBe(true);
  });
});
