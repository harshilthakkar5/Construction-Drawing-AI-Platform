import { createInternalCompareTicket } from "./auth.js";

/**
 * Calls to Drawing Compare's server about ONE project's comparisons (its `web/internal_api.py`).
 * Each carries a fresh one-time ticket for that project, which Drawing Compare redeems with this
 * API — the same mechanism as the sidebar sign-in, so no key is shared between the two apps.
 * `COMPARE_INTERNAL_URL` is where THIS server reaches it: http://compare:8000 inside Docker
 * (deploy/docker-compose.compare.yml sets it), port 8100 on this machine otherwise.
 */
export class CompareUnavailable extends Error {}
export class CompareNotFound extends Error {}

const base = () => (process.env.COMPARE_INTERNAL_URL || "http://localhost:8100").replace(/\/+$/, "");

export async function compareCall<T>(
  projectId: string,
  method: "GET" | "DELETE",
  path: string,
  params: Record<string, string> = {},
): Promise<T> {
  const url = new URL(`${base()}/internal/comparisons${path}`);
  url.searchParams.set("project", projectId);
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
  const ticket = await createInternalCompareTicket(projectId);
  let res: Response;
  try {
    res = await fetch(url, { method, headers: { "x-arcaligned-ticket": ticket }, signal: AbortSignal.timeout(20_000) });
  } catch {
    throw new CompareUnavailable("Drawing Compare could not be reached.");
  }
  if (res.status === 404) throw new CompareNotFound("That comparison was not found.");
  if (!res.ok) throw new CompareUnavailable(`Drawing Compare answered ${res.status}.`);
  return (await res.json()) as T;
}

/** Remove a project's comparisons (all, or those of one drawing set). Never blocks the delete that asks. */
export async function deleteComparisons(projectId: string, documentId?: string): Promise<void> {
  await compareCall<{ deleted: number }>(projectId, "DELETE", "", documentId ? { document: documentId } : {})
    .then((r) => r.deleted && console.log(`[compare] deleted ${r.deleted} comparison(s) of ${projectId.slice(0, 8)}`))
    .catch((err) => console.warn(`[compare] comparisons of ${projectId.slice(0, 8)} not deleted: ${err.message}`));
}

export interface ComparisonSummary {
  id: string;
  /** Never reused, unlike `id` (a folder name): what an RFI made from a change records. */
  uid: string;
  name: string;
  created: number;
  oldDocumentId: string;
  newDocumentId: string;
  old: string | null;
  new: string | null;
  sheets: number;
  /** The sheet numbers it holds: what reopening it asks for, so a one-sheet comparison is not rebuilt whole. */
  sheetNames: string[];
  compared: number;
  changes: number;
  approved: number;
  denied: number;
}

export interface CompareChange {
  id: string;
  key: number[];
  type: string;
  oldText: string;
  newText: string;
  verdict: "approved" | "denied" | null;
  bbox: { x: number; y: number; width: number; height: number } | null;
}

export interface SheetChanges {
  key: string;
  sheet: string;
  oldPage: number | null;
  newPage: number | null;
  compared: boolean;
  changes: CompareChange[];
}

/** The RFI an approved change becomes: what changed, where, and one question. */
export function changeRfiText(sheet: string, change: CompareChange, oldSet: string | null, newSet: string | null) {
  const kind = change.type ? change.type.toLowerCase() : "drawing";
  const between = oldSet && newSet ? `Between ${oldSet} and ${newSet}, ` : "";
  const what =
    change.oldText && change.newText
      ? `${sheet} changes ${change.oldText} to ${change.newText} (${kind} change ${change.id}).`
      : `${sheet} shows a ${kind} change at the marked location (change ${change.id}).`;
  return {
    subject: `${sheet}: ${kind} change ${change.id}`.slice(0, 200),
    question: `${between}${what} Please confirm the change is intended and coordinated with the other drawings.`,
  };
}
