import { randomUUID } from "node:crypto";
import type { AddressInfo } from "node:net";
import type { Server } from "node:http";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

/** The dashboard and project list count only live sets, against a real, migrated database. */
const url = process.env.RFI_TEST_DATABASE_URL;

describe.skipIf(!url)("dashboard counts", () => {
  let server: Server;
  let base: string;
  let prisma: typeof import("../db.js")["prisma"];
  const projectId = randomUUID();
  const oldId = randomUUID();

  beforeAll(async () => {
    process.env.DATABASE_URL = url;
    process.env.REDIS_URL ??= "redis://127.0.0.1:1";
    process.env.QDRANT_URL ??= "http://127.0.0.1:1";
    ({ prisma } = await import("../db.js"));
    const express = (await import("express")).default;
    const { dashboardRouter } = await import("./dashboard.js");
    const app = express();
    app.use((req, _res, next) => {
      (req as unknown as { user: { id: string } }).user = { id: randomUUID() };
      next();
    });
    app.use("/dashboard", dashboardRouter);
    server = app.listen(0);
    base = `http://127.0.0.1:${(server.address() as AddressInfo).port}/dashboard`;
    // Ownerless, so any signed-in user sees it.
    await prisma.$executeRawUnsafe(`INSERT INTO projects (id, name) VALUES ($1, 'dashboard counts')`, projectId);
    await prisma.document.createMany({
      data: [
        { id: oldId, projectId, filename: "tower.pdf", spacesKey: "k1", pages: 4 },
        { projectId, filename: "mechanical.pdf", spacesKey: "k2", pages: 2 },
        { projectId, filename: "tower rev 2.pdf", spacesKey: "k3", pages: 5, previousVersionId: oldId },
      ],
    });
  });

  afterAll(async () => {
    server?.close();
    await prisma?.project.deleteMany({ where: { id: projectId } });
    await prisma?.$disconnect();
  });

  const row = async () => {
    const res = await fetch(base);
    expect(res.status).toBe(200);
    const body = (await res.json()) as { projects: { id: string; documents: number; pages: number }[] };
    return body.projects.find((p) => p.id === projectId);
  };

  it("leaves out a revision still waiting to replace its set", async () => {
    expect(await row()).toMatchObject({ documents: 2, pages: 6 });
  });

  it("counts the revision, and not the set it replaced, once it takes over", async () => {
    await prisma.document.update({ where: { id: oldId }, data: { supersededAt: new Date() } });
    expect(await row()).toMatchObject({ documents: 2, pages: 7 });
  });
});
