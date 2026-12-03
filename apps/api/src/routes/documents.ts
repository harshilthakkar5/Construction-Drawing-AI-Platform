import { Router } from "express";
import { objectKeys, type ProblemKind } from "@cdip/shared";
import { Prisma } from "@prisma/client";
import { z } from "zod";
import { createCompareTicket, currentUser } from "../auth.js";
import { deleteComparisons } from "../compareClient.js";
import { prisma } from "../db.js";
import { comparePairs } from "../drawingCompare.js";
import { processDocumentQueue } from "../queues.js";
import { FILENAME_EXCLUSION_REASON, looksLikeRfi } from "../rfiSources.js";
import { isValidPdfFilename, sanitizeFilename } from "../sanitize.js";
import { objectLooksLikePdf, scanUploadedObject } from "../scan.js";
import { deleteDocumentPoints } from "../qdrant.js";
import {
  PART_SIZE,
  abortMultipartUpload,
  completeMultipartUpload,
  createMultipartUpload,
  deleteObject,
  deletePrefix,
  listUploadedParts,
  objectExists,
  objectSize,
  presignGetObject,
  presignUploadPart,
} from "../s3.js";

/**
 * Direct-to-storage upload (large-file hard rules): the API only issues
 * presigned URLs and records rows — file bytes never pass through it.
 * Multipart is resumable: the client can list already-uploaded parts and
 * continue. Completion is server-side (ListParts → Complete), so the browser
 * never needs to read ETag headers cross-origin.
 *
 * Phase 5 adds: filename sanitization + size cap, %PDF magic validation and a
 * pluggable malware-scan hook after completion (both read at most a presigned
 * range — never the whole file), and FR-4 revisions via replacesDocumentId.
 */

/** A failure the upload route decided itself (the worker writes its own). */
function problem(kind: ProblemKind) {
  return { kind, at: new Date().toISOString() };
}

export const documentsRouter = Router({ mergeParams: true });

const projectParam = z.object({ projectId: z.string().uuid() });
const docParams = projectParam.extend({ documentId: z.string().uuid() });
const uploadParams = docParams.extend({ uploadId: z.string().min(1) });

/** 2 GiB per file — CLAUDE.md sizes whole sets at 100 MB – 1 GB+. */
const MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024;

const initiateSchema = z.object({
  filename: z.string().min(1).max(500),
  size: z
    .number()
    .int()
    .positive()
    .max(MAX_UPLOAD_BYTES, { message: `file exceeds ${MAX_UPLOAD_BYTES} bytes` }),
  /** FR-4: upload a new revision replacing an existing document. */
  replacesDocumentId: z.string().uuid().optional(),
});

documentsRouter.get("/", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const documents = await prisma.document.findMany({
    where: { projectId },
    orderBy: [{ createdAt: "asc" }, { id: "asc" }],
  });
  res.json(documents);
});

documentsRouter.post("/", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const { filename, size, replacesDocumentId } = initiateSchema.parse(req.body);
  await prisma.project.findUniqueOrThrow({ where: { id: projectId } });

  const safeName = sanitizeFilename(filename);
  if (!isValidPdfFilename(safeName)) {
    return void res.status(400).json({ error: "filename must be a .pdf name" });
  }

  let revision = 1;
  if (replacesDocumentId) {
    const previous = await prisma.document.findUniqueOrThrow({
      where: { id: replacesDocumentId, projectId },
    });
    // A revision still waiting for its sheets to be sorted has not superseded this one
    // yet, but it already replaces it: a second one would fail the unique link.
    const newer = await prisma.document.findFirst({ where: { previousVersionId: previous.id }, select: { id: true } });
    if (previous.supersededAt || newer) {
      return void res.status(409).json({ error: "this document has a newer revision. Replace the latest one." });
    }
    revision = previous.revision + 1;
  }

  const document = await prisma.document.create({
    data: {
      projectId,
      filename: safeName,
      spacesKey: "",
      pages: 0,
      revision,
      previousVersionId: replacesDocumentId ?? null,
      // An RFI uploaded for reference is the answer key, never review input.
      ...(looksLikeRfi(safeName) ? { includeInRfiAnalysis: false, rfiExclusionReason: FILENAME_EXCLUSION_REASON } : {}),
    },
  });
  const key = objectKeys.originalPdf(projectId, document.id);
  await prisma.document.update({ where: { id: document.id }, data: { spacesKey: key } });

  let uploadId: string;
  try {
    uploadId = await createMultipartUpload(key, "application/pdf");
  } catch (err) {
    // previousVersionId is unique: a row with no upload behind it would refuse every later revision of this document.
    await prisma.document.delete({ where: { id: document.id } }).catch(() => undefined);
    throw err;
  }
  res.status(201).json({
    documentId: document.id,
    uploadId,
    key,
    partSize: PART_SIZE,
    partCount: Math.max(1, Math.ceil(size / PART_SIZE)),
  });
});

/**
 * Keep a document out of RFI review input, or put it back. A historical RFI
 * is excluded automatically on upload (by name) and at ingest (by its text);
 * this is the person's override either way, and it records why. A review
 * already planned over the document is refused at Start as stale.
 */
documentsRouter.patch("/:documentId/rfi-analysis", async (req, res) => {
  const { projectId, documentId } = docParams.parse(req.params);
  const { include, reason } = z
    .object({ include: z.boolean(), reason: z.string().trim().max(300).optional() })
    .parse(req.body ?? {});
  const document = await prisma.document.update({
    where: { id: documentId, projectId },
    data: {
      includeInRfiAnalysis: include,
      // Never null once a person decided: the ingest-time check only excludes
      // a document nobody has decided about, and must not undo this choice.
      rfiExclusionReason: include ? "Included in RFI review by a person" : reason || "Excluded from RFI review by a person",
    },
  });
  res.json(document);
});

/** Presigned PUT URLs for a batch of part numbers. */
documentsRouter.post("/:documentId/upload/:uploadId/part-urls", async (req, res) => {
  const { projectId, documentId, uploadId } = uploadParams.parse(req.params);
  const { partNumbers } = z
    .object({ partNumbers: z.array(z.number().int().min(1).max(10000)).min(1).max(100) })
    .parse(req.body);
  const key = objectKeys.originalPdf(projectId, documentId);
  const urls = Object.fromEntries(
    await Promise.all(
      partNumbers.map(async (n) => [n, await presignUploadPart(key, uploadId, n)] as const),
    ),
  );
  res.json({ urls });
});

/** Already-uploaded parts — lets an interrupted upload resume. */
documentsRouter.get("/:documentId/upload/:uploadId/parts", async (req, res) => {
  const { projectId, documentId, uploadId } = uploadParams.parse(req.params);
  const key = objectKeys.originalPdf(projectId, documentId);
  const parts = await listUploadedParts(key, uploadId);
  res.json({ parts: parts.map((p) => ({ partNumber: p.PartNumber, size: p.Size })) });
});

documentsRouter.post("/:documentId/upload/:uploadId/complete", async (req, res) => {
  const { projectId, documentId, uploadId } = uploadParams.parse(req.params);
  const document = await prisma.document.findUniqueOrThrow({ where: { id: documentId, projectId } });
  const key = objectKeys.originalPdf(projectId, documentId);

  await completeMultipartUpload(key, uploadId);

  // The declared size was checked at the start, but part URLs carry no size: measure what arrived.
  if ((await objectSize(key)) > MAX_UPLOAD_BYTES) {
    await deleteObject(key).catch(() => {});
    await prisma.document.delete({ where: { id: documentId } }).catch(() => undefined);
    return void res.status(413).json({ error: "This file is larger than the 2 GB upload limit." });
  }

  // Content validation: reject anything that isn't actually a PDF.
  if (!(await objectLooksLikePdf(key))) {
    await deleteObject(key).catch(() => {});
    await prisma.document.update({ where: { id: documentId }, data: { status: "failed", problem: problem("not_pdf") } });
    return void res.status(422).json({ error: "uploaded file is not a PDF" });
  }

  // Malware-scan hook (no-op unless MALWARE_SCAN_URL is configured; scanner
  // failures block the file rather than waving it through).
  let verdict: Awaited<ReturnType<typeof scanUploadedObject>>;
  try {
    verdict = await scanUploadedObject(key);
  } catch (err) {
    console.error("malware scan failed", err);
    await prisma.document.update({ where: { id: documentId }, data: { status: "failed", problem: problem("scan_unavailable") } });
    return void res.status(502).json({ error: "upload rejected: the malware scan is unavailable" });
  }
  if (verdict === "infected") {
    await deleteObject(key).catch(() => {});
    await prisma.document.update({ where: { id: documentId }, data: { status: "failed", problem: problem("malware") } });
    return void res.status(422).json({ error: "upload failed malware scan" });
  }

  await processDocumentQueue.add("process", {
    projectId,
    documentId,
    spacesKey: key,
  });
  res.json({ documentId, status: document.status });
});

/** Re-enqueue processing for a stuck or failed document. Safe to repeat: the
 * pipeline resumes — pages that already finished are skipped, so a document
 * that died at page N continues from page N. Use when a job exhausted its
 * retries or the worker died mid-run (status frozen at "processing"). */
documentsRouter.post("/:documentId/reprocess", async (req, res) => {
  const { projectId, documentId } = docParams.parse(req.params);
  const document = await prisma.document.findUniqueOrThrow({
    where: { id: documentId, projectId },
  });
  if (document.supersededAt) {
    return void res.status(409).json({ error: "this document has a newer revision. Reprocess the latest one." });
  }
  if (document.status === "completed") {
    return void res.status(409).json({ error: "document already completed" });
  }
  // A missing original means the upload never completed or validation deleted
  // it — retrying would 404 forever. The only fix is deleting + re-uploading.
  if (!(await objectExists(document.spacesKey))) {
    return void res.status(409).json({
      error: "the original PDF is missing (the upload did not finish or was rejected). Delete this document and upload it again.",
    });
  }
  await prisma.document.update({ where: { id: documentId }, data: { status: "uploaded", progress: Prisma.DbNull, problem: Prisma.DbNull } });
  await processDocumentQueue.add("process", {
    projectId,
    documentId,
    spacesKey: document.spacesKey,
  });
  console.log(`[reprocess] document ${documentId} re-queued for project ${projectId}`);
  res.json({ documentId, status: "uploaded" });
});

/**
 * Re-queue processing for every completed document in the project. Use after
 * flipping a worker switch — e.g. documents processed with
 * EMBEDDINGS_ENABLED=false have chunks but no vectors; re-running indexes them
 * (already-processed pages are skipped, so this is cheap).
 *
 * `{"reembed": true}` additionally clears every chunk's embeddingId first.
 * That is what a change of EMBEDDING_PROVIDER, EMBEDDING_MODEL or
 * EMBEDDING_DIM needs: the worker embeds chunks whose embeddingId is NULL, so
 * without this the run queues every document and embeds nothing, leaving the
 * new collection empty and chat answering from nowhere. It re-embeds the whole
 * project from scratch — the one call in this app that knowingly spends the
 * full index cost, so it is opt-in rather than the default.
 */
const reindexSchema = z.object({ reembed: z.boolean().optional().default(false) });

documentsRouter.post("/reindex", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const { reembed } = reindexSchema.parse(req.body ?? {});

  let cleared = 0;
  if (reembed) {
    // Point ID == chunk ID, so the old vectors are simply overwritten when the
    // collection is unchanged, and left untouched in the previous collection
    // when QDRANT_COLLECTION moved — which is what makes a provider switch
    // reversible.
    ({ count: cleared } = await prisma.chunk.updateMany({
      where: { page: { document: { projectId } }, embeddingId: { not: null } },
      data: { embeddingId: null },
    }));
    console.log(`[reindex] cleared ${cleared} embedding ids for project ${projectId}`);
  }
  const documents = await prisma.document.findMany({
    where: { projectId, supersededAt: null, status: { in: ["completed", "failed"] } },
    select: { id: true, spacesKey: true },
  });
  let queued = 0;
  for (const document of documents) {
    if (!(await objectExists(document.spacesKey))) continue; // original is gone
    await prisma.document.update({ where: { id: document.id }, data: { status: "uploaded", progress: Prisma.DbNull, problem: Prisma.DbNull } });
    await processDocumentQueue.add("process", {
      projectId,
      documentId: document.id,
      spacesKey: document.spacesKey,
    });
    queued++;
  }
  console.log(`[reindex] re-queued ${queued}/${documents.length} documents for project ${projectId}`);
  res.json({ queued, total: documents.length, cleared });
});

/** Delete one document everywhere: DB rows (cascade to pages/chunks), its
 * storage prefix (original + page images/thumbs/text), and Qdrant points.
 * The recovery path for broken uploads, and general per-document cleanup. */
documentsRouter.delete("/:documentId", async (req, res) => {
  const { projectId, documentId } = docParams.parse(req.params);
  await prisma.document.findUniqueOrThrow({ where: { id: documentId, projectId } });
  await prisma.document.delete({ where: { id: documentId } });
  const tag = `[cleanup doc ${documentId.slice(0, 8)}]`;
  // Remove pending jobs first — they would retry against the deleted row.
  try {
    const jobs = [
      ...(await processDocumentQueue.getWaiting(0, 999)),
      ...(await processDocumentQueue.getDelayed(0, 999)),
      ...(await processDocumentQueue.getFailed(0, 999)),
    ];
    let removed = 0;
    for (const job of jobs) {
      if ((job.data as { documentId?: string }).documentId !== documentId) continue;
      await job.remove().then(
        () => removed++,
        () => {},
      );
    }
    console.log(`${tag} queues: removed ${removed} pending jobs`);
  } catch (err) {
    console.error(`${tag} queue cleanup FAILED`, err);
  }
  try {
    const removed = await deletePrefix(`projects/${projectId}/pdfs/${documentId}/`);
    console.log(`${tag} storage: deleted ${removed} objects`);
  } catch (err) {
    console.error(`${tag} storage cleanup FAILED`, err);
  }
  try {
    await deleteDocumentPoints(documentId);
    console.log(`${tag} qdrant: deleted points`);
  } catch (err) {
    console.error(`${tag} qdrant cleanup FAILED`, err);
  }
  void deleteComparisons(projectId, documentId); // comparisons made from this set; never holds up the delete
  res.status(204).end();
});

documentsRouter.post("/:documentId/upload/:uploadId/abort", async (req, res) => {
  const { projectId, documentId, uploadId } = uploadParams.parse(req.params);
  const key = objectKeys.originalPdf(projectId, documentId);
  await abortMultipartUpload(key, uploadId).catch(() => {});
  // Scoped to the project: by id alone, a member of one project could delete another project's document.
  await prisma.document.deleteMany({ where: { id: documentId, projectId } });
  res.status(204).end();
});

// "Compare drawings": which sheets two sets share, then a Drawing Compare ticket that opens them.
const compareSchema = z.object({ oldDocumentId: z.string().uuid(), newDocumentId: z.string().uuid() });

documentsRouter.get("/compare-pairs", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const { oldDocumentId, newDocumentId } = compareSchema.parse(req.query);
  const found = await comparePairs(projectId, oldDocumentId, newDocumentId);
  if (!found) return void res.status(404).json({ error: "Choose two different drawing sets of this project." });
  res.json({ pairs: found.pairs, oldOnly: found.oldOnly, newOnly: found.newOnly });
});

const compareTicketSchema = compareSchema.extend({
  sheets: z.array(z.string().min(1).max(100)).min(1).max(5000).optional(),
});

documentsRouter.post("/compare-ticket", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const { oldDocumentId, newDocumentId, sheets } = compareTicketSchema.parse(req.body);
  const found = await comparePairs(projectId, oldDocumentId, newDocumentId, sheets);
  if (!found) return void res.status(404).json({ error: "Choose two different drawing sets of this project." });
  if (found.pairs.length === 0) {
    return void res
      .status(409)
      .json({ error: sheets ? "None of the chosen sheets is in both drawing sets." : "No sheet number appears in both drawing sets." });
  }
  const ticket = await createCompareTicket(currentUser(req).id, { projectId, oldDocumentId, newDocumentId, sheets });
  res.json({ ticket, sheets: found.pairs.length });
});

/** Redirect to a presigned GET of the original PDF (viewer + verification).
 * This is the ONLY media path: everything is presigned-URL access. */
documentsRouter.get("/:documentId/file", async (req, res) => {
  const { projectId, documentId } = docParams.parse(req.params);
  // requireProjectMember checked :projectId only, so the document must be looked up inside it.
  const document = await prisma.document.findFirst({ where: { id: documentId, projectId } });
  if (!document) return void res.status(404).json({ error: "document not found" });
  res.redirect(302, await presignGetObject(document.spacesKey));
});
