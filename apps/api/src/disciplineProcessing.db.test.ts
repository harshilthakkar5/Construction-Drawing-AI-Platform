import { randomUUID } from "node:crypto";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

/**
 * queueDueProcessing against a real, MIGRATED database — skipped unless
 * RFI_TEST_DATABASE_URL is set. A revision's first run is the quick pass, so the
 * worker keeps the old revision live until the new pages are sorted
 * (processing.py stage 3); this is what queues the run that retires it.
 */
const url = process.env.RFI_TEST_DATABASE_URL;

const added: { documentId: string }[] = [];
vi.mock("./queues.js", () => ({
  processDocumentQueue: { add: async (_name: string, data: { documentId: string }) => void added.push(data) },
  scrapeRegionQueue: {},
}));
vi.mock("./redis.js", () => ({ redis: { duplicate: () => ({}) } }));

describe.skipIf(!url)("queueing a revision whose old version is still live", () => {
  let queueDueProcessing: typeof import("./disciplineProcessing.js")["queueDueProcessing"];
  let prisma: typeof import("./db.js")["prisma"];
  const projectId = randomUUID();
  const oldId = randomUUID();
  const newId = randomUUID();

  beforeAll(async () => {
    process.env.DATABASE_URL = url;
    process.env.REDIS_URL ??= "redis://127.0.0.1:1";
    process.env.QDRANT_URL ??= "http://127.0.0.1:1";
    ({ prisma } = await import("./db.js"));
    ({ queueDueProcessing } = await import("./disciplineProcessing.js"));
    await prisma.$executeRawUnsafe(
      `INSERT INTO projects (id, name, "processDisciplines") VALUES ($1, 'revision test', '{structural}')`,
      projectId,
    );
    await prisma.$executeRawUnsafe(
      `INSERT INTO sheet_regions (id, "projectId", "relX", "relY", "relW", "relH") VALUES ($1, $2, 0.8, 0.8, 0.2, 0.2)`,
      randomUUID(),
      projectId,
    );
    for (const [id, previous, discipline] of [[oldId, null, "mechanical"], [newId, oldId, null]] as const) {
      await prisma.$executeRawUnsafe(
        `INSERT INTO documents (id, "projectId", filename, "spacesKey", pages, status, "previousVersionId")
         VALUES ($1, $2, 'set.pdf', 'k', 1, 'completed', $3)`,
        id,
        projectId,
        previous,
      );
      await prisma.$executeRawUnsafe(
        `INSERT INTO pages (id, "documentId", "pageNumber", "combinedPageNumber", discipline, "regionVersion")
         VALUES ($1, $2, 1, 1, $3, $4)`,
        randomUUID(),
        id,
        discipline,
        discipline ? 1 : null,
      );
    }
  });

  afterAll(async () => {
    await prisma?.project.deleteMany({ where: { id: projectId } });
  });

  beforeEach(() => void (added.length = 0));

  const sort = (discipline: string) =>
    prisma.$executeRawUnsafe(`UPDATE pages SET discipline = $1, "regionVersion" = 1 WHERE "documentId" = $2`, discipline, newId);

  it("waits while the new pages are unsorted", async () => {
    await queueDueProcessing(projectId);
    expect(added).toEqual([]);
  });

  it("queues the revision once sorted, even when none of its pages is chosen", async () => {
    await sort("mechanical");
    await queueDueProcessing(projectId);
    expect(added.map((a) => a.documentId)).toEqual([newId]);
  });

  it("stops once the old version is retired", async () => {
    await prisma.$executeRawUnsafe(`UPDATE documents SET "supersededAt" = now() WHERE id = $1`, oldId);
    await queueDueProcessing(projectId);
    expect(added).toEqual([]);
  });
});
