import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftIcon, CheckIcon, ChevronDownIcon, ChevronRightIcon, ClipboardListIcon, FileQuestionIcon, PlayIcon, PlusIcon, RefreshCwIcon, SearchIcon, Trash2Icon, XIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { userMessage,
  RFI_REVIEW_STAGE_LABELS,
  RFI_SET_MAX_ELEMENTS,
  RFI_SET_NAME_CHARS,
  stageRfiName,
  suggestForElement,
  missingSheetKinds,
  typicalFloors,
  withinScope,
  RFI_SCOPE_TOPICS,
  levelLabel,
  levelRank,
  type LibrarySheet,
  type RfiLibraryDto,
  type RfiLibraryElementDto,
  type RfiReviewStatus,
  type RfiSetDetailDto,
  type RfiSetDto,
  type DismissChoice,
} from "@cdip/shared";
import { api } from "@/api";
import { AllBox, flat, QuestionTree, SheetPicker, useLibrarySheets } from "@/components/LibraryPicker";
import { CandidateCard } from "@/components/RfiReview";
import { useRfiSettings } from "@/components/ProjectSettings";
import { ConfirmDialog, JobProgress, Notice, ProblemNotice, SheetLink, Spinner } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { useAppStore } from "@/store";

/** elementId → the question ids chosen under it. */
type Picks = Record<string, string[]>;

/** A review takes at most this many questions (the plan request's own cap). */
const QUESTIONS_PER_ELEMENT = 60;
const ACTIVE: RfiReviewStatus[] = ["queued", "running"];

const allQuestions = (e: RfiLibraryElementDto) => flat(e.questions).map((q) => q.id).slice(0, QUESTIONS_PER_ELEMENT);

/** Every word of the search, anywhere in the text, any case. */
const matcher = (query: string) => {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return (text: string) => words.length > 0 && words.every((w) => text.toLowerCase().includes(w));
};
/** Most search hits shown at once; past it the person narrows the words. */
const SEARCH_LIMIT = 60;

type Hit = { pkg: RfiLibraryDto["packages"][number]; element: RfiLibraryElementDto; questions: ReturnType<typeof flat> };

/** Elements whose name, and questions whose words, match the search. */
function searchLibrary(packages: RfiLibraryDto["packages"], query: string): { out: Hit[]; more: boolean } {
  const match = matcher(query);
  const out: Hit[] = [];
  let shown = 0;
  for (const pkg of packages) {
    for (const element of pkg.elements) {
      const questions = flat(element.questions).filter((q) => match(q.text));
      if (!match(`${element.name} ${element.variants}`) && !questions.length) continue;
      if (shown >= SEARCH_LIMIT) return { out, more: true };
      shown += Math.max(1, questions.length);
      out.push({ pkg, element, questions });
    }
  }
  return { out, more: false };
}

function SearchBox({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  return (
    <div className="relative">
      <SearchIcon className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
      <Input
        value={value}
        placeholder={placeholder}
        className="h-10 pl-9 text-base"
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && value && (e.stopPropagation(), onChange(""))}
      />
      {value && (
        <button type="button" aria-label="Clear search" onClick={() => onChange("")}
          className="text-muted-foreground hover:text-foreground absolute top-1/2 right-3 -translate-y-1/2">
          <XIcon className="size-4" />
        </button>
      )}
    </div>
  );
}

/** A stage's elements all on (every question) or all off. */
const setStage = (pkg: RfiLibraryDto["packages"][number], on: boolean): Picks =>
  Object.fromEntries(pkg.elements.map((e) => [e.id, on ? allQuestions(e) : []]));

function usd(low: number | null, high: number | null): string | null {
  if (low == null || high == null) return null;
  const f = (n: number) => (n < 0.01 ? "<$0.01" : `$${n.toFixed(2)}`);
  return low.toFixed(2) === high.toFixed(2) ? f(low) : `${f(low)}–${f(high)}`;
}

/** One word for where an RFI is, from its reviews by status. */
function setStatus(runs: RfiSetDto["runs"]): { label: string; tone: "default" | "secondary" | "outline" | "destructive" } {
  const n = (s: RfiReviewStatus) => runs[s] ?? 0;
  if (n("queued") + n("running")) return { label: "Running", tone: "default" };
  if (n("planned")) return { label: "Ready to start", tone: "secondary" };
  if (n("ready") + n("partial")) return { label: "Done", tone: "outline" };
  if (n("failed") + n("stale")) return { label: "Needs attention", tone: "destructive" };
  return { label: "Not priced", tone: "outline" };
}

const REVIEW_LABEL: Record<RfiReviewStatus, string> = {
  planned: "Priced, not started",
  queued: "Waiting",
  running: "Running",
  ready: "Done",
  partial: "Done (partly)",
  failed: "Failed",
  cancelled: "Cancelled",
  stale: "Drawings changed, price again",
} as Record<RfiReviewStatus, string>;

/**
 * The RFIs a person creates in a project ("Create RFI"): each has a name, the
 * sheets to read and the elements to check, and collects the findings of its
 * own reviews.
 */
export function RfiSetsSection({ projectId, onFinished }: { projectId: string; onFinished: () => void }) {
  const sets = useQuery({
    queryKey: ["rfi-sets", projectId],
    queryFn: () => api.listRfiSets(projectId),
    refetchInterval: (q) => ((q.state.data ?? []).some((s) => ACTIVE.some((a) => s.runs[a])) ? 4000 : false),
  });
  const queryClient = useQueryClient();
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<{ id: string; errors: RfiSetDetailDto["planErrors"] } | null>(null);
  const [deleting, setDeleting] = useState<RfiSetDto | null>(null);
  const openId = useAppStore((s) => s.openRfiSetId);
  const setOpenId = useAppStore((s) => s.setOpenRfiSetId);
  const remove = useMutation({
    mutationFn: (id: string) => api.deleteRfiSet(projectId, id),
    onSuccess: (_d, id) => {
      setDeleting(null);
      if (openId === id) setOpenId(null);
      void queryClient.invalidateQueries({ queryKey: ["rfi-sets", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["rfi-candidates", projectId] });
    },
  });
  // A deleted set, or one that has not loaded yet, falls back to the list.
  const current = sets.data?.find((s) => s.id === openId) ?? null;
  // An open id this project has no set for — deleted, or another project's,
  // brought back by the browser's history — is cleared, or the log and the
  // chat findings would stay hidden behind a set nobody can see. Set directly:
  // setOpenId(null) would step history back again and could leave the app.
  useEffect(() => {
    if (openId && sets.data && !current) useAppStore.setState({ openRfiSetId: null });
  }, [openId, sets.data, current]);

  return (
    <section className="flex flex-col gap-3">
      {current ? (
        // One RFI's own page: a plain Back button first, so the way out is never in doubt.
        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2">
            <Button variant="outline" size="sm" onClick={() => setOpenId(null)}>
              <ArrowLeftIcon /> Back to RFIs
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setDeleting(current)} title="Delete this RFI">
              <Trash2Icon /> Delete
            </Button>
          </div>
          <h3 className="flex min-w-0 items-center gap-1.5 text-base font-semibold">
            <FileQuestionIcon className="text-primary size-4 shrink-0" />
            <span className="truncate">{current.name}</span>
          </h3>
        </div>
      ) : (
        <div className="flex items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-base font-semibold">
            <ClipboardListIcon className="text-muted-foreground size-4" />
            RFIs {!!sets.data?.length && <span className="text-muted-foreground font-normal">({sets.data.length})</span>}
          </h3>
          <Button size="sm" onClick={() => setCreating(true)}>
            <PlusIcon /> Create RFI
          </Button>
        </div>
      )}
      {current ? (
        <div className="flex flex-col gap-3">
          <SetSummary set={current} />
          <SetSheets projectId={projectId} sheets={current.sheets} />
          <Button size="sm" variant="outline" className="self-start"
            onClick={() => setOpen({ id: current.id, errors: [] })}>
            {current.runs.planned ? <><PlayIcon /> See the price and start</> : <>Elements and progress</>}
          </Button>
          <SetFindings projectId={projectId} setId={current.id} onFinished={onFinished} />
        </div>
      ) : sets.isLoading ? (
        <Spinner />
      ) : sets.error ? (
        <Notice tone="error">{(sets.error as Error).message}</Notice>
      ) : !sets.data?.length ? (
        <p className="text-muted-foreground rounded-lg border border-dashed p-4 text-sm leading-relaxed">
          No RFIs yet. Create one: give it a name, pick the sheets, then the elements and questions to check. Each
          RFI keeps its own findings.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {sets.data.map((s) => (
            <li key={s.id} className="relative">
              <button
                type="button"
                onClick={() => setOpenId(s.id)}
                className="bg-card hover:bg-accent/50 flex w-full items-start gap-2 rounded-lg border p-3 text-left transition-colors"
              >
                <FileQuestionIcon className="text-muted-foreground mt-0.5 size-4 shrink-0" />
                <SetSummary set={s} title />
                <ChevronRightIcon className="text-muted-foreground mt-0.5 size-4 shrink-0" />
              </button>
              {/* A sibling, not inside the card: a button may not hold a button. */}
              <Button
                variant="ghost"
                size="icon"
                className="text-muted-foreground hover:text-destructive absolute right-2 bottom-2 size-7"
                onClick={() => setDeleting(s)}
                title={`Delete ${s.name}`}
                aria-label={`Delete ${s.name}`}
              >
                <Trash2Icon className="size-4" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      {creating && (
        <CreateRfiDialog
          projectId={projectId}
          existingNames={(sets.data ?? []).map((s) => s.name)}
          onClose={(made) => {
            setCreating(false);
            // One RFI made: open its price and Start at once, as before. Several: they are in the list.
            if (made.length === 1) {
              const d = queryClient.getQueryData<RfiSetDetailDto>(["rfi-set", projectId, made[0]!]);
              setOpen({ id: made[0]!, errors: d?.planErrors ?? [] });
            }
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title={`Delete "${deleting.name}"?`}
          message={
            <>
              Its reviews stop{deleting.runs.running ? " (one already talking to the AI stops after its current step, which is still paid for)" : ""}, and
              findings still waiting for review are removed. RFIs already accepted into the log stay. This cannot be undone.
            </>
          }
          confirmLabel="Delete RFI"
          busyLabel="Deleting…"
          tone="danger"
          busy={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(deleting.id)}
          onCancel={() => setDeleting(null)}
        />
      )}
      {open && (
        <RfiSetDialog
          projectId={projectId}
          setId={open.id}
          initialErrors={open.errors}
          onClose={() => setOpen(null)}
          onFinished={onFinished}
        />
      )}
    </section>
  );
}

/** A named RFI's status, size, price and findings: the list row, and the head of its page. */
function SetSummary({ set: s, title }: { set: RfiSetDto; title?: boolean }) {
  const status = setStatus(s.runs);
  const elements = s.items.length;
  const cost = usd(s.costLowUsd, s.costHighUsd);
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1.5">
      <div className="flex items-center gap-2">
        {title && <span className="truncate text-sm font-semibold">{s.name}</span>}
        <Badge variant={status.tone} className={cn("shrink-0", title && "ml-auto")}>{status.label}</Badge>
      </div>
      <span className="text-muted-foreground text-xs">
        {elements} element{elements === 1 ? "" : "s"} · {s.sheets.length} sheet{s.sheets.length === 1 ? "" : "s"}
        {cost ? ` · est. ${cost}` : ""}
      </span>
      {status.label === "Running" && <SetProgress runs={s.runs} progress={s.progress} />}
      <span className="text-xs">
        {s.findings ? (
          <>
            <strong>{s.findings}</strong> finding{s.findings === 1 ? "" : "s"}
            {s.pending ? `, ${s.pending} to review` : ""}
          </>
        ) : (
          <span className="text-muted-foreground">No findings yet</span>
        )}
      </span>
    </div>
  );
}

type StageOutcome = { kind: "created"; id: string; name: string; cost: string | null } | { kind: "skipped" };
const STEPS = ["Stage", "Sheets and name", "Questions"] as const;

/** Create RFI, guided: the library's stages in order, each one either skipped or
 * taken through three steps (the stage, its sheets and name, its questions) into a
 * named RFI of its own, named after the stage. */
/** The sheets a named RFI reads, each one opening its page in the viewer. */
function SetSheets({ projectId, sheets }: { projectId: string; sheets: string[] }) {
  const library = useLibrarySheets(projectId);
  const requestJump = useAppStore((s) => s.requestJump);
  const pageOf = useMemo(() => new Map(library.map((s) => [s.sheetNumber, s.combinedPageNumber])), [library]);
  if (!sheets.length) return null;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-muted-foreground text-xs font-medium">Sheets read ({sheets.length})</span>
      <div className="flex flex-wrap gap-1.5">
        {sheets.map((n) => {
          const page = pageOf.get(n) ?? null;
          return <SheetLink key={n} sheet={n} page={page} onOpen={() => page !== null && requestJump(page)} />;
        })}
      </div>
    </div>
  );
}

function CreateRfiDialog({
  projectId,
  existingNames,
  onClose,
}: {
  projectId: string;
  existingNames: string[];
  /** The RFIs made in this dialog, in the order they were made. */
  onClose: (created: string[]) => void;
}) {
  const queryClient = useQueryClient();
  const libraryQuery = useQuery({ queryKey: ["rfi-library", projectId], queryFn: () => api.rfiLibrary(projectId) });
  // Settings → Project scope: work this contractor does not build is not offered at all.
  const outOfScope = useRfiSettings(projectId).scope.outOfScope;
  const scoped = useMemo(() => (libraryQuery.data ? withinScope(libraryQuery.data, outOfScope) : null), [libraryQuery.data, outOfScope]);
  const library = { ...libraryQuery, data: scoped?.library };
  const sheets = useLibrarySheets(projectId);
  const packages = library.data?.packages ?? [];

  const [stageIdx, setStageIdx] = useState(0);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [outcomes, setOutcomes] = useState<Record<string, StageOutcome>>({});
  const [finished, setFinished] = useState(false);
  const [name, setName] = useState("");
  const autoName = useRef("");
  const [chosenSheets, setChosenSheets] = useState<string[]>([]);
  const [levels, setLevels] = useState<string[]>([]);
  const [levelsLabel, setLevelsLabel] = useState("");
  const [picks, setPicks] = useState<Picks>({});
  const [openPackage, setOpenPackage] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const stage = packages[stageIdx];
  const created = Object.values(outcomes).flatMap((o) => (o.kind === "created" ? [o] : []));
  const taken = [...existingNames, ...created.map((o) => o.name)];
  const chosen = Object.entries(picks).filter(([, ids]) => ids.length > 0);
  const questionCount = chosen.reduce((n, [, ids]) => n + ids.length, 0);
  const close = () => onClose(created.map((o) => o.id));

  // The name follows the stage (and, for a name already used, the levels) until the person types their own.
  const follow = (next: string) => {
    if (!name.trim() || name === autoName.current) setName(next);
    autoName.current = next;
  };

  /** Start a stage afresh: nothing ticked, no sheets, the stage's own name. */
  const openStage = (i: number) => {
    setStageIdx(i);
    setStep(1);
    setPicks({});
    setChosenSheets([]);
    setLevels([]);
    setLevelsLabel("");
    setQuery("");
    setName("");
    autoName.current = "";
  };
  /** The next stage nobody has decided yet, after the current one; none left = the end screen. */
  const nextStage = (from: number, decided: Record<string, StageOutcome>) => {
    const i = packages.findIndex((p, j) => j > from && !decided[p.id]);
    if (i >= 0) openStage(i);
    else setFinished(true);
  };
  const skip = () => {
    if (!stage) return;
    const next = { ...outcomes, [stage.id]: { kind: "skipped" } as const };
    setOutcomes(next);
    nextStage(stageIdx, next);
  };
  const useStage = () => {
    if (!stage) return;
    // Every element and question of the stage, unless the person already ticked some (from the search).
    if (!stage.elements.some((e) => picks[e.id]?.length)) setPicks(setStage(stage, true));
    autoName.current = "";
    setName(stageRfiName(stage.name, levelsLabel, taken));
    autoName.current = stageRfiName(stage.name, levelsLabel, taken);
    setStep(2);
  };

  // Every sheet the chosen elements need on the chosen floor (or each element's own:
  // foundations on the lowest level, roof items on the roof), each with why.
  const suggestion = useMemo(() => {
    const reasons: Record<string, string[]> = {};
    const assumed = new Map<string, string[]>();
    for (const [id] of chosen) {
      const e = stage?.elements.find((x) => x.id === id);
      if (!e) continue;
      // Each ticked level is suggested on its own and the sheets merged; none ticked lets the element pick its floor.
      for (const level of levels.length ? levels : [null]) {
        const r = suggestForElement(e, sheets, { stageName: stage?.name, level });
        for (const s of r.suggestions) reasons[s.sheetNumber] = [...new Set([...(reasons[s.sheetNumber] ?? []), ...s.reasons])];
        if (r.level && r.levelChosenBy === "element") assumed.set(r.level, [...(assumed.get(r.level) ?? []), e.name]);
      }
    }
    const note = [...assumed]
      .map(([l, names]) => `${names.length > 2 ? `${names.slice(0, 2).join(", ")} and ${names.length - 2} more` : names.join(" and ")} on ${levelLabel(l)}`)
      .join("; ");
    return {
      sheets: Object.keys(reasons),
      reasons,
      note: note ? `Assumed floor: ${note}. Pick a level above to change it.` : undefined,
    };
  }, [picks, stage, sheets, levels]);

  // Before anything is priced: the schedules, sections and details the chosen
  // elements ask for that are not among the sheets to read.
  const gaps = useMemo(() => {
    const by = new Map(sheets.map((s) => [s.sheetNumber, s]));
    const reading = chosenSheets.flatMap((n) => by.get(n) ?? []);
    const out: { element: string; entry: string; inProject: string | null }[] = [];
    for (const [id] of chosen) {
      const e = stage?.elements.find((x) => x.id === id);
      if (e) for (const g of missingSheetKinds(e, reading, sheets)) out.push({ element: e.name, ...g });
    }
    return out;
  }, [picks, stage, sheets, chosenSheets]);

  const create = useMutation({
    mutationFn: async () => {
      const made = await api.createRfiSet(projectId, {
        name: name.trim(),
        sheets: chosenSheets,
        items: chosen.map(([elementId, questionIds]) => ({ elementId, questionIds })),
      });
      // Price it at once: one plan per element, no AI call. Start is a separate press.
      return api.planRfiSet(projectId, made.id);
    },
    onSuccess: (detail) => {
      queryClient.setQueryData(["rfi-set", projectId, detail.id], detail);
      void queryClient.invalidateQueries({ queryKey: ["rfi-sets", projectId] });
      if (!stage) return;
      const next = { ...outcomes, [stage.id]: { kind: "created", id: detail.id, name: detail.name, cost: usd(detail.costLowUsd, detail.costHighUsd) } as const };
      setOutcomes(next);
      nextStage(stageIdx, next);
    },
  });

  // Search (step 1): which stage, element and question each match is in. Ticking a hit
  // moves to its stage with just that ticked.
  const hits = useMemo(() => searchLibrary(packages, query), [packages, query]);
  const goTo = (pkgId: string) => {
    const i = packages.findIndex((p) => p.id === pkgId);
    if (i >= 0 && i !== stageIdx) openStage(i);
  };
  const inStage = (elementId: string) => packages.find((p) => p.elements.some((e) => e.id === elementId));
  const tickFromSearch = (elementId: string, ids: string[] | ((had: string[]) => string[])) => {
    const pkg = inStage(elementId);
    if (!pkg) return;
    const fresh = pkg.id !== stage?.id;
    if (fresh) goTo(pkg.id);
    setPicks((prev) => {
      const base = fresh ? {} : prev;
      return { ...base, [elementId]: typeof ids === "function" ? ids(base[elementId] ?? []) : ids };
    });
  };
  const tooMany = chosen.length > RFI_SET_MAX_ELEMENTS;
  const sheetsReady = name.trim().length > 0 && chosenSheets.length > 0;
  const stillProcessing = chosenSheets.filter((n) => sheets.find((x) => x.sheetNumber === n)?.processed === false);
  const ready = sheetsReady && chosen.length > 0 && !tooMany;

  return (
    <Dialog open onOpenChange={(o) => !o && close()}>
      <DialogContent className="flex max-h-[92vh] flex-col gap-0 p-0 sm:max-w-5xl">
        <DialogHeader className="border-b px-6 pt-4 pb-3">
          <DialogTitle className="text-xl">Create RFI</DialogTitle>
          <DialogDescription className="text-sm">
            Go through the stages in order. Skip the ones you don&apos;t need; each stage you choose becomes its own RFI,
            named after the stage. You see the price before anything is sent to the AI.
          </DialogDescription>
          {packages.length > 0 && (
            <ol aria-label="Stages" className="-mx-1 mt-2 flex gap-1.5 overflow-x-auto px-1 pb-1">
              {packages.map((p, i) => {
                const o = outcomes[p.id];
                const current = !finished && i === stageIdx;
                return (
                  <li key={p.id} className="shrink-0">
                    <button
                      type="button"
                      disabled={o?.kind === "created" || create.isPending}
                      onClick={() => { setFinished(false); openStage(i); }}
                      aria-current={current ? "step" : undefined}
                      title={`Stage ${p.id} · ${p.name}${o?.kind === "created" ? " · RFI created" : o?.kind === "skipped" ? " · skipped" : ""}`}
                      className={cn(
                        "flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs whitespace-nowrap transition-colors",
                        current ? "border-primary bg-primary text-primary-foreground"
                          : o?.kind === "created" ? "border-success/40 bg-success/10 text-foreground"
                            : o?.kind === "skipped" ? "text-muted-foreground border-dashed"
                              : "bg-card hover:bg-accent/50",
                      )}
                    >
                      {o?.kind === "created" ? <CheckIcon className="text-success size-3.5" /> : <span className="font-mono">{p.id}</span>}
                      <span className={cn(o?.kind === "skipped" && !current && "line-through")}>{p.name}</span>
                    </button>
                  </li>
                );
              })}
            </ol>
          )}
        </DialogHeader>

        {library.isLoading ? (
          <div className="p-6"><Spinner /></div>
        ) : library.error ? (
          <div className="p-6"><Notice tone="error">{(library.error as Error).message}</Notice></div>
        ) : finished || !stage ? (
          <div className="flex flex-col gap-3 overflow-y-auto px-6 py-5">
            <p className="text-base font-semibold">
              {created.length ? `${created.length} RFI${created.length === 1 ? "" : "s"} created` : "No RFI created"}
            </p>
            {created.length > 0 ? (
              <>
                <ul className="flex flex-col divide-y rounded-lg border">
                  {created.map((o) => (
                    <li key={o.id} className="flex items-center gap-2 p-3 text-sm">
                      <CheckIcon className="text-success size-4" />
                      <span className="font-medium">{o.name}</span>
                      {o.cost && <span className="text-muted-foreground ml-auto">est. {o.cost}</span>}
                    </li>
                  ))}
                </ul>
                <p className="text-muted-foreground text-sm">
                  Nothing has been sent to the AI yet. Open each RFI and press Start when you are ready.
                </p>
              </>
            ) : (
              <p className="text-muted-foreground text-sm">Every stage was skipped. Pick a stage above to go back to it.</p>
            )}
          </div>
        ) : (
          <div className="flex flex-col gap-5 overflow-y-auto px-6 py-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-lg font-semibold">
                <span className="text-muted-foreground font-mono text-sm">Stage {stage.id}</span> {stage.name}
              </p>
              <ol aria-label="Steps" className="flex items-center gap-1 text-sm">
                {STEPS.map((label, i) => (
                  <li key={label} className="flex items-center gap-1">
                    {i > 0 && <ChevronRightIcon className="text-muted-foreground size-3.5" />}
                    <span aria-current={step === i + 1 ? "step" : undefined}
                      className={cn("rounded-md px-1.5 py-0.5", step === i + 1 ? "bg-primary/10 text-primary font-semibold" : step > i + 1 ? "text-foreground" : "text-muted-foreground")}>
                      {i + 1} · {label}
                    </span>
                  </li>
                ))}
              </ol>
            </div>

            {step === 1 && (
              <section className="flex flex-col gap-3">
                {created.length > 0 && (
                  <Notice tone="ok">
                    &ldquo;{created[created.length - 1]!.name}&rdquo; created
                    {created[created.length - 1]!.cost ? `, est. ${created[created.length - 1]!.cost}` : ""}. Nothing is sent
                    to the AI until you press Start on it.
                  </Notice>
                )}
                <p className="text-muted-foreground text-sm">
                  {stage.elements.length} element{stage.elements.length === 1 ? "" : "s"} in this stage. Use it to make an RFI named
                  &ldquo;{stage.name}&rdquo;, or skip to the next stage.
                </p>
                <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                  {stage.elements.map((e) => (
                    <li key={e.id} className="bg-card flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
                      <span className="truncate">{e.name}</span>
                      <span className="text-muted-foreground shrink-0 text-xs">
                        {picks[e.id]?.length ? `${picks[e.id]!.length} ticked` : `${allQuestions(e).length} questions`}
                      </span>
                    </li>
                  ))}
                </ul>
                {!!scoped?.removed && (
                  <p className="text-muted-foreground text-xs">
                    {scoped.removed} question{scoped.removed === 1 ? " is" : "s are"} left out:{" "}
                    {RFI_SCOPE_TOPICS.filter((t) => outOfScope.includes(t.id)).map((t) => t.label.toLowerCase()).join(", ")} is not in
                    this project&apos;s scope. Change it in Settings, Project scope.
                  </p>
                )}
                <SearchBox value={query} onChange={setQuery}
                  placeholder="Looking for something? Search every stage, e.g. elevator pit, dowel, top of slab" />
                {query.trim() && (
                  <SearchResults
                    hits={hits.out}
                    more={hits.more}
                    query={query}
                    picks={picks}
                    onElement={(e, on) => tickFromSearch(e.id, on ? allQuestions(e) : [])}
                    onQuestion={(elementId, id, on) =>
                      tickFromSearch(elementId, (had) => (on ? [...new Set([...had, id])] : had.filter((x) => x !== id)))}
                    onOpenStage={goTo}
                  />
                )}
              </section>
            )}

            {step === 2 && (
              <section className="flex flex-col gap-4">
                <div className="flex flex-col gap-2">
                  <label className="text-sm font-semibold" htmlFor="rfi-name">Name</label>
                  <Input
                    id="rfi-name"
                    autoFocus
                    value={name}
                    maxLength={RFI_SET_NAME_CHARS}
                    className="h-10 text-base"
                    onChange={(e) => setName(e.target.value)}
                  />
                </div>
                <div className="flex flex-col gap-2">
                  <p className="text-sm font-semibold">Levels and sheets to read</p>
                  <LevelChooser
                    sheets={sheets}
                    onPick={({ levels: picked, added, removed, name: label }) => {
                      setLevels(picked);
                      setLevelsLabel(label);
                      setChosenSheets((prev) => [...prev.filter((n) => !removed.includes(n)), ...added.filter((n) => !prev.includes(n))]);
                      follow(stageRfiName(stage.name, label, taken));
                    }}
                  />
                  <SheetPicker
                    projectId={projectId}
                    sheets={sheets}
                    value={chosenSheets}
                    suggested={suggestion.sheets}
                    reasons={suggestion.reasons}
                    suggestNote={suggestion.note}
                    onChange={setChosenSheets}
                    roomy
                  />
                </div>
              </section>
            )}

            {step === 3 && (
              <section className="flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-muted-foreground text-sm">Every element and question of the stage is ticked. Untick what you don&apos;t need.</p>
                  <Button variant="outline" size="sm" onClick={() => setOpenPackage(stage.id)}>Choose questions</Button>
                </div>
                <ul className="flex flex-col divide-y rounded-lg border">
                  {stage.elements.map((e) => {
                    const n = picks[e.id]?.length ?? 0;
                    return (
                      <li key={e.id} className="flex items-center gap-3 px-3 py-2">
                        <AllBox label="" count={n} total={allQuestions(e).length}
                          onChange={(on) => setPicks((prev) => ({ ...prev, [e.id]: on ? allQuestions(e) : [] }))} />
                        <span className="text-sm">{e.name}</span>
                        <span className="text-muted-foreground ml-auto text-xs">{n} of {allQuestions(e).length} questions</span>
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
          </div>
        )}

        {!finished && stage && step >= 2 && stillProcessing.length > 0 && (
          <div className="border-warning/30 bg-warning/8 border-t px-6 py-3 text-sm" role="status">
            Still being processed: {stillProcessing.join(", ")}. You can create this RFI now; its price and Start
            are ready once processing finishes (open the RFI and press See the price and start).
          </div>
        )}
        {!finished && stage && step >= 2 && chosenSheets.length > 0 && gaps.length > 0 && (
          <div className="border-warning/30 bg-warning/8 border-t px-6 py-3 text-sm" role="status">
            <p className="font-medium">Missing from the sheets to read</p>
            <ul className="mt-1 flex flex-col gap-1">
              {gaps.map((g) => (
                <li key={`${g.element}:${g.entry}`} className="flex flex-wrap items-center gap-x-2">
                  <span>
                    {g.element}: no {g.entry}.{" "}
                    {g.inProject ? `${g.inProject} is in the project.` : "None is uploaded, so those questions will come back unanswered."}
                  </span>
                  {g.inProject && (
                    <button type="button" className="text-primary text-xs hover:underline"
                      onClick={() => setChosenSheets((v) => [...new Set([...v, g.inProject!])])}>
                      Add {g.inProject}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        <DialogFooter className="flex-col items-stretch gap-2 border-t px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
          <span className={cn("text-sm", tooMany ? "text-destructive" : "text-muted-foreground")}>
            {finished || !stage ? (
              `${created.length} created · ${Object.values(outcomes).filter((o) => o.kind === "skipped").length} skipped`
            ) : (
              <>
                {chosen.length} element{chosen.length === 1 ? "" : "s"} · {questionCount} question{questionCount === 1 ? "" : "s"} ·{" "}
                {chosenSheets.length} sheet{chosenSheets.length === 1 ? "" : "s"}
                {tooMany ? ` · at most ${RFI_SET_MAX_ELEMENTS} elements in one RFI` : created.length ? ` · ${created.length} RFI${created.length === 1 ? "" : "s"} created` : ""}
              </>
            )}
          </span>
          <div className="flex gap-2">
            {finished || !stage ? (
              <Button onClick={close}>Done</Button>
            ) : step === 1 ? (
              <>
                <Button variant="outline" onClick={close}>{created.length ? "Finish" : "Cancel"}</Button>
                <Button variant="outline" onClick={skip}>Skip stage</Button>
                <Button onClick={useStage}>Use this stage <ChevronRightIcon /></Button>
              </>
            ) : step === 2 ? (
              <>
                <Button variant="outline" onClick={() => setStep(1)}>Back</Button>
                <Button disabled={!sheetsReady} onClick={() => setStep(3)}>Next <ChevronRightIcon /></Button>
              </>
            ) : (
              <>
                <Button variant="outline" disabled={create.isPending} onClick={() => setStep(2)}>Back</Button>
                <Button disabled={!ready || create.isPending} onClick={() => create.mutate()}>
                  {create.isPending ? <Spinner /> : null}
                  Create RFI
                </Button>
              </>
            )}
          </div>
        </DialogFooter>
        {create.error && (
          <div className="px-6 pb-4">
            <Notice tone="error">{(create.error as Error).message}</Notice>
          </div>
        )}

        {openPackage && library.data && (
          <PackageDialog
            projectId={projectId}
            library={library.data}
            packageId={openPackage}
            picks={picks}
            onPicks={setPicks}
            onClose={() => setOpenPackage(null)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

/** Search hits grouped by stage: tick an element (all its questions) or one
 * question straight from the list; the stage name opens that stage. */
function SearchResults({
  hits,
  more,
  query,
  picks,
  onElement,
  onQuestion,
  onOpenStage,
}: {
  hits: Hit[];
  more: boolean;
  query: string;
  picks: Picks;
  onElement: (e: RfiLibraryElementDto, on: boolean) => void;
  onQuestion: (elementId: string, questionId: string, on: boolean) => void;
  /** Absent inside a stage's own window, where there is no stage to open. */
  onOpenStage?: (packageId: string) => void;
}) {
  if (!hits.length) {
    return <p className="text-muted-foreground rounded-lg border border-dashed p-4 text-sm">Nothing matches “{query.trim()}”.</p>;
  }
  const stages = [...new Set(hits.map((h) => h.pkg.id))];
  return (
    <div className="flex flex-col gap-4">
      {stages.map((id) => {
        const inStage = hits.filter((h) => h.pkg.id === id);
        const pkg = inStage[0]!.pkg;
        return (
          <section key={id} className="rounded-xl border">
            {onOpenStage && <button type="button" onClick={() => onOpenStage(id)}
              className="bg-muted/40 hover:bg-muted flex w-full items-baseline gap-2 rounded-t-xl border-b px-4 py-2.5 text-left">
              <span className="text-muted-foreground text-xs font-medium">Stage {pkg.id}</span>
              <span className="text-sm font-semibold">{pkg.name}</span>
              <span className="text-muted-foreground ml-auto text-xs">Open stage</span>
            </button>}
            <ul className="flex flex-col divide-y">
              {inStage.map(({ element, questions }) => {
                const chosen = picks[element.id] ?? [];
                const total = flat(element.questions).length;
                return (
                  <li key={element.id} className="flex flex-col gap-1.5 px-4 py-3">
                    <AllBox
                      className="text-sm font-medium [&_input]:size-4"
                      label={`${element.name} (${chosen.length} of ${total} questions)`}
                      count={chosen.length}
                      total={total}
                      onChange={(on) => onElement(element, on)}
                    />
                    {questions.length > 0 && (
                      <ul className="flex flex-col gap-1 pl-6">
                        {questions.map((q) => (
                          <li key={q.id}>
                            <label className="flex cursor-pointer items-start gap-2 text-sm">
                              <Checkbox className="mt-0.5" checked={chosen.includes(q.id)}
                                onCheckedChange={(v) => onQuestion(element.id, q.id, v === true)} />
                              <span>{q.text}</span>
                            </label>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
      {more && <p className="text-muted-foreground text-sm">More results. Add a word to narrow the search.</p>}
    </div>
  );
}

/** One stage's elements: include or leave out each, narrow its questions, add
 * questions, follow-ups and elements of the project's own. */
function PackageDialog({
  projectId,
  library,
  packageId,
  picks,
  onPicks,
  onClose,
}: {
  projectId: string;
  library: RfiLibraryDto;
  packageId: string;
  picks: Picks;
  onPicks: (update: (prev: Picks) => Picks) => void;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const pkg = library.packages.find((p) => p.id === packageId)!;
  const [expanded, setExpanded] = useState<string | null>(null);
  const [newElement, setNewElement] = useState("");
  const [query, setQuery] = useState("");
  const hits = useMemo(() => searchLibrary([pkg], query), [pkg, query]);
  const setFor = (id: string, ids: string[]) => onPicks((prev) => ({ ...prev, [id]: ids }));

  const addElement = useMutation({
    mutationFn: () => api.addLibraryElement(projectId, { packageId, name: newElement.trim() }),
    onSuccess: async (row) => {
      await queryClient.invalidateQueries({ queryKey: ["rfi-library", projectId] });
      const fresh = queryClient.getQueryData<RfiLibraryDto>(["rfi-library", projectId]);
      const element = fresh?.packages.flatMap((p) => p.elements).find((e) => e.id === row.id);
      setFor(row.id, element ? allQuestions(element) : []);
      setExpanded(row.id);
      setNewElement("");
    },
  });
  const removeElement = useMutation({
    mutationFn: (id: string) => api.deleteLibraryElement(projectId, id),
    onSuccess: async (_r, id) => {
      onPicks((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => k !== id)));
      await queryClient.invalidateQueries({ queryKey: ["rfi-library", projectId] });
    },
  });

  const onCount = pkg.elements.filter((e) => picks[e.id]?.length).length;
  const allOn = onCount === pkg.elements.length;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[88vh] flex-col gap-0 p-0 sm:max-w-3xl">
        <DialogHeader className="border-b px-6 py-4">
          <DialogTitle className="text-lg">
            Stage {pkg.id} · {pkg.name}
          </DialogTitle>
          <DialogDescription className="text-sm">
            Untick what this RFI should not check. Open an element to choose its questions or add your own.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-2 overflow-y-auto px-6 py-4">
          <SearchBox value={query} onChange={setQuery} placeholder={`Search ${pkg.name}: elements and questions`} />
          {query.trim() ? (
            <SearchResults
              hits={hits.out}
              more={hits.more}
              query={query}
              picks={picks}
              onElement={(e, on) => setFor(e.id, on ? allQuestions(e) : [])}
              onQuestion={(elementId, id, on) => {
                const had = picks[elementId] ?? [];
                setFor(elementId, on ? [...new Set([...had, id])] : had.filter((x) => x !== id));
              }}
            />
          ) : (
          <>
          <AllBox
            className="text-muted-foreground px-3 pb-1 text-sm font-medium [&_input]:size-4"
            label={`All elements (${onCount} of ${pkg.elements.length})`}
            count={onCount}
            total={pkg.elements.length}
            onChange={(on) => onPicks((prev) => ({ ...prev, ...setStage(pkg, on) }))}
          />
          {pkg.elements.map((e) => {
            const total = flat(e.questions).length;
            const on = picks[e.id]?.length ?? 0;
            const isOpen = expanded === e.id;
            return (
              <div key={e.id} className={cn("rounded-lg border", on ? "bg-card" : "bg-muted/30")}>
                <div className="flex items-center gap-3 p-3">
                  <Checkbox
                    checked={on > 0}
                    aria-label={`Include ${e.name}`}
                    onCheckedChange={(v) => setFor(e.id, v === true ? allQuestions(e) : [])}
                  />
                  <button
                    type="button"
                    className="flex min-w-0 flex-1 items-center gap-2 text-left"
                    onClick={() => setExpanded(isOpen ? null : e.id)}
                  >
                    {isOpen ? <ChevronDownIcon className="size-4 shrink-0" /> : <ChevronRightIcon className="size-4 shrink-0" />}
                    <span className="truncate text-sm font-medium">{e.name}</span>
                    {e.custom && <Badge variant="outline">yours</Badge>}
                    <span className="text-muted-foreground ml-auto shrink-0 text-xs">
                      {on} of {total} questions
                    </span>
                  </button>
                  {e.custom && (
                    <button
                      type="button"
                      className="text-muted-foreground hover:text-destructive"
                      title="Delete this element and its questions"
                      disabled={removeElement.isPending}
                      onClick={() => removeElement.mutate(e.id)}
                    >
                      <Trash2Icon className="size-4" />
                    </button>
                  )}
                </div>
                {isOpen && (
                  <div className="border-t px-4 py-3">
                    <QuestionTree
                      projectId={projectId}
                      element={e}
                      selected={picks[e.id] ?? []}
                      onSelect={(ids) => setFor(e.id, ids.slice(0, QUESTIONS_PER_ELEMENT))}
                      roomy
                    />
                  </div>
                )}
              </div>
            );
          })}
          </>
          )}
          <div className="mt-2 flex gap-2">
            <Input
              value={newElement}
              maxLength={120}
              placeholder={`Add an element to ${pkg.name}`}
              className="h-9 text-sm"
              onChange={(e) => setNewElement(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && newElement.trim() && addElement.mutate()}
            />
            <Button variant="outline" disabled={!newElement.trim() || addElement.isPending} onClick={() => addElement.mutate()}>
              {addElement.isPending ? <Spinner /> : <PlusIcon />} Add element
            </Button>
          </div>
          {(addElement.error || removeElement.error) && (
            <Notice tone="error">{((addElement.error ?? removeElement.error) as Error).message}</Notice>
          )}
        </div>
        <DialogFooter className="border-t px-6 py-4 sm:justify-between">
          <Button variant="outline" onClick={() => onPicks((prev) => ({ ...prev, ...setStage(pkg, !allOn) }))}>
            {allOn ? "Unselect all" : "Select all"}
          </Button>
          <Button onClick={onClose}>Done</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** One RFI: its reviews, their price, Start, and the findings they made. */
function RfiSetDialog({
  projectId,
  setId,
  initialErrors,
  onClose,
  onFinished,
}: {
  projectId: string;
  setId: string;
  initialErrors: RfiSetDetailDto["planErrors"];
  onClose: () => void;
  onFinished: () => void;
}) {
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState(initialErrors);
  const detail = useQuery({
    queryKey: ["rfi-set", projectId, setId],
    queryFn: () => api.getRfiSet(projectId, setId),
    refetchInterval: (q) => (q.state.data?.reviews.some((r) => ACTIVE.includes(r.status)) ? 3000 : false),
  });
  const library = useQuery({ queryKey: ["rfi-library", projectId], queryFn: () => api.rfiLibrary(projectId) });
  const names = useMemo(
    () => new Map((library.data?.packages ?? []).flatMap((p) => p.elements).map((e) => [e.id, e.name])),
    [library.data],
  );

  const refresh = (d?: RfiSetDetailDto) => {
    if (d) {
      queryClient.setQueryData(["rfi-set", projectId, setId], d);
      setErrors(d.planErrors);
    }
    void queryClient.invalidateQueries({ queryKey: ["rfi-sets", projectId] });
  };
  const plan = useMutation({ mutationFn: () => api.planRfiSet(projectId, setId), onSuccess: refresh });
  const start = useMutation({ mutationFn: () => api.startRfiSet(projectId, setId), onSuccess: refresh });
  const remove = useMutation({
    mutationFn: () => api.deleteRfiSet(projectId, setId),
    onSuccess: () => {
      refresh();
      onClose();
    },
  });
  // Reviews finishing refresh the project's lists too.
  const active = detail.data?.reviews.filter((r) => ACTIVE.includes(r.status)).length ?? 0;
  const wasActive = useRef(active);
  useEffect(() => {
    if (wasActive.current > 0 && active === 0) {
      refresh();
      onFinished();
    }
    wasActive.current = active;
  }, [active]);

  const d = detail.data;
  const planned = d?.reviews.filter((r) => r.status === "planned") ?? [];
  // The set's price is the server's: one reading for every element when they are read together.
  const plannedCost = planned.length ? usd(d?.costLowUsd ?? null, d?.costHighUsd ?? null) : null;
  const aloneCost = d?.readTogether ? usd(d.separateLowUsd, d.separateHighUsd) : null;
  const pending = d?.candidates.filter((c) => c.status === "pending") ?? [];
  const errorOf = (elementId: string) => errors.find((e) => e.elementId === elementId)?.error;
  const busy = plan.isPending || start.isPending || remove.isPending;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[92vh] flex-col gap-0 p-0 sm:max-w-4xl">
        <DialogHeader className="border-b px-6 py-4">
          <DialogTitle className="text-xl">{d?.name ?? "RFI"}</DialogTitle>
          <DialogDescription className="text-sm">
            {d ? `Sheets: ${d.sheets.join(", ")}` : "Loading…"}
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-6 overflow-y-auto px-6 py-5">
          {detail.isLoading || !d ? (
            <Spinner />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                {planned.length > 0 && (
                  <Button disabled={busy} onClick={() => start.mutate()}>
                    {start.isPending ? <Spinner /> : <PlayIcon />}
                    Start {planned.length} review{planned.length === 1 ? "" : "s"}
                    {plannedCost ? ` · est. ${plannedCost}` : ""}
                  </Button>
                )}
                {active === 0 && (
                  <Button variant="outline" disabled={busy} onClick={() => plan.mutate()}>
                    {plan.isPending ? <Spinner /> : <RefreshCwIcon />}
                    {planned.length ? "Price again" : "Price it again"}
                  </Button>
                )}
                <Button variant="ghost" className="ml-auto" disabled={busy} onClick={() => remove.mutate()}>
                  <Trash2Icon /> Delete RFI
                </Button>
              </div>
              {planned.length > 0 && (
                <p className="text-muted-foreground -mt-3 text-sm">
                  Nothing has been sent to the AI yet. The price is a range because token counts are estimated.
                  {aloneCost && ` The sheets are read once for all ${planned.length} elements (${aloneCost} if each read them alone); the prices beside each element are for reading alone.`}
                </p>
              )}
              {(plan.error || start.error || remove.error) && (
                <Notice tone="error">{((plan.error ?? start.error ?? remove.error) as Error).message}</Notice>
              )}

              <section className="flex flex-col gap-2">
                <h4 className="text-sm font-semibold">Elements ({d.items.length})</h4>
                <ul className="flex flex-col divide-y rounded-lg border">
                  {d.items.map((item) => {
                    const run = newestPerElement(d.reviews).find((r) => r.library?.element.id === item.elementId);
                    const err = errorOf(item.elementId) ?? (run?.status === "failed" || run?.status === "stale" ? run.error : null);
                    const cost = run?.estimate ? usd(run.estimate.costLowUsd, run.estimate.costHighUsd) : null;
                    return (
                      <li key={item.elementId} className="flex flex-col gap-1.5 p-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-medium">{run?.library?.element.name ?? names.get(item.elementId) ?? item.elementId}</span>
                          <span className="text-muted-foreground text-xs">{item.questionIds.length} questions</span>
                          <span className="ml-auto flex items-center gap-2 text-xs">
                            {cost && run?.status === "planned" && <span className="text-muted-foreground">est. {cost}</span>}
                            {run && run.candidates > 0 && <span>{run.candidates} found</span>}
                            <Badge variant={run ? (run.status === "failed" ? "destructive" : "outline") : "secondary"}>
                              {run ? REVIEW_LABEL[run.status] : "Not priced"}
                            </Badge>
                          </span>
                        </div>
                        {run && ACTIVE.includes(run.status) && (
                          <JobProgress
                            text={
                              run.status === "queued"
                                ? "Waiting for a free slot…"
                                : `${RFI_REVIEW_STAGE_LABELS[run.stage ?? "discovery"]}…`
                            }
                            percent={run.progress}
                            label={`${run.library?.element.name ?? "Element"} review`}
                          />
                        )}
                        {run?.status === "failed" && !errorOf(item.elementId) ? (
                          <ProblemNotice detail={run.error} />
                        ) : (
                          err && <span className="text-destructive text-xs">{userMessage(err)}</span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </section>

              <section className="flex flex-col gap-2">
                <h4 className="text-sm font-semibold">
                  Findings {pending.length > 0 && <span className="text-muted-foreground font-normal">({pending.length} to review)</span>}
                </h4>
                <SetFindings projectId={projectId} setId={setId} onFinished={onFinished} showRuns={false} />
              </section>
            </>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

/**
 * One Create RFI's findings waiting for a decision, with Accept and Dismiss.
 * Shown in the card's slider and in its full view; both read the same cached
 * set, so a decision in one shows in the other.
 */
/** Each element's NEWEST review: a re-run replaces the one before it. */
function newestPerElement(reviews: RfiSetDetailDto["reviews"]): RfiSetDetailDto["reviews"] {
  const newest = new Map<string, RfiSetDetailDto["reviews"][number]>();
  for (const r of [...reviews].sort((a, b) => b.createdAt.localeCompare(a.createdAt))) {
    const key = r.library?.element.id ?? r.id;
    if (!newest.has(key)) newest.set(key, r);
  }
  return [...newest.values()];
}

/** How many of a running RFI's elements have finished, as a bar. */
function SetProgress({ runs, progress }: { runs: RfiSetDto["runs"]; progress: number }) {
  const n = (k: RfiReviewStatus) => runs[k] ?? 0;
  const total = Object.values(runs).reduce((a, b) => a + (b ?? 0), 0);
  const done = n("ready") + n("partial") + n("failed") + n("cancelled") + n("stale");
  return (
    <JobProgress
      text={`${done} of ${total} element${total === 1 ? "" : "s"} finished`}
      percent={progress}
      label="RFI progress"
    />
  );
}

function SetFindings({
  projectId,
  setId,
  onFinished,
  showRuns = true,
}: {
  projectId: string;
  setId: string;
  onFinished: () => void;
  /** Off where the Elements list above already shows each run's progress and failure. */
  showRuns?: boolean;
}) {
  const queryClient = useQueryClient();
  const detail = useQuery({
    queryKey: ["rfi-set", projectId, setId],
    queryFn: () => api.getRfiSet(projectId, setId),
    refetchInterval: (q) => (q.state.data?.reviews.some((r) => ACTIVE.includes(r.status)) ? 3000 : false),
  });
  const decided = () => {
    void queryClient.invalidateQueries({ queryKey: ["rfi-set", projectId, setId] });
    void queryClient.invalidateQueries({ queryKey: ["rfi-sets", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["rfi-candidates", projectId] });
    onFinished();
  };
  const accept = useMutation({ mutationFn: (id: string) => api.acceptRfiCandidate(projectId, id), onSuccess: decided });
  const dismiss = useMutation({
    mutationFn: ({ id, choice }: { id: string; choice: DismissChoice }) => api.dismissRfiCandidate(projectId, id, choice),
    onSuccess: decided,
  });

  const d = detail.data;
  if (!d) return detail.error ? <Notice tone="error">{(detail.error as Error).message}</Notice> : <Spinner />;
  const pending = d.candidates.filter((c) => c.status === "pending");
  const decidedCount = d.candidates.length - pending.length;
  const active = d.reviews.some((r) => ACTIVE.includes(r.status));
  // Each element's newest run, shown while it runs or once it failed;
  // finished ones speak through their findings.
  const shown = showRuns ? newestPerElement(d.reviews).filter((r) => ACTIVE.includes(r.status) || r.status === "failed") : [];
  return (
    <div className="flex flex-col gap-2">
      {shown.length > 0 && (
        <ul className="flex flex-col gap-2.5 rounded-lg border p-3">
          {shown.map((run) => (
            <li key={run.id} className="flex flex-col gap-1.5">
              <span className="text-sm font-medium">{run.library?.element.name ?? "Review"}</span>
              {run.status === "failed" ? (
                <ProblemNotice detail={run.error} />
              ) : (
                <JobProgress
                  text={
                    run.status === "queued"
                      ? "Waiting for a free slot…"
                      : `${RFI_REVIEW_STAGE_LABELS[run.stage ?? "discovery"]}…`
                  }
                  percent={run.progress}
                  label={`${run.library?.element.name ?? "Element"} review`}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {pending.length === 0 ? (
        <p className="text-muted-foreground text-sm">
          {active
            ? "Reviews are running. Findings appear here as each one finishes."
            : d.candidates.length
              ? "Every finding has been decided."
              : d.reviews.some((r) => r.status === "planned")
                ? "Not started yet. Nothing is sent to the AI until you press Start."
                : "No findings yet."}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {pending.map((c) => (
            <CandidateCard
              key={c.id}
              projectId={projectId}
              candidate={c}
              busy={accept.isPending || dismiss.isPending}
              onAccept={() => accept.mutate(c.id)}
              onDismiss={(choice) => dismiss.mutate({ id: c.id, choice })}
            />
          ))}
        </ul>
      )}
      {decidedCount > 0 && (
        <p className="text-muted-foreground text-xs">{decidedCount} already decided. Accepted ones are in the RFI log.</p>
      )}
      {(accept.error || dismiss.error) && <Notice tone="error">{((accept.error ?? dismiss.error) as Error).message}</Notice>}
    </div>
  );
}


/** Tick a level and its sheets are ticked: every sheet the sheet read found drawn for it; untick it and they go.
 * Several levels may be ticked. Typical floors (`typicalFloors`) are offered as one choice, so one review covers them all. */
function LevelChooser({
  sheets,
  onPick,
}: {
  sheets: LibrarySheet[];
  onPick: (pick: { levels: string[]; added: string[]; removed: string[]; name: string }) => void;
}) {
  const levels = useMemo(() => {
    const by = new Map<string, string[]>();
    for (const s of sheets) for (const level of s.levels ?? []) by.set(level, [...(by.get(level) ?? []), s.sheetNumber]);
    return [...by.entries()].sort(([a], [b]) => {
      const [x, y] = [levelRank(a), levelRank(b)];
      return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]);
    });
  }, [sheets]);
  const groups = useMemo(() => typicalFloors(sheets), [sheets]);
  const choices = useMemo(
    () => [
      ...groups.map((g) => ({ key: `typical:${g.label}`, level: g.levels[0]!, sheets: g.sheets, name: `${g.label} (typical)`, label: `${g.label} (typical) · ${g.sheets.length} sheets` })),
      ...levels.map(([level, numbers]) => ({ key: level, level, sheets: numbers, name: levelLabel(level), label: `${levelLabel(level)} · ${numbers.length} sheet${numbers.length === 1 ? "" : "s"}` })),
    ],
    [groups, levels],
  );
  const [picked, setPicked] = useState<string[]>([]);
  const union = (keys: string[]) => new Set(choices.filter((c) => keys.includes(c.key)).flatMap((c) => c.sheets));
  const toggle = (key: string) => {
    const next = picked.includes(key) ? picked.filter((k) => k !== key) : [...picked, key];
    const [before, after] = [union(picked), union(next)];
    const ticked = choices.filter((c) => next.includes(c.key));
    setPicked(next);
    onPick({
      levels: [...new Set(ticked.map((c) => c.level))],
      added: [...after].filter((n) => !before.has(n)),
      // A sheet another ticked level still draws stays.
      removed: [...before].filter((n) => !after.has(n)),
      name: ticked.map((c) => c.name).join(", "),
    });
  };
  const groupsPicked = groups.filter((g) => picked.includes(`typical:${g.label}`));
  if (!levels.length) {
    return (
      <p className="text-muted-foreground text-sm">
        No levels read yet. Use <span className="font-medium">Re-read sheets</span> in Categories to find them.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button type="button" variant="outline" className="h-10 w-72 justify-between text-sm font-normal" aria-label="Levels">
              <span className={cn("truncate", !picked.length && "text-muted-foreground")}>
                {picked.length === 0
                  ? "Pick levels to tick their sheets"
                  : picked.length === 1
                    ? choices.find((c) => c.key === picked[0])?.label
                    : `${picked.length} levels picked`}
              </span>
              <ChevronDownIcon className="opacity-50" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="max-h-80 w-(--radix-dropdown-menu-trigger-width) overflow-y-auto">
            {choices.map((c) => (
              <DropdownMenuCheckboxItem
                key={c.key}
                checked={picked.includes(c.key)}
                // Radix closes on select by default; a multi-select must not.
                onSelect={(event) => event.preventDefault()}
                onCheckedChange={() => toggle(c.key)}
              >
                {c.label}
              </DropdownMenuCheckboxItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
        <span className="text-muted-foreground text-sm">Untick a level to take its sheets off. You can still untick sheets or add others below.</span>
      </div>
      {groupsPicked.map((group) => (
        <p key={group.label} className="text-muted-foreground text-sm">
          {group.label} share their plans, so one review covers them all. {levelLabel(group.levels[0]!)}&apos;s own sheets stand for the rest
          {group.leftOut.length > 0 && <>; left out: {group.leftOut.join(", ")}. Add any whose floor differs</>}.
        </p>
      ))}
    </div>
  );
}
