import { Router } from "express";
import { z } from "zod";
import { currentUser } from "../auth.js";
import {
  changeRfiText,
  compareCall,
  CompareNotFound,
  CompareUnavailable,
  type ComparisonSummary,
  type SheetChanges,
} from "../compareClient.js";
import { prisma } from "../db.js";
import { createRfi, recordEvent, resolvePins, toDto } from "../rfiStore.js";

/**
 * Drawing comparisons of this project (Docs tab). Drawing Compare holds them; this router reads
 * them for the project's members (requireProjectMember guards the mount), places each change on
 * the main viewer's page, and turns an APPROVED change into an RFI.
 */
export const comparisonsRouter = Router({ mergeParams: true });

const projectParam = z.object({ projectId: z.string().uuid() });
const comparisonParams = projectParam.extend({ comparisonId: z.string().min(1).max(200) });

const unavailable = (res: import("express").Response, err: unknown) => {
  if (err instanceof CompareNotFound) return void res.status(404).json({ error: err.message });
  if (err instanceof CompareUnavailable) {
    return void res.status(503).json({ error: "Drawing Compare is not running or not reachable right now." });
  }
  throw err;
};

/** RFIs already made from a change, by its reference, so the list shows "RFI 12" instead of a button. */
async function rfisFromChanges(projectId: string) {
  const events = await prisma.rfiEvent.findMany({
    where: { kind: "created", rfi: { projectId, status: { not: "voided" } }, detail: { path: ["source"], equals: "drawing_change" } },
    select: { detail: true, rfi: { select: { number: true } } },
  });
  return new Map(events.map((e) => [String((e.detail as { changeRef?: string }).changeRef), e.rfi.number]));
}

comparisonsRouter.get("/", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  try {
    res.json(await compareCall<{ comparisons: ComparisonSummary[] }>(projectId, "GET", ""));
  } catch (err) {
    unavailable(res, err);
  }
});

comparisonsRouter.get("/:comparisonId/changes", async (req, res) => {
  const { projectId, comparisonId } = comparisonParams.parse(req.params);
  let data: ComparisonSummary & { sheetChanges: SheetChanges[] };
  try {
    data = await compareCall(projectId, "GET", `/${encodeURIComponent(comparisonId)}/changes`);
  } catch (err) {
    return unavailable(res, err);
  }
  // Each sheet's page in the main viewer: the new set's page, as numbered in this project now.
  const pages = await prisma.page.findMany({
    where: { documentId: data.newDocumentId, document: { projectId } },
    select: { pageNumber: true, combinedPageNumber: true },
  });
  const combined = new Map(pages.map((p) => [p.pageNumber, p.combinedPageNumber]));
  const made = await rfisFromChanges(projectId);
  res.json({
    ...data,
    sheetChanges: data.sheetChanges.map((s) => ({
      ...s,
      combinedPageNumber: s.newPage == null ? null : (combined.get(s.newPage) ?? null),
      changes: s.changes.map((c) => ({ ...c, rfiNumber: made.get(changeRef(data.uid, s.key, c)) ?? null })),
    })),
  });
});

const changeRef = (uid: string, sheetKey: string, c: { key: number[] }) => `${uid}:${sheetKey}:${c.key.join("-")}`;

const rfiBody = z.object({ sheetKey: z.string().min(1).max(200), changeId: z.string().min(1).max(20) });

comparisonsRouter.post("/:comparisonId/rfi", async (req, res) => {
  const { projectId, comparisonId } = comparisonParams.parse(req.params);
  const { sheetKey, changeId } = rfiBody.parse(req.body);
  const actor = currentUser(req);
  let data: ComparisonSummary & { sheetChanges: SheetChanges[] };
  try {
    // Read from Drawing Compare, never from the request: the verdict and the text must be what it holds.
    data = await compareCall(projectId, "GET", `/${encodeURIComponent(comparisonId)}/changes`);
  } catch (err) {
    return unavailable(res, err);
  }
  const sheet = data.sheetChanges.find((s) => s.key === sheetKey);
  const change = sheet?.changes.find((c) => c.id === changeId);
  if (!sheet || !change) return void res.status(404).json({ error: "That change was not found." });
  if (change.verdict !== "approved") {
    return void res.status(409).json({ error: "Approve the change in Drawing Compare first." });
  }
  const ref = changeRef(data.uid, sheet.key, change);
  const existing = (await rfisFromChanges(projectId)).get(ref);
  if (existing != null) return void res.status(409).json({ error: `RFI ${String(existing).padStart(3, "0")} was already made from this change.` });

  const { pins, discipline } = await resolvePins(
    projectId,
    sheet.newPage == null ? [] : [{ documentId: data.newDocumentId, pageNumber: sheet.newPage, bbox: change.bbox }],
    { dropForeign: true },
  );
  const text = changeRfiText(sheet.sheet, change, data.old, data.new);
  const created = await prisma.$transaction((tx) =>
    createRfi(tx, projectId, {
      ...text,
      status: "draft",
      discipline,
      createdById: actor.id,
      source: "generated",
      checkType: "drawing_change",
      pins,
    }),
  );
  await recordEvent(created.id, actor.id, "created", {
    number: created.number,
    source: "drawing_change",
    changeRef: ref,
    comparison: data.name,
  });
  console.log(`[compare] RFI ${created.number} made from ${ref} in project ${projectId.slice(0, 8)}`);
  res.status(201).json(toDto(created));
});
