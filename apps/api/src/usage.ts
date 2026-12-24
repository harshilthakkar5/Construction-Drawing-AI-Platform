import { AsyncLocalStorage } from "node:async_hooks";
import { prisma } from "./db.js";

/**
 * Token accounting. Every model call writes one usage_events row so the
 * dashboard can report spend per project and per stage without re-reading
 * provider bills. The worker writes the same table from Python
 * (workers/src/usage.py) — keep the column set in sync.
 *
 * Recording must never break the request that produced it: failures are
 * logged and swallowed.
 */
export type UsageKind =
  | "chat"
  | "summary"
  | "classification"
  | "embedding"
  | "rerank"
  | "vlm";

export interface TokenCounts {
  inputTokens?: number;
  outputTokens?: number;
  cacheReadTokens?: number;
  cacheWriteTokens?: number;
}

/**
 * Which review run (and stage) the calls made inside `fn` belong to. The
 * planner runs the chat's own retrieval, which embeds the query and may
 * rerank — real spend, recorded by embedding.ts and rerank.ts with no idea a
 * review asked for it. This tags those rows so the plan screen can show what
 * planning ALREADY cost, from the ledger rather than from a guess.
 */
const usageContext = new AsyncLocalStorage<{ reviewRunId: string; stage: string }>();

export function withUsageContext<T>(context: { reviewRunId: string; stage: string }, fn: () => Promise<T>): Promise<T> {
  return usageContext.run(context, fn);
}

/**
 * Off for traffic that is not a user's: the evaluation harness and the load
 * benchmarks run the real retrieval path, and their calls would otherwise land
 * in the dashboard as project spend nobody incurred — and, when the project id
 * is a placeholder, as a foreign-key error per question.
 */
function trackingEnabled(): boolean {
  return (process.env.USAGE_TRACKING ?? "on").trim().toLowerCase() !== "off";
}

export async function recordUsage(
  projectId: string | null,
  kind: UsageKind,
  model: string,
  tokens: TokenCounts,
): Promise<void> {
  if (!trackingEnabled()) return;
  try {
    const context = usageContext.getStore();
    await prisma.usageEvent.create({
      data: {
        projectId,
        kind,
        model,
        reviewRunId: context?.reviewRunId ?? null,
        stage: context?.stage ?? null,
        inputTokens: tokens.inputTokens ?? 0,
        outputTokens: tokens.outputTokens ?? 0,
        cacheReadTokens: tokens.cacheReadTokens ?? 0,
        cacheWriteTokens: tokens.cacheWriteTokens ?? 0,
      },
    });
  } catch (err) {
    console.warn("[usage] could not record token usage:", (err as Error).message);
  }
}

/**
 * Rough USD estimate for the dashboard. Per-million-token published rates;
 * cache reads bill at 10% of the input rate and cache writes at 125% (the
 * 5-minute ephemeral TTL this app uses). Those two multipliers are Anthropic's;
 * Gemini's implicit caching discounts differently, so a Gemini row's cache
 * portion is an approximation — the input/output bulk of the figure is right.
 *
 * A model missing from the table falls back by FAMILY, not to one global
 * default: pricing a `gemini-*-flash-lite` run at Sonnet's $3/$15 was wrong by
 * more than an order of magnitude, and it is the "Generate summary" dialog —
 * the one screen whose whole job is telling someone what they are about to
 * spend — that showed the number. Model names move faster than this table, so
 * the fallback has to be roughly right rather than merely non-zero. Add the
 * real published rates for any model you actually run; the fallback is a
 * guardrail, not a substitute.
 */
const RATES: Record<string, { input: number; output: number }> = {
  // Anthropic. Stages that land here: chat and summaries on Sonnet, sheet
  // reads on Haiku, the vision pass on whatever VLM_CLAUDE_MODEL names.
  // Verified 2026-09-15 against platform.claude.com/docs/en/models/overview.
  //
  // claude-sonnet-5 was $3/$15 here, which is Sonnet 4.6's price. Sonnet 5
  // costs $2/$10, so every chat answer, summary and drawing description this
  // dashboard had ever priced was overstated by half.
  "claude-sonnet-5-6": { input: 2, output: 10 },
  "claude-sonnet-5-5": { input: 2, output: 10 },
  "claude-sonnet-5": { input: 2, output: 10 },
  "claude-opus-5": { input: 5, output: 25 },
  "claude-haiku-5-5": { input: 0.1, output: 0.5 },
  "claude-haiku-4-5": { input: 1, output: 5 },
  "claude-haiku-4-5-20251001": { input: 1, output: 5 },
  "claude-fable-5-1": { input: 10, output: 50 },
  // Google (any stage running on Gemini: SHEET_PROVIDER / SUMMARY_PROVIDER /
  // CHAT_PROVIDER). Published list rates — check them against your own billing
  // tier before trusting the dashboard's spend figure for these.
  "gemini-2.5-pro": { input: 1.25, output: 10 },
  "gemini-2.5-flash": { input: 0.3, output: 2.5 },
  "gemini-2.5-flash-lite": { input: 0.1, output: 0.4 },
  "gemini-2.0-flash": { input: 0.1, output: 0.4 },
  "gemini-3.1-flash-lite": { input: 0.25, output: 1.5 },
  "models/gemini-3.1-pro-preview": { input: 2.0, output: 12.0 },
  "gemini-3.5-flash-lite": { input: 0.25, output: 1.5 },
  // Google's listed rate, all context lengths, "through November 30, 2026" —
  // re-check it after that date. Usage is recorded under the models/ name.
  "models/gemini-4-argon": { input: 2.0, output: 10.0 },
  "gemini-4-argon": { input: 2.0, output: 10.0 },
  // Listed at $3/$15 (Dec 2026, third-party price lists; Google's page not checked).
  "models/gemini-4-neon": { input: 3.0, output: 15.0 },
  "gemini-4-neon": { input: 3.0, output: 15.0 },
  // Newer Gemini models you run go here. Until a real rate is added, they are
  // priced by the family fallback below — close enough to keep the dialog
  // honest, not close enough to bill from.
  // Embeddings (EMBEDDING_PROVIDER = voyage | cohere | gemini). Input tokens
  // only — an embedding has no output tokens to bill.
  "voyage-3": { input: 0.06, output: 0 },
  "voyage-3.5": { input: 0.06, output: 0 },
  "voyage-3.5-lite": { input: 0.02, output: 0 },
  "voyage-3-large": { input: 0.18, output: 0 },
  "voyage-context-3": { input: 0.18, output: 0 },
  "embed-v4.0": { input: 0.12, output: 0 },
  "embed-english-v3.0": { input: 0.1, output: 0 },
  "embed-multilingual-v3.0": { input: 0.1, output: 0 },
  "gemini-embedding-001": { input: 0.15, output: 0 },
  // A run through the async Batch API is billed at half, and the worker
  // records it under this name (embedllm.batch_model_name) precisely so the
  // dashboard prices it at what it cost rather than at the synchronous rate.
  "gemini-embedding-001-batch": { input: 0.075, output: 0 },
  // Rerankers (RERANK_PROVIDER). Cohere bills PER SEARCH rather than per
  // token, which this token-shaped table cannot say directly — so rerank.ts
  // records one search as one "token" and the rate is its per-MILLION-searches
  // price. $2000/M x 1 unit = $0.002, which is Cohere's actual per-search
  // price. Voyage bills per token, so its rows carry a real token estimate and
  // a real per-token rate.
  "rerank-v3.5": { input: 2000, output: 0 },
  "rerank-english-v3.0": { input: 2000, output: 0 },
  "rerank-multilingual-v3.0": { input: 2000, output: 0 },
  "rerank-2.5": { input: 0.05, output: 0 },
  "rerank-2.5-lite": { input: 0.02, output: 0 },
};
const DEFAULT_RATE = { input: 3, output: 15 };

/**
 * Family fallbacks for a model not in RATES, matched longest-prefix-first so
 * "flash-lite" wins over "flash". Each is the cheapest published rate in that
 * family: an under-estimate of an unknown model is a smaller lie than pricing
 * a flash tier as a frontier one, and the warning below says which happened.
 */
const FAMILY_RATES: ReadonlyArray<[string, { input: number; output: number }]> = [
  // Embeddings first: "gemini-embedding-001" contains "gemini", and pricing an
  // embedding run at Gemini Pro's $1.25/$10 is the same order-of-magnitude lie
  // the family fallback exists to prevent.
  ["embed", { input: 0.12, output: 0 }],
  ["flash-lite", { input: 0.1, output: 0.4 }],
  ["flash", { input: 0.3, output: 2.5 }],
  ["gemini", { input: 1.25, output: 10 }],
  ["haiku", { input: 1, output: 5 }],
  // Without this, an unrecognised sonnet-* fell through to DEFAULT_RATE, which
  // is $3/$15 — the same wrong number that was on claude-sonnet-5 itself.
  ["sonnet", { input: 2, output: 10 }],
  ["opus", { input: 5, output: 25 }],
  ["voyage", { input: 0.06, output: 0 }],
];

/** When the rates below were last checked against the providers' published
 * prices. Shown beside every review cost, because a price is only as current
 * as the table it came from. */
export const PRICING_VERSION = "published rates as checked 2026-09";

/**
 * How sure a price is: `exact` (the model is in RATES), `family` (estimated
 * from its family's rate) or `unknown` (the default rate — a guess). A review
 * reports an unknown price as unknown rather than quoting the guess.
 */
export function pricingConfidence(model: string): "exact" | "family" | "unknown" {
  if (RATES[model]) return "exact";
  if (BATCH_SUFFIX.test(model)) return pricingConfidence(model.replace(BATCH_SUFFIX, ""));
  const name = model.toLowerCase();
  return FAMILY_RATES.some(([key]) => name.includes(key)) ? "family" : "unknown";
}

const BATCH_SUFFIX = /-batch$/;

/** Warn once per unknown model, not once per row — a dashboard query is thousands. */
const warned = new Set<string>();

export function rateFor(model: string): { input: number; output: number } {
  const exact = RATES[model];
  if (exact) return exact;
  // A run through a provider's batch API is recorded as "<model>-batch" and
  // billed at half that model's rate (Anthropic Message Batches, Gemini batch).
  if (BATCH_SUFFIX.test(model)) {
    const full = rateFor(model.replace(BATCH_SUFFIX, ""));
    return { input: full.input / 2, output: full.output / 2 };
  }

  const name = model.toLowerCase();
  const family = FAMILY_RATES.find(([key]) => name.includes(key));
  if (!warned.has(model)) {
    warned.add(model);
    console.warn(
      `[usage] no published rate for "${model}" — estimating at the ${
        family ? `${family[0]} family` : "default Sonnet"
      } rate. Add it to RATES in apps/api/src/usage.ts for an accurate figure.`,
    );
  }
  return family ? family[1] : DEFAULT_RATE;
}

/** What a cache READ costs as a share of the input price: 0.1x on most models, but
 *  0.05x on Sonnet 5.5 / Opus 5.5 and 0.025x on Fable 5.1 / 5.2 (Anthropic's caching
 *  economics), so a flat 0.1 overstated every cache read on those models. */
export function cacheReadShare(model: string): number {
  const name = model.toLowerCase();
  if (/(fable|mythos)-5-[12]\b/.test(name)) return 0.025;
  if (/(sonnet|opus)-5-[56]\b/.test(name)) return 0.05;
  return 0.1;
}

export function estimateCostUsd(row: {
  model: string;
  inputTokens: number;
  outputTokens: number;
  cacheReadTokens: number;
  cacheWriteTokens: number;
}): number {
  const rate = rateFor(row.model);
  return (
    (row.inputTokens * rate.input +
      row.cacheReadTokens * rate.input * cacheReadShare(row.model) +
      row.cacheWriteTokens * rate.input * 1.25 +
      row.outputTokens * rate.output) /
    1_000_000
  );
}
