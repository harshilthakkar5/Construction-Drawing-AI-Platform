import { Router } from "express";
import { PROJECT_ROLE_VALUES, UNSORTED, objectKeys } from "@cdip/shared";
import { z } from "zod";
import { prisma } from "../db.js";
import { buildPageManifest, findManifestEntry } from "../manifest.js";
import { presignGetObject } from "../s3.js";
import { chooseDisciplines, processingState, queueDueProcessing } from "../disciplineProcessing.js";
import { scrapeRegionQueue } from "../queues.js";

/**
 * Combined-view endpoints. buildPageManifest/findManifestEntry are the
 * canonical numbering; stored pages.combinedPageNumber (worker-written with
 * the same ordering rule) is the denormalized copy used for citations later.
 *
 * Phase 5: superseded document revisions (FR-4) are excluded — the manifest
 * always shows the latest revision of each drawing set. Manifest entries also
 * carry the PDF page size so the viewer can scale bbox highlights (FR-19).
 */
export const pagesRouter = Router({ mergeParams: true });

const projectParam = z.object({ projectId: z.string().uuid() });
const pageParams = projectParam.extend({ combined: z.coerce.number().int().min(1) });

async function manifestDocs(projectId: string) {
  return prisma.document.findMany({
    where: { projectId, supersededAt: null },
    select: { id: true, filename: true, pages: true, createdAt: true, previousVersionId: true },
  });
}

/**
 * A revision whose earlier set is still live: the worker keeps that set until the
 * revision's pages are sorted and processed (processing.py stage 3). The viewer shows
 * the earlier set alone until then, or every sheet appears twice. Numbering still
 * counts the revision, so the stored combined numbers keep matching.
 */
export function replacingRevisions(docs: { id: string; previousVersionId: string | null }[]): Set<string> {
  const live = new Set(docs.map((d) => d.id));
  return new Set(docs.filter((d) => d.previousVersionId && live.has(d.previousVersionId)).map((d) => d.id));
}

pagesRouter.get("/manifest", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  await prisma.project.findUniqueOrThrow({ where: { id: projectId } });

  const docs = await manifestDocs(projectId);
  const waiting = replacingRevisions(docs);
  const entries = buildPageManifest(docs).filter((e) => !waiting.has(e.documentId));

  // Every stored page, not just the rendered ones: a page can carry a
  // discipline before its image lands, and the viewer's category filter reads
  // that per page (a discipline's pages are often non-contiguous).
  const stored = await prisma.page.findMany({
    where: { document: { projectId, supersededAt: null } },
    select: {
      documentId: true,
      pageNumber: true,
      imageUrl: true,
      pdfWidth: true,
      pdfHeight: true,
      rotation: true,
      discipline: true,
      sheetNumber: true,
      sheetKind: true,
      level: true,
      sheetTitle: true,
      levels: true,
      sheetRefs: true,
      fullyProcessed: true,
    },
  });
  const storedByKey = new Map(stored.map((p) => [`${p.documentId}:${p.pageNumber}`, p]));

  res.json(
    entries.map((e) => {
      const page = storedByKey.get(`${e.documentId}:${e.pageNumber}`);
      return {
        ...e,
        hasImage: page?.imageUrl != null,
        pageWidth: page?.pdfWidth ?? null,
        pageHeight: page?.pdfHeight ?? null,
        rotation: page?.rotation ?? null,
        discipline: page?.discipline ?? null,
        sheetNumber: page?.sheetNumber ?? null,
        sheetKind: page?.sheetKind ?? null,
        level: page?.level ?? null,
        sheetTitle: page?.sheetTitle ?? null,
        levels: page?.levels ?? [],
        sheetRefs: page?.sheetRefs ?? [],
        processed: page?.fullyProcessed ?? false,
      };
    }),
  );
});

async function resolvePage(projectId: string, combined: number) {
  const entry = findManifestEntry(await manifestDocs(projectId), combined);
  if (!entry) return undefined;
  return { projectId, ...entry };
}

/**
 * How long the browser may reuse a media redirect.
 *
 * Every request re-signs the storage URL, so without this the redirect target
 * changed on each load and the browser treated an already-downloaded page image
 * as a brand-new resource — re-opening a project re-fetched every page it
 * showed. Caching the 302 means the same presigned URL comes back, so the image
 * itself is served from the browser cache.
 *
 * `private` because the URL is a capability: it must not be held by a shared
 * proxy. Well inside the 1-hour presign expiry, so a cached redirect can never
 * point at an expired signature. Rendered pages are immutable — reprocessing a
 * document writes the same key — so a stale window costs nothing.
 */
const MEDIA_REDIRECT_CACHE = "private, max-age=600";

pagesRouter.get("/pages/:combined/image", async (req, res) => {
  const { projectId, combined } = pageParams.parse(req.params);
  const entry = await resolvePage(projectId, combined);
  if (!entry) return void res.status(404).json({ error: "page not found" });
  res.set("Cache-Control", MEDIA_REDIRECT_CACHE);
  res.redirect(
    302,
    await presignGetObject(objectKeys.pageImage(projectId, entry.documentId, entry.pageNumber)),
  );
});

/**
 * "Why did this sheet get that discipline?" — the text the region scrape read
 * on this page, how it was read, and what the classifier made of it. The
 * answer to a mis-categorized sheet is almost always a box that is too tight.
 */
pagesRouter.get("/pages/:combined/region-text", async (req, res) => {
  const { projectId, combined } = pageParams.parse(req.params);
  const entry = await resolvePage(projectId, combined);
  if (!entry) return void res.status(404).json({ error: "page not found" });
  const page = await prisma.page.findUnique({
    where: {
      documentId_pageNumber: { documentId: entry.documentId, pageNumber: entry.pageNumber },
    },
    select: {
      sheetRegionText: true,
      regionMethod: true,
      regionVersion: true,
      sheetNumber: true,
      discipline: true,
      disciplineSource: true,
    },
  });
  if (!page) return void res.status(404).json({ error: "page not processed yet" });
  res.json({ combinedPageNumber: combined, ...page });
});

pagesRouter.get("/pages/:combined/thumb", async (req, res) => {
  const { projectId, combined } = pageParams.parse(req.params);
  const entry = await resolvePage(projectId, combined);
  if (!entry) return void res.status(404).json({ error: "page not found" });
  res.set("Cache-Control", MEDIA_REDIRECT_CACHE);
  res.redirect(
    302,
    await presignGetObject(objectKeys.pageThumb(projectId, entry.documentId, entry.pageNumber)),
  );
});

/** Which disciplines are processed (OCR + search), and how far each has got. */
pagesRouter.get("/processing", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  res.json(await processingState(projectId));
});

const DISCIPLINES = new Set<string>([...PROJECT_ROLE_VALUES, "other"]);
const DISCIPLINE = z.string().refine((v) => DISCIPLINES.has(v), "unknown discipline");
// "unclassified" is what the title-block read writes when no page of a set has a sheet number.
const DISCIPLINE_OR_UNSORTED = z
  .string()
  .refine((v) => DISCIPLINES.has(v) || v === UNSORTED || v === "unclassified", "unknown discipline");

/** "Start processing" / "Process now" / "Process all remaining". Adds to the
 * project's choice (never removes) and queues the documents with work. */
pagesRouter.post("/processing", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const body = z
    .object({ disciplines: z.array(DISCIPLINE_OR_UNSORTED).max(50).default([]), all: z.boolean().default(false) })
    .parse(req.body ?? {});
  const queued = await chooseDisciplines(projectId, body.disciplines, body.all);
  res.status(202).json({ queued, state: await processingState(projectId) });
});

/** Move one page to another discipline by hand. The title-block read is re-run
 * so the discipline groups follow, and keeps this choice (disciplineSource
 * "manual"). A page moved into a processed discipline is then processed. */
pagesRouter.patch("/pages/:combined/discipline", async (req, res) => {
  const { projectId, combined } = pageParams.parse(req.params);
  const { discipline } = z
    .object({ discipline: DISCIPLINE })
    .parse(req.body ?? {});
  const entry = await resolvePage(projectId, combined);
  if (!entry) return void res.status(404).json({ error: "page not found" });
  const updated = await prisma.page.updateMany({
    where: { documentId: entry.documentId, pageNumber: entry.pageNumber },
    data: { discipline, disciplineSource: "manual" },
  });
  if (!updated.count) return void res.status(404).json({ error: "page not processed yet" });
  const region = await prisma.sheetRegion.findUnique({ where: { projectId } });
  if (region) {
    // Regroups the disciplines; its completion queues the full pass if due.
    await scrapeRegionQueue.add("scrape", { projectId, regionVersion: region.version });
  } else {
    await queueDueProcessing(projectId);
  }
  res.json({ combinedPageNumber: combined, discipline });
});
