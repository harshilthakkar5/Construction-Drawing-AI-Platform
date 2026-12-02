import { prisma } from "./db.js";
import { presignGetObjectInternal } from "./s3.js";

/**
 * "Compare drawings" (Docs tab) hands Drawing Compare two drawing sets of one
 * project, paired sheet by sheet on the sheet numbers the title-block read
 * stored (`pages.sheetNumber`). Drawing Compare matches by file name, so it
 * cannot do this pairing itself from two whole sets.
 */
export interface SheetPair {
  sheet: string;
  oldPage: number;
  newPage: number;
}

interface PageSheet {
  pageNumber: number;
  sheetNumber: string | null;
}

const sheetKey = (s: string | null) => (s ?? "").trim().toUpperCase().replace(/\s+/g, "");

/** Sheets printed in both sets, in the new set's page order; a sheet number seen twice keeps its first page. */
export function pairSheets(oldPages: PageSheet[], newPages: PageSheet[]) {
  const firstPage = (pages: PageSheet[]) => {
    const byKey = new Map<string, PageSheet>();
    for (const p of [...pages].sort((a, b) => a.pageNumber - b.pageNumber)) {
      const key = sheetKey(p.sheetNumber);
      if (key && !byKey.has(key)) byKey.set(key, p);
    }
    return byKey;
  };
  const olds = firstPage(oldPages);
  const news = firstPage(newPages);
  const pairs: SheetPair[] = [];
  for (const [key, page] of news) {
    const old = olds.get(key);
    if (old) pairs.push({ sheet: page.sheetNumber!.trim(), oldPage: old.pageNumber, newPage: page.pageNumber });
  }
  return {
    pairs,
    newOnly: [...news.keys()].filter((k) => !olds.has(k)).length,
    oldOnly: [...olds.keys()].filter((k) => !news.has(k)).length,
  };
}

/** Both documents must belong to the project; null otherwise. */
async function documentsOf(projectId: string, oldDocumentId: string, newDocumentId: string) {
  if (oldDocumentId === newDocumentId) return null;
  const docs = await prisma.document.findMany({
    where: { projectId, id: { in: [oldDocumentId, newDocumentId] } },
    select: { id: true, filename: true, spacesKey: true, revision: true },
  });
  const old = docs.find((d) => d.id === oldDocumentId);
  const neu = docs.find((d) => d.id === newDocumentId);
  return old && neu ? { old, new: neu } : null;
}

/** `sheets`: compare only these sheet numbers (the dialog's "Choose sheets"); unset = every sheet in both. */
export async function comparePairs(projectId: string, oldDocumentId: string, newDocumentId: string, sheets?: string[]) {
  const docs = await documentsOf(projectId, oldDocumentId, newDocumentId);
  if (!docs) return null;
  const pages = (documentId: string) =>
    prisma.page.findMany({ where: { documentId }, select: { pageNumber: true, sheetNumber: true } });
  const [oldPages, newPages] = await Promise.all([pages(docs.old.id), pages(docs.new.id)]);
  const found = pairSheets(oldPages, newPages);
  const wanted = sheets && new Set(sheets.map(sheetKey));
  const pairs = wanted ? found.pairs.filter((p) => wanted.has(sheetKey(p.sheet))) : found.pairs;
  return { docs, ...found, pairs, all: found.pairs.length };
}

/** What Drawing Compare needs, with download links its SERVER can use. Built when the ticket is redeemed. */
export async function compareSpec(projectId: string, oldDocumentId: string, newDocumentId: string, sheets?: string[]) {
  const found = await comparePairs(projectId, oldDocumentId, newDocumentId, sheets);
  if (!found || found.pairs.length === 0) return null;
  const project = await prisma.project.findUnique({ where: { id: projectId }, select: { name: true } });
  const label = (d: { filename: string }) => d.filename.replace(/\.pdf$/i, "");
  return {
    projectId,
    oldDocumentId,
    newDocumentId,
    name:
      `${project?.name ?? "Project"} - ${label(found.docs.old)} vs ${label(found.docs.new)}` +
      (found.pairs.length === found.all ? "" : found.pairs.length === 1 ? ` (${found.pairs[0]!.sheet})` : ` (${found.pairs.length} sheets)`),
    old: { url: await presignGetObjectInternal(found.docs.old.spacesKey, 900), filename: found.docs.old.filename },
    new: { url: await presignGetObjectInternal(found.docs.new.spacesKey, 900), filename: found.docs.new.filename },
    pairs: found.pairs,
  };
}
