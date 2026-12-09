import { Router } from "express";
import { z } from "zod";
import {
  libraryCatalogueIds,
  RFI_REVIEW_INPUT_LIMITS,
  RFI_REVIEW_SHEETS_GUARD,
  RFI_SET_MAX_ELEMENTS,
  RFI_SET_NAME_CHARS,
  reviewThinkingCapability,
  rfiSettingsOf,
  type RfiReviewDepth,
  type RfiReviewEstimateDto,
  type RfiReviewLimitsDto,
  type RfiReviewThinking,
  type RfiSetDetailDto,
  type RfiSetDto,
  type RfiSetItem,
} from "@cdip/shared";
import { currentUser } from "../auth.js";
import { prisma } from "../db.js";
import { summaryLimiter } from "../rateLimit.js";
import { buildLibrary, library } from "../rfiLibrary.js";
import { PlanError, estimateFor, planReview, resolveSettings, reviewModelOptions, toReviewDto } from "../rfiReviewPlanner.js";
import { estimateSharedReading, type ReviewScope } from "../rfiReviewRules.js";
import { changedElements, pricedChecks, setCost, setPlanRequest, typicalScope } from "../rfiSets.js";
import { estimateCostUsd } from "../usage.js";
import { toCandidateDto } from "../rfiStore.js";
import { customElementsOf } from "./rfiLibrary.js";
import { planBody, queuedReviewJobs, startReview } from "./rfiReview.js";

/**
 * Named RFIs ("Create RFI"): a person names one, picks the sheets and the
 * library elements with their questions, and the RFI plans one targeted review
 * per element. Its findings are those reviews' findings. Planning spends no
 * review-model call and shows the summed price; Start starts every review.
 */
export const rfiSetsRouter = Router({ mergeParams: true });

/** The library element a review run answers (its own id when it has none). */
function elementOf(run: { id: string; scope: unknown }): string {
  return (run.scope as { library?: { element?: { id?: string } } } | null)?.library?.element?.id ?? run.id;
}

const projectParam = z.object({ projectId: z.string().uuid() });
const setParams = projectParam.extend({ setId: z.string().uuid() });
const createBody = z.object({
  name: z.string().trim().min(1).max(RFI_SET_NAME_CHARS),
  sheets: z.array(z.string().trim().min(1).max(40)).min(1).max(RFI_REVIEW_SHEETS_GUARD),
  items: z
    .array(z.object({ elementId: z.string().min(1).max(40), questionIds: z.array(z.string().min(1).max(60)).min(1).max(60) }))
    .min(1)
    .max(RFI_SET_MAX_ELEMENTS),
});

/** A quick price: any library elements, with or without questions ticked yet. */
const estimateBody = z.object({
  items: z
    .array(z.object({ elementId: z.string().min(1).max(40), questionIds: z.array(z.string().min(1).max(60)).max(60) }))
    .max(200),
});
/** Same shape as create; an edit replaces the RFI's name, sheets and elements. */
const editBody = createBody;

type SetRow = { id: string; name: string; sheets: unknown; items: unknown; createdAt: Date };

async function libraryFor(projectId: string) {
  const { file, version } = library();
  const [customs, elements] = await Promise.all([
    prisma.rfiCustomQuestion.findMany({ where: { projectId }, select: { id: true, elementId: true, parentId: true, category: true, text: true } }),
    customElementsOf(projectId),
  ]);
  return buildLibrary(file, version, customs, elements);
}

async function summaries(sets: SetRow[]): Promise<RfiSetDto[]> {
  const runs = await prisma.rfiReviewRun.findMany({
    where: { setId: { in: sets.map((s) => s.id) }, status: { not: "cancelled" } },
    select: { id: true, setId: true, status: true, estimate: true, scope: true, progress: true, depth: true, limits: true, checkIds: true },
    orderBy: { createdAt: "desc" },
  });
  const counts = await prisma.rfiCandidate.groupBy({
    by: ["reviewRunId", "status"],
    where: { reviewRunId: { in: runs.map((r) => r.id) } },
    _count: { _all: true },
  });
  return sets.map((s) => {
    const mine = runs.filter((r) => r.setId === s.id);
    const ids = new Set(mine.map((r) => r.id));
    const found = counts.filter((c) => c.reviewRunId && ids.has(c.reviewRunId));
    // Status and progress speak for each element's NEWEST run: a re-run
    // replaces the failed one before it, it does not add an element.
    const newest = new Map<string, (typeof mine)[number]>();
    for (const r of mine) if (!newest.has(elementOf(r))) newest.set(elementOf(r), r); // mine is newest first
    const latest = [...newest.values()];
    const byStatus: Record<string, number> = {};
    for (const r of latest) byStatus[r.status] = (byStatus[r.status] ?? 0) + 1;
    const live = (r: (typeof latest)[number]) => r.status === "queued" || r.status === "running" || r.status === "planned";
    return {
      id: s.id,
      name: s.name,
      sheets: s.sheets as string[],
      items: s.items as RfiSetItem[],
      createdAt: s.createdAt.toISOString(),
      runs: byStatus,
      progress: latest.length
        ? Math.round(latest.reduce((n, r) => n + (live(r) ? r.progress : 100), 0) / latest.length)
        : 0,
      pending: found.filter((c) => c.status === "pending").reduce((n, c) => n + c._count._all, 0),
      findings: found.reduce((n, c) => n + c._count._all, 0),
      ...setPrice(latest.some((r) => r.status === "planned") ? latest.filter((r) => r.status === "planned") : latest.filter((r) => r.status !== "stale")),
    };
  });
}

/** One reading for every element when the worker will read them together
 * (rfi_review._claim_set: same model and settings); else each element's own. */
// Off by default, like the worker: read together, one element was served thinly in
// each paid run, and the re-read that catches it cost more than reading alone.
const SHARED_SET_READING = process.env.RFI_SHARED_SET_READING?.toLowerCase() === "true";

type PricedRun = { estimate: unknown; scope: unknown; depth: string; limits: unknown; checkIds: unknown };

function setPrice(runs: PricedRun[]) {
  const estimates = runs.map((r) => r.estimate as RfiReviewEstimateDto | null);
  const alone = setCost(estimates);
  const separate = { separateLowUsd: alone.costLowUsd, separateHighUsd: alone.costHighUsd };
  const first = estimates[0];
  const limitsOf = (r: PricedRun) => (r.limits ?? {}) as Partial<RfiReviewLimitsDto>;
  const settingsKey = (r: PricedRun) => {
    const e = r.estimate as RfiReviewEstimateDto | null;
    const l = limitsOf(r);
    return JSON.stringify([e?.provider, e?.model, r.depth, l.thinkingEffort, l.maxThinkingTokens, !!l.useBatch, l.maxInputTokens]);
  };
  if (!SHARED_SET_READING || runs.length < 2 || !first || estimates.some((e) => !e) || new Set(runs.map(settingsKey)).size > 1) {
    return { ...alone, ...separate, readTogether: false };
  }
  const limits = limitsOf(runs[0]!);
  const shared = estimateSharedReading(
    runs.map((r) => {
      const scope = r.scope as ReviewScope;
      const checks = Array.isArray(r.checkIds) ? r.checkIds.length : 0;
      // The planner's own count (rfiReviewPlanner: checkIds + library questions / 3).
      return { scope, checkCount: checks + Math.ceil((scope.library?.questions.length ?? 0) / 3), estimate: r.estimate as RfiReviewEstimateDto };
    }),
    {
      provider: first.provider,
      model: first.model,
      depth: runs[0]!.depth as RfiReviewDepth,
      maxInputTokens: limits.maxInputTokens ?? RFI_REVIEW_INPUT_LIMITS.default,
      thinkingEffort: (limits.thinkingEffort ?? "medium") as RfiReviewThinking,
      maxThinkingTokens: limits.maxThinkingTokens ?? null,
      useBatch: !!limits.useBatch,
      checkCount: 0,
      pricingVersion: first.pricingVersion,
      priced: first.costLowUsd != null,
      planning: { tokens: 0, costUsd: null },
    },
    estimateCostUsd,
  );
  return { costLowUsd: shared.costLowUsd, costHighUsd: shared.costHighUsd, ...separate, readTogether: true };
}

async function detail(projectId: string, setId: string, errors: RfiSetDetailDto["planErrors"] = []): Promise<RfiSetDetailDto> {
  const set = await prisma.rfiSet.findFirstOrThrow({ where: { id: setId, projectId } });
  const [summary] = await summaries([set]);
  const runs = await prisma.rfiReviewRun.findMany({
    where: { setId, status: { not: "cancelled" } },
    orderBy: { createdAt: "asc" },
  });
  const candidates = await prisma.rfiCandidate.findMany({
    where: { reviewRunId: { in: runs.map((r) => r.id) } },
    orderBy: [{ confidence: "asc" }, { createdAt: "asc" }],
  });
  const jobs = await queuedReviewJobs(runs);
  const perRun = new Map<string, number>();
  for (const c of candidates) perRun.set(c.reviewRunId!, (perRun.get(c.reviewRunId!) ?? 0) + 1);
  return {
    ...summary!,
    reviews: runs.map((r) => toReviewDto(r, perRun.get(r.id) ?? 0, new Date(), jobs.get(r.id))),
    candidates: candidates.map(toCandidateDto),
    planErrors: errors,
  };
}

rfiSetsRouter.get("/", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const sets = await prisma.rfiSet.findMany({ where: { projectId }, orderBy: { createdAt: "desc" } });
  res.json(await summaries(sets));
});

rfiSetsRouter.post("/", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const body = createBody.parse(req.body ?? {});
  const elementIds = body.items.map((i) => i.elementId);
  if (new Set(elementIds).size !== elementIds.length) return void res.status(400).json({ error: "an element is listed twice" });
  // Every element and question must be the library's or this project's own.
  const lib = await libraryFor(projectId);
  const review = rfiSettingsOf(null).review;
  try {
    for (const item of body.items) setPlanRequest(body.sheets, item, lib, review, false);
  } catch (err) {
    return void res.status(400).json({ error: (err as Error).message });
  }
  const set = await prisma.rfiSet.create({
    data: { projectId, name: body.name, createdById: currentUser(req).id, sheets: [...new Set(body.sheets)], items: body.items },
  });
  res.status(201).json(await detail(projectId, set.id));
});

/**
 * What each element would roughly cost while a person is still choosing, with
 * no plan, no search and nothing stored: its review priced at the depth's
 * typical scope (`typicalScope`), split into what including the element costs
 * (reading its sheets, `baseUsd`) and what each ticked question adds. The exact
 * price is the plan's, made on Create.
 */
rfiSetsRouter.post("/estimate", async (req, res) => {
  const { projectId } = projectParam.parse(req.params);
  const body = estimateBody.parse(req.body ?? {});
  const project = await prisma.project.findUniqueOrThrow({ where: { id: projectId }, select: { rfiSettings: true } });
  const review = rfiSettingsOf(project.rfiSettings as Parameters<typeof rfiSettingsOf>[0]).review;
  const models = reviewModelOptions();
  const provider = review.provider && review.model ? review.provider : models.default.provider;
  const model = review.provider && review.model ? review.model : models.default.model;
  let settings;
  try {
    settings = resolveSettings({
      provider,
      model,
      depth: review.depth,
      thinking: review.thinking as RfiReviewThinking,
      maxInputTokens: review.maxInputTokens ?? undefined,
      maxThinkingTokens: reviewThinkingCapability(provider, model).budget ? review.maxThinkingTokens ?? undefined : undefined,
      useBatch: review.useBatch || undefined,
    });
  } catch (err) {
    if (err instanceof PlanError) return void res.status(400).json({ error: err.message });
    throw err;
  }
  const [lib, avg] = await Promise.all([
    libraryFor(projectId),
    prisma.chunk.aggregate({ where: { kind: "text", page: { document: { projectId, supersededAt: null } } }, _avg: { tokenCount: true } }),
  ]);
  const scope = typicalScope(review.depth, avg._avg.tokenCount ?? 500);
  const elements = lib.packages.flatMap((p) => p.elements);
  const flatQs = (qs: (typeof elements)[number]["questions"]): (typeof elements)[number]["questions"] => qs.flatMap((q) => [q, ...flatQs(q.children)]);
  const mid = (e: { costLowUsd: number | null; costHighUsd: number | null }) =>
    e.costLowUsd == null || e.costHighUsd == null ? null : (e.costLowUsd + e.costHighUsd) / 2;
  const out = body.items.flatMap((item) => {
    const element = elements.find((e) => e.id === item.elementId);
    if (!element) return [];
    const all = flatQs(element.questions);
    const chosen = all.filter((q) => item.questionIds.includes(q.id));
    const catalogue = libraryCatalogueIds(element, chosen.length ? chosen : all).length;
    const price = (n: number) => estimateFor(scope, settings, review.depth, pricedChecks(catalogue, n), { tokens: 0, costUsd: null });
    const base = price(0);
    const many = price(30);
    const full = price(chosen.length);
    const baseMid = mid(base);
    const manyMid = mid(many);
    return [{
      elementId: element.id,
      questions: chosen.length,
      baseUsd: baseMid,
      perQuestionUsd: baseMid == null || manyMid == null ? null : (manyMid - baseMid) / 30,
      costLowUsd: chosen.length ? full.costLowUsd : 0,
      costHighUsd: chosen.length ? full.costHighUsd : 0,
    }];
  });
  const total = setCost(out.filter((e) => e.questions > 0));
  res.json({ model: settings.model, depth: review.depth, elements: out, costLowUsd: total.costLowUsd, costHighUsd: total.costHighUsd });
});

/**
 * Edit an RFI: its name, sheets and elements. Refused while a review of it is
 * queued or running (it reads the old choice). Unstarted plans are cancelled;
 * the caller plans again to see the new price. Findings already made stay.
 */
rfiSetsRouter.patch("/:setId", async (req, res) => {
  const { projectId, setId } = setParams.parse(req.params);
  const body = editBody.parse(req.body ?? {});
  await prisma.rfiSet.findFirstOrThrow({ where: { id: setId, projectId } });
  const elementIds = body.items.map((i) => i.elementId);
  if (new Set(elementIds).size !== elementIds.length) return void res.status(400).json({ error: "an element is listed twice" });
  const lib = await libraryFor(projectId);
  const review = rfiSettingsOf(null).review;
  try {
    for (const item of body.items) setPlanRequest(body.sheets, item, lib, review, false);
  } catch (err) {
    return void res.status(400).json({ error: (err as Error).message });
  }
  const busy = await prisma.rfiReviewRun.count({ where: { setId, status: { in: ["queued", "running"] } } });
  if (busy) return void res.status(409).json({ error: "This RFI is being checked right now. Edit it once its reviews finish." });
  // Only what the edit changed loses its price: new sheets re-price every element,
  // otherwise just the elements removed or whose questions changed.
  const old = await prisma.rfiSet.findUniqueOrThrow({ where: { id: setId } });
  const sheets = [...new Set(body.sheets)];
  const stale = changedElements(old.sheets as string[], old.items as unknown as RfiSetItem[], sheets, body.items);
  const planned = await prisma.rfiReviewRun.findMany({ where: { setId, status: "planned" }, select: { id: true, scope: true } });
  const drop = planned.filter((r) => stale === "all" || stale.has(elementOf(r))).map((r) => r.id);
  await prisma.$transaction([
    prisma.rfiReviewRun.updateMany({ where: { id: { in: drop } }, data: { status: "cancelled" } }),
    prisma.rfiSet.update({ where: { id: setId }, data: { name: body.name, sheets, items: body.items } }),
  ]);
  res.json(await detail(projectId, setId));
});

rfiSetsRouter.get("/:setId", async (req, res) => {
  const { projectId, setId } = setParams.parse(req.params);
  res.json(await detail(projectId, setId));
});

/** Plan one review per element (no review-model call). A re-plan replaces the
 * RFI's unstarted reviews; started ones keep running. An element the planner
 * refuses is reported and the others are still planned. */
rfiSetsRouter.post("/:setId/plan", summaryLimiter, async (req, res) => {
  const { projectId, setId } = setParams.parse(req.params);
  const set = await prisma.rfiSet.findFirstOrThrow({ where: { id: setId, projectId } });
  const project = await prisma.project.findUniqueOrThrow({ where: { id: projectId }, select: { rfiSettings: true } });
  const review = rfiSettingsOf(project.rfiSettings as Parameters<typeof rfiSettingsOf>[0]).review;
  const models = reviewModelOptions();
  const provider = review.provider && review.model ? review.provider : models.default.provider;
  const model = review.provider && review.model ? review.model : models.default.model;
  const budget = reviewThinkingCapability(provider, model).budget;
  const lib = await libraryFor(projectId);

  // `onlyMissing`: plan just the elements with no price yet (after an edit), keeping the rest.
  const onlyMissing = (req.body as { onlyMissing?: unknown } | undefined)?.onlyMissing === true;
  const priced = new Set<string>();
  if (onlyMissing) {
    for (const r of await prisma.rfiReviewRun.findMany({ where: { setId, status: "planned" }, select: { id: true, scope: true } })) priced.add(elementOf(r));
  } else {
    await prisma.rfiReviewRun.updateMany({ where: { setId, status: "planned" }, data: { status: "cancelled" } });
  }
  const errors: RfiSetDetailDto["planErrors"] = [];
  for (const item of (set.items as unknown as RfiSetItem[]).filter((i) => !priced.has(i.elementId))) {
    try {
      const request = planBody.parse(setPlanRequest(set.sheets as string[], item, lib, review, budget));
      await planReview(projectId, currentUser(req).id, request, undefined, setId);
    } catch (err) {
      // PlanError's reason, a library element since removed, or a rejected setting: this element only.
      errors.push({ elementId: item.elementId, error: (err as Error).message });
    }
  }
  res.json(await detail(projectId, setId, errors));
});

/** Start every planned review of this RFI; the same refusals as a single Start. */
rfiSetsRouter.post("/:setId/start", summaryLimiter, async (req, res) => {
  const { projectId, setId } = setParams.parse(req.params);
  await prisma.rfiSet.findFirstOrThrow({ where: { id: setId, projectId } });
  const planned = await prisma.rfiReviewRun.findMany({ where: { setId, status: "planned" }, orderBy: { createdAt: "asc" } });
  const errors: RfiSetDetailDto["planErrors"] = [];
  // Claim every review first, queue them after: the worker groups a set's reviews
  // that are QUEUED when its first job starts, so queueing one at a time handed
  // it the first before the others existed and each element read alone.
  const enqueue: Array<() => Promise<void>> = [];
  for (const run of planned) {
    // One key per review, so a repeated Start never starts one twice.
    const started = await startReview(projectId, run.id, `set-${run.id}`, { deferQueue: true });
    if (started.status >= 400) {
      const elementId = elementOf(run);
      errors.push({ elementId, error: (started.body as { error?: string }).error ?? `could not start (${started.status})` });
    } else if (started.enqueue) {
      enqueue.push(started.enqueue);
    }
  }
  for (const add of enqueue) await add();
  res.json(await detail(projectId, setId, errors));
});

/** Delete the RFI. Its reviews are stopped (a running one at its next stage;
 * a call already sent is paid for), and its findings still waiting for review
 * go with it: a set's findings are listed only under the set, so kept they
 * would sit where nobody can see them. Findings accepted into the log, and
 * dismissed ones (dismissal rules point at them), stay. */
rfiSetsRouter.delete("/:setId", async (req, res) => {
  const { projectId, setId } = setParams.parse(req.params);
  await prisma.rfiSet.findFirstOrThrow({ where: { id: setId, projectId } });
  const runs = (await prisma.rfiReviewRun.findMany({ where: { setId }, select: { id: true } })).map((r) => r.id);
  await prisma.$transaction([
    prisma.rfiReviewRun.updateMany({
      where: { setId, status: { in: ["planned", "queued", "running"] } },
      data: { status: "cancelled" },
    }),
    prisma.rfiCandidate.deleteMany({ where: { projectId, reviewRunId: { in: runs }, status: "pending" } }),
    prisma.rfiSet.delete({ where: { id: setId } }),
  ]);
  res.json({ deleted: setId });
});
