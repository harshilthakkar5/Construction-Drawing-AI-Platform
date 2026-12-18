import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { elementIcon, STAGE_ICONS } from "./elementIcons";
import { ArrowLeftIcon, BoxIcon, CheckIcon, InfoIcon, MessageCircleQuestionIcon, SparklesIcon, ChevronDownIcon, ChevronRightIcon, ClipboardListIcon, FileQuestionIcon, PencilIcon, PlayIcon, PlusIcon, RefreshCwIcon, SearchIcon, Trash2Icon, XIcon } from "lucide-react";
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
import { AllBox, defaultQuestions, flat, QuestionTree, SheetPicker, useLibrarySheets } from "@/components/LibraryPicker";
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
/** What ticking an element ticks: the client's primary questions; the rest wait for the person. */
const startQuestions = (e: RfiLibraryElementDto) => defaultQuestions(e).slice(0, QUESTIONS_PER_ELEMENT);
/** A stage as it opens (client, 18 Dec): every element's PRIMARY questions ticked, nothing else;
 * an element with no primary question starts unticked. */
const primaryPicks = (pkg: RfiLibraryDto["packages"][number] | undefined): Picks =>
  Object.fromEntries((pkg?.elements ?? []).map((e) => [e.id, flat(e.questions).filter((q) => q.tier === "primary")
    .map((q) => q.id).slice(0, QUESTIONS_PER_ELEMENT)] as const).filter(([, ids]) => ids.length));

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
  const [editing, setEditing] = useState<Editing | null>(null);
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
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline"
              onClick={() => setOpen({ id: current.id, errors: [] })}>
              {current.runs.planned ? <><PlayIcon /> See the price and start</> : <>Elements and progress</>}
            </Button>
            <Button size="sm" variant="outline"
              disabled={ACTIVE.some((a) => current.runs[a])}
              title={ACTIVE.some((a) => current.runs[a]) ? "It is being checked right now. Edit it once its reviews finish." : "Change its name, sheets or questions"}
              onClick={() => setEditing({ id: current.id, name: current.name, sheets: current.sheets, items: current.items })}>
              <PencilIcon /> Edit
            </Button>
          </div>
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
      {editing && (
        <CreateRfiDialog
          projectId={projectId}
          existingNames={(sets.data ?? []).map((x) => x.name)}
          edit={editing}
          onClose={(saved) => {
            setEditing(null);
            // Saved: open its new price and Start, as after creating.
            if (saved.length) {
              const d = queryClient.getQueryData<RfiSetDetailDto>(["rfi-set", projectId, saved[0]!]);
              setOpen({ id: saved[0]!, errors: d?.planErrors ?? [] });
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

/** The value, once it has stopped changing for `ms`: a price asked per pause, not per tick. */
function useSettled<T>(value: T, ms = 400): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return settled;
}

const money = (n: number | null | undefined) =>
  n == null ? null : n >= 0.01 ? `$${n.toFixed(2)}` : n > 0 ? `$${Number(n.toPrecision(1))}` : "$0";

/** An RFI being edited: its saved name, sheets and elements. */
type Editing = { id: string; name: string; sheets: string[]; items: { elementId: string; questionIds: string[] }[] };

/**
 * Create RFI on one page: the library's stages as chips (wrapping, no scroll);
 * picking one shows its name, sheets and questions together, every question
 * unticked, with a rough price per element and per question as they are ticked.
 * Each stage used becomes its own RFI. With `edit`, the same page edits a saved
 * RFI: its elements listed, its choice ticked, saved over it.
 */
/** A numbered section of the Create RFI page. */
function Step({ n, title, note, hidden, children }: { n: number; title: React.ReactNode; note?: React.ReactNode; hidden?: boolean; children: React.ReactNode }) {
  return (
    <section className={cn("bg-card flex flex-col gap-3 rounded-xl border p-4", hidden && "hidden")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2.5 text-base font-semibold">
          <span className="bg-primary text-primary-foreground flex size-6 shrink-0 items-center justify-center rounded-full text-xs">{n}</span>
          {title}
        </h3>
        {note && <span className="text-muted-foreground text-xs">{note}</span>}
      </div>
      {children}
    </section>
  );
}

/** The three steps of one stage, as a vertical list on the left: number, title, hint. */
function StepRail({ step, onStep, items }: {
  step: number;
  onStep: (n: number) => void;
  items: { title: string; hint: string; done: boolean }[];
}) {
  return (
    <ol aria-label="Steps" className="bg-card flex shrink-0 flex-col rounded-xl border p-3 md:sticky md:top-0 md:w-56">
      {items.map((it, i) => {
        const n = i + 1;
        const current = n === step;
        return (
          <li key={it.title} className="relative flex">
            {i < items.length - 1 && <span aria-hidden className="bg-border absolute top-10 bottom-0 left-[1.4rem] w-px" />}
            <button type="button" onClick={() => onStep(n)} aria-current={current ? "step" : undefined}
              className={cn("flex w-full items-start gap-3 rounded-lg p-2 pb-5 text-left", current ? "bg-primary/5" : "hover:bg-accent/50")}>
              <span className={cn("relative z-10 flex size-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold",
                current ? "border-primary bg-primary text-primary-foreground"
                  : it.done ? "border-primary/40 bg-primary/10 text-primary" : "bg-card text-muted-foreground")}>
                {it.done && !current ? <CheckIcon className="size-4" /> : n}
              </span>
              <span className="flex min-w-0 flex-col">
                <span className={cn("text-sm font-semibold", current ? "text-primary" : "text-foreground")}>{it.title}</span>
                <span className="text-muted-foreground text-xs">{it.hint}</span>
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function CreateRfiDialog({
  projectId,
  existingNames,
  onClose,
  edit,
}: {
  projectId: string;
  existingNames: string[];
  /** The RFIs made (or the one edited) in this dialog, in order. */
  onClose: (created: string[]) => void;
  edit?: Editing;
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
  const [outcomes, setOutcomes] = useState<Record<string, StageOutcome>>({});
  const [finished, setFinished] = useState(false);
  const [step, setStep] = useState(1);
  const [name, setName] = useState(edit?.name ?? "");
  const autoName = useRef("");
  const [chosenSheets, setChosenSheets] = useState<string[]>(edit?.sheets ?? []);
  const [levels, setLevels] = useState<string[]>([]);
  const [levelsLabel, setLevelsLabel] = useState("");
  const [picks, setPicks] = useState<Picks>(() => Object.fromEntries((edit?.items ?? []).map((i) => [i.elementId, i.questionIds])));
  const [expanded, setExpanded] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [newElement, setNewElement] = useState("");

  const stage = packages[stageIdx];
  // The elements on the page: a stage's, or when editing, every stage the RFI has elements in.
  const elements = useMemo(() => {
    if (!edit) return stage?.elements ?? [];
    const ids = new Set(edit.items.map((i) => i.elementId));
    return packages.filter((p) => p.elements.some((e) => ids.has(e.id))).flatMap((p) => p.elements);
  }, [edit, stage, packages]);
  const created = Object.values(outcomes).flatMap((o) => (o.kind === "created" ? [o] : []));
  const taken = [...existingNames.filter((n) => n !== edit?.name), ...created.map((o) => o.name)];
  const chosen = Object.entries(picks).filter(([, ids]) => ids.length > 0);
  const questionCount = chosen.reduce((n, [, ids]) => n + ids.length, 0);
  const close = () => onClose(created.map((o) => o.id));

  // A stage's name until the person types their own (and, for a name already used, the levels).
  useEffect(() => {
    if (edit || !stage) return;
    const next = stageRfiName(stage.name, levelsLabel, taken);
    if (!name.trim() || name === autoName.current) setName(next);
    autoName.current = next;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage?.id, levelsLabel, edit]);

  // The first stage's primary questions, once the library has loaded.
  const seeded = useRef<string | null>(null);
  useEffect(() => {
    if (edit || !stage || seeded.current) return;
    seeded.current = stage.id;
    setPicks(primaryPicks(stage));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage?.id, edit]);

  /** Start a stage afresh: its primary questions ticked, no sheets, the stage's own name. */
  const openStage = (i: number) => {
    seeded.current = packages[i]?.id ?? null;
    setStageIdx(i);
    setFinished(false);
    setStep(1);
    setPicks(primaryPicks(packages[i]));
    setChosenSheets([]);
    setLevels([]);
    setLevelsLabel("");
    setQuery("");
    setExpanded(null);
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

  // Every sheet the chosen elements need on the chosen floor (or each element's own:
  // foundations on the lowest level, roof items on the roof), each with why.
  const suggestion = useMemo(() => {
    const reasons: Record<string, string[]> = {};
    const assumed = new Map<string, string[]>();
    for (const [id] of chosen) {
      const e = elements.find((x) => x.id === id);
      if (!e) continue;
      const pkgName = packages.find((p) => p.elements.some((x) => x.id === id))?.name;
      for (const level of levels.length ? levels : [null]) {
        const r = suggestForElement(e, sheets, { stageName: pkgName, level });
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
  }, [picks, elements, sheets, levels]);

  // Before anything is priced: the schedules, sections and details the chosen
  // elements ask for that are not among the sheets to read.
  const gaps = useMemo(() => {
    const by = new Map(sheets.map((s) => [s.sheetNumber, s]));
    const reading = chosenSheets.flatMap((n) => by.get(n) ?? []);
    const out: { element: string; entry: string; inProject: string | null }[] = [];
    for (const [id] of chosen) {
      const e = elements.find((x) => x.id === id);
      if (e) for (const g of missingSheetKinds(e, reading, sheets)) out.push({ element: e.name, ...g });
    }
    return out;
  }, [picks, elements, sheets, chosenSheets]);

  // A rough price per element and per question, asked once the ticking pauses. No AI call.
  const priceItems = useSettled(useMemo(() => elements.map((e) => ({ elementId: e.id, questionIds: picks[e.id] ?? [] })), [elements, picks]));
  const price = useQuery({
    queryKey: ["rfi-set-estimate", projectId, priceItems],
    queryFn: () => api.estimateRfiSet(projectId, priceItems),
    enabled: priceItems.length > 0,
    staleTime: 60_000,
    placeholderData: (prev) => prev,
  });
  const priceOf = new Map((price.data?.elements ?? []).map((e) => [e.elementId, e]));

  const save = useMutation({
    mutationFn: async () => {
      const body = { name: name.trim(), sheets: chosenSheets, items: chosen.map(([elementId, questionIds]) => ({ elementId, questionIds })) };
      const made = edit ? await api.editRfiSet(projectId, edit.id, body) : await api.createRfiSet(projectId, body);
      // Price it at once: one plan per element, no AI call (an edit re-prices only what changed). Start is a separate press.
      return api.planRfiSet(projectId, made.id, edit ? { onlyMissing: true } : undefined);
    },
    onSuccess: (detail) => {
      queryClient.setQueryData(["rfi-set", projectId, detail.id], detail);
      void queryClient.invalidateQueries({ queryKey: ["rfi-sets", projectId] });
      if (edit) return onClose([detail.id]);
      if (!stage) return;
      const next = { ...outcomes, [stage.id]: { kind: "created", id: detail.id, name: detail.name, cost: usd(detail.costLowUsd, detail.costHighUsd) } as const };
      setOutcomes(next);
      nextStage(stageIdx, next);
    },
  });

  const addElement = useMutation({
    mutationFn: () => api.addLibraryElement(projectId, { packageId: stage!.id, name: newElement.trim() }),
    onSuccess: async (row) => {
      await queryClient.invalidateQueries({ queryKey: ["rfi-library", projectId] });
      setExpanded(row.id);
      setNewElement("");
    },
  });
  const removeElement = useMutation({
    mutationFn: (id: string) => api.deleteLibraryElement(projectId, id),
    onSuccess: async (_r, id) => {
      setPicks((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => k !== id)));
      await queryClient.invalidateQueries({ queryKey: ["rfi-library", projectId] });
    },
  });

  // Search: which stage, element and question each match is in. Ticking a hit in
  // another stage moves to that stage, its primary questions ticked, plus the hit.
  const hits = useMemo(() => searchLibrary(edit ? packages.filter((p) => p.elements.some((e) => elements.includes(e))) : packages, query), [packages, elements, edit, query]);
  const inStage = (elementId: string) => packages.find((p) => p.elements.some((e) => e.id === elementId));
  const tickFromSearch = (elementId: string, ids: string[] | ((had: string[]) => string[])) => {
    const pkg = inStage(elementId);
    if (!pkg) return;
    const fresh = !edit && pkg.id !== stage?.id;
    if (fresh) openStage(packages.indexOf(pkg));
    setPicks((prev) => ({ ...prev, [elementId]: typeof ids === "function" ? ids(prev[elementId] ?? []) : ids }));
  };
  const tooMany = chosen.length > RFI_SET_MAX_ELEMENTS;
  const stillProcessing = chosenSheets.filter((n) => sheets.find((x) => x.sheetNumber === n)?.processed === false);
  const ready = name.trim().length > 0 && chosenSheets.length > 0 && chosen.length > 0 && !tooMany;
  const missing = !name.trim() ? "Give it a name" : !chosenSheets.length ? "Pick at least one sheet" : !chosen.length ? "Tick at least one question" : null;
  const showForm = edit ? true : !finished && !!stage;
  const total = usd(price.data?.costLowUsd ?? null, price.data?.costHighUsd ?? null);

  return (
    <Dialog open onOpenChange={(o) => !o && close()}>
      <DialogContent className="flex max-h-[94vh] flex-col gap-0 p-0 sm:max-w-5xl">
        <DialogHeader className="border-b px-6 pt-5 pb-4">
          <div className="flex items-start gap-3">
            <span className="bg-primary text-primary-foreground flex size-11 shrink-0 items-center justify-center rounded-xl">
              <MessageCircleQuestionIcon className="size-6" />
            </span>
            <div className="flex flex-col gap-1">
              <DialogTitle className="text-xl">{edit ? `Edit "${edit.name}"` : "Create RFI"}</DialogTitle>
              <DialogDescription className="text-sm">
                {edit
                  ? "Change the name, the sheets or the questions. Its price is worked out again when you save; nothing is sent to the AI."
                  : "Pick a stage, then its sheets and the questions you want checked. Each stage becomes its own RFI. You see the price before anything is sent to the AI."}
              </DialogDescription>
            </div>
          </div>
          {!edit && packages.length > 0 && (
            <ol aria-label="Stages" className="-mx-2 mt-4 flex overflow-x-auto pb-1">
              {packages.map((p, i) => {
                const o = outcomes[p.id];
                const current = !finished && i === stageIdx;
                const created = o?.kind === "created";
                return (
                  <li key={p.id} className="relative flex min-w-20 flex-1 justify-center">
                    {i > 0 && <span aria-hidden className={cn("absolute top-4 right-1/2 left-[-50%] h-px", outcomes[packages[i - 1]!.id] ? "bg-primary/60" : "bg-muted-foreground/30")} />}
                    <button
                      type="button"
                      disabled={created || save.isPending}
                      onClick={() => openStage(i)}
                      aria-current={current ? "step" : undefined}
                      title={`Stage ${Number(p.id)} · ${p.name}${created ? " · RFI created" : o?.kind === "skipped" ? " · skipped" : ""}`}
                      className="group relative z-10 flex flex-col items-center gap-1.5 px-1 text-center"
                    >
                      <span className={cn(
                        "flex size-8 items-center justify-center rounded-full border text-sm font-semibold transition-colors",
                        current ? "border-primary bg-primary text-primary-foreground shadow-md"
                          : created ? "border-success bg-success text-white"
                            : o?.kind === "skipped" ? "bg-card text-muted-foreground border-dashed"
                              : "bg-card text-foreground group-hover:border-primary/60",
                      )}>
                        {created ? <CheckIcon className="size-4" /> : Number(p.id)}
                      </span>
                      <span className={cn(
                        "max-w-24 border-b-2 pb-1 text-[0.7rem] leading-tight font-medium",
                        current ? "border-primary text-primary" : "text-muted-foreground border-transparent",
                        o?.kind === "skipped" && !current && "line-through",
                      )}>{p.name}</span>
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
        ) : !showForm ? (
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
          <div className="bg-muted/30 flex flex-col gap-4 overflow-y-auto px-6 py-5">
            {!edit && created.length > 0 && (
              <Notice tone="ok">
                &ldquo;{created[created.length - 1]!.name}&rdquo; created
                {created[created.length - 1]!.cost ? `, est. ${created[created.length - 1]!.cost}` : ""}. Nothing is sent
                to the AI until you press Start on it.
              </Notice>
            )}
            <div className="flex flex-wrap items-center gap-3">
              {!edit && stage && (
                <p className="text-lg font-semibold">
                  <span className="text-muted-foreground text-sm">Stage {Number(stage.id)}</span> {stage.name}
                </p>
              )}
              <label className="ml-auto flex min-w-64 flex-1 items-center gap-2 text-sm font-medium sm:max-w-md" htmlFor="rfi-name">
                RFI name
                <Input
                  id="rfi-name"
                  value={name}
                  maxLength={RFI_SET_NAME_CHARS}
                  className="h-9 flex-1 text-sm"
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
            </div>

            <div className="flex flex-col gap-4 md:min-h-[55vh] md:flex-row md:items-start">
            <StepRail step={step} onStep={setStep} items={[
              { title: "Questions to check", hint: "Select what you need.", done: chosen.length > 0 },
              { title: "Levels to read", hint: "Pick levels to tick.", done: levels.length > 0 },
              { title: "Sheets to read", hint: "Search by sheet number or discipline.", done: chosenSheets.length > 0 },
            ]} />
            <div className="flex min-w-0 flex-1 flex-col gap-4">
            <Step n={1} title="Questions to check" hidden={step !== 1}
              note="Primary questions start ticked; open an element to add others, or untick what you do not need. Each element is read on its own, so most of the price is per element.">
              <SearchBox value={query} onChange={setQuery}
                placeholder={edit ? "Search these elements and questions" : "Search every stage, e.g. elevator pit, dowel, top of slab"} />
              {query.trim() ? (
                <SearchResults
                  hits={hits.out}
                  more={hits.more}
                  query={query}
                  picks={picks}
                  onElement={(e, on) => tickFromSearch(e.id, on ? startQuestions(e) : [])}
                  onQuestion={(elementId, id, on) =>
                    tickFromSearch(elementId, (had) => (on ? [...new Set([...had, id])] : had.filter((x) => x !== id)))}
                  onOpenStage={edit ? undefined : (id) => openStage(packages.findIndex((p) => p.id === id))}
                />
              ) : (
                <ul className="flex flex-col gap-1.5">
                  {elements.map((e) => {
                    const n = picks[e.id]?.length ?? 0;
                    const all = allQuestions(e).length;
                    const isOpen = expanded === e.id;
                    const p = priceOf.get(e.id);
                    return (
                      <li key={e.id} className={cn("rounded-lg border shadow-xs", n ? "border-primary/40 bg-primary/5" : "bg-card")}>
                        <div className="flex items-center gap-3 px-3 py-2.5">
                          <AllBox label="" count={n} total={all}
                            onChange={() => setPicks((prev) => ({ ...prev, [e.id]: n ? [] : startQuestions(e) }))} />
                          <button type="button" className="flex min-w-0 flex-1 items-center gap-2 text-left"
                            onClick={() => setExpanded(isOpen ? null : e.id)}>
                            {isOpen ? <ChevronDownIcon className="size-4 shrink-0" /> : <ChevronRightIcon className="size-4 shrink-0" />}
                            {(() => { const Icon = elementIcon(e.name, e.id); return <Icon className="text-primary size-5 shrink-0" aria-hidden />; })()}
                            <span className="truncate text-sm font-medium sm:text-base">{e.name}</span>
                            {e.custom && <Badge variant="outline">yours</Badge>}
                          </button>
                          {p && (
                            <span className="bg-primary/10 text-primary shrink-0 rounded-full px-3 py-1 text-xs font-semibold">
                              {n ? `≈ ${usd(p.costLowUsd, p.costHighUsd)}` : `+${money(p.baseUsd)} to include`}
                            </span>
                          )}
                          <span className="text-muted-foreground w-36 shrink-0 border-l pl-3 text-right text-xs leading-tight whitespace-nowrap">
                            {n} of {all} questions
                          </span>
                          {e.custom && !edit && (
                            <button type="button" className="text-muted-foreground hover:text-destructive"
                              title="Delete this element and its questions" disabled={removeElement.isPending}
                              onClick={() => removeElement.mutate(e.id)}>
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
                              onSelect={(ids) => setPicks((prev) => ({ ...prev, [e.id]: ids.slice(0, QUESTIONS_PER_ELEMENT) }))}
                              roomy
                            />
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              {!edit && stage && !query.trim() && (
                <div className="flex gap-2">
                  <Input value={newElement} maxLength={120} placeholder={`Add your own element to ${stage.name}`} className="h-9 text-sm"
                    onChange={(e) => setNewElement(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && newElement.trim() && addElement.mutate()} />
                  <Button variant="outline" disabled={!newElement.trim() || addElement.isPending} onClick={() => addElement.mutate()}>
                    {addElement.isPending ? <Spinner /> : <PlusIcon />} Add element
                  </Button>
                </div>
              )}
              {(addElement.error || removeElement.error) && (
                <Notice tone="error">{((addElement.error ?? removeElement.error) as Error).message}</Notice>
              )}
              {!!scoped?.removed && (
                <p className="text-muted-foreground text-xs">
                  {scoped.removed} question{scoped.removed === 1 ? " is" : "s are"} left out:{" "}
                  {RFI_SCOPE_TOPICS.filter((t) => outOfScope.includes(t.id)).map((t) => t.label.toLowerCase()).join(", ")} is not in
                  this project&apos;s scope. Change it in Settings, Project scope.
                </p>
              )}
            </Step>

            <Step n={2} title="Levels to read" hidden={step !== 2}>
              <LevelChooser
                sheets={sheets}
                onPick={({ levels: picked, added, removed, name: label }) => {
                  setLevels(picked);
                  setLevelsLabel(label);
                  setChosenSheets((prev) => [...prev.filter((n) => !removed.includes(n)), ...added.filter((n) => !prev.includes(n))]);
                }}
              />
            </Step>

            <Step n={3} hidden={step !== 3} title={<>Sheets to read <span className="text-muted-foreground font-normal">(as many as you need)</span></>}>
              <SheetPicker
                projectId={projectId}
                sheets={sheets}
                value={chosenSheets}
                suggested={suggestion.sheets}
                reasons={suggestion.reasons}
                suggestNote={suggestion.note}
                onChange={setChosenSheets}
                heading=""
                roomy
              />
              {stillProcessing.length > 0 && (
                <p className="text-warning-foreground bg-warning/8 border-warning/30 rounded-md border px-3 py-2 text-sm" role="status">
                  Still being processed: {stillProcessing.join(", ")}. You can save this RFI now; its price and Start are
                  ready once processing finishes.
                </p>
              )}
              {chosenSheets.length > 0 && gaps.length > 0 && (
                <div className="bg-warning/8 border-warning/30 rounded-md border px-3 py-2 text-sm" role="status">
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
            </Step>
            </div>
            </div>
          </div>
        )}

        <DialogFooter className="flex-col items-stretch gap-2 border-t px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
          <span className={cn("bg-muted/60 flex items-center gap-2 rounded-lg px-3 py-2 text-sm", tooMany ? "text-destructive" : "text-muted-foreground")}>
            <InfoIcon className="text-primary size-4 shrink-0" />
            {!showForm ? (
              `${created.length} created · ${Object.values(outcomes).filter((o) => o.kind === "skipped").length} skipped`
            ) : (
              <>
                {chosen.length} element{chosen.length === 1 ? "" : "s"} · {questionCount} question{questionCount === 1 ? "" : "s"} ·{" "}
                {chosenSheets.length} sheet{chosenSheets.length === 1 ? "" : "s"}
                {chosen.length > 0 && total && <> · <strong className="text-foreground">about {total}</strong></>}
                {tooMany ? ` · at most ${RFI_SET_MAX_ELEMENTS} elements in one RFI` : ""}
              </>
            )}
          </span>
          <div className="flex gap-2">
            {!showForm ? (
              <Button onClick={close}>Done</Button>
            ) : (
              <>
                <Button variant="outline" onClick={close}>{!edit && created.length ? "Finish" : "Cancel"}</Button>
                {!edit && <Button variant="outline" disabled={save.isPending} onClick={skip}>Skip stage</Button>}
                {step > 1 && <Button variant="outline" onClick={() => setStep(step - 1)}>Back</Button>}
                {step < 3 && <Button variant="outline" onClick={() => setStep(step + 1)}>Next <ChevronRightIcon /></Button>}
                <Button disabled={!ready || save.isPending} onClick={() => save.mutate()} title={missing ?? undefined}>
                  {save.isPending ? <Spinner /> : <SparklesIcon />}
                  {edit ? "Save changes" : "Create RFI"}
                </Button>
              </>
            )}
          </div>
        </DialogFooter>
        {showForm && missing && (chosen.length > 0 || chosenSheets.length > 0) && (
          <p className="text-muted-foreground -mt-2 px-6 pb-3 text-right text-xs">{missing} to continue.</p>
        )}
        {save.error && (
          <div className="px-6 pb-4">
            <Notice tone="error">{(save.error as Error).message}</Notice>
          </div>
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
              <span className="text-muted-foreground text-xs font-medium">Stage {Number(pkg.id)}</span>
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
                      onChange={() => onElement(element, chosen.length === 0)}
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
  const outOfScope = useRfiSettings(projectId).scope.outOfScope;
  const libElements = useMemo(() => {
    const lib = library.data ? withinScope(library.data, outOfScope).library : null;
    return new Map((lib?.packages ?? []).flatMap((p) => p.elements).map((e) => [e.id, e]));
  }, [library.data, outOfScope]);
  const names = useMemo(() => new Map([...libElements].map(([id, e]) => [id, e.name])), [libElements]);

  // Ticking and unticking questions here edits the RFI; once the clicking pauses it is
  // saved and the changed elements are priced again for real (a plan, no AI call).
  const [draft, setDraft] = useState<Picks | null>(null);
  const [openElement, setOpenElement] = useState<string | null>(null);
  const order = useRef<string[]>([]);
  const saved: Picks = useMemo(() => Object.fromEntries((detail.data?.items ?? []).map((i) => [i.elementId, i.questionIds])), [detail.data]);
  for (const id of Object.keys(saved)) if (!order.current.includes(id)) order.current.push(id);
  const picks = draft ?? saved;
  const same = (a: Picks, b: Picks) =>
    JSON.stringify(Object.entries(a).filter(([, v]) => v.length).map(([k, v]) => [k, [...v].sort()]).sort()) ===
    JSON.stringify(Object.entries(b).filter(([, v]) => v.length).map(([k, v]) => [k, [...v].sort()]).sort());
  const settledDraft = useSettled(draft, 800);
  const reprice = useMutation({
    mutationFn: async (next: Picks) => {
      const d0 = detail.data!;
      const items = order.current.filter((id) => next[id]?.length).map((id) => ({ elementId: id, questionIds: next[id]! }));
      await api.editRfiSet(projectId, setId, { name: d0.name, sheets: d0.sheets, items });
      return { detail: await api.planRfiSet(projectId, setId, { onlyMissing: true }), sent: next };
    },
    onSuccess: ({ detail: fresh, sent }) => {
      refresh(fresh);
      // Ticks made while this was saving stay in the draft and are saved next.
      setDraft((cur) => (cur && same(cur, sent) ? null : cur));
    },
  });
  useEffect(() => {
    if (!settledDraft || reprice.isPending || same(settledDraft, saved)) return;
    if (!Object.values(settledDraft).some((v) => v.length)) return; // an RFI keeps at least one question
    reprice.mutate(settledDraft);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settledDraft, reprice.isPending]);
  const setPick = (elementId: string, ids: string[]) =>
    setDraft((prev) => ({ ...(prev ?? saved), [elementId]: ids.slice(0, QUESTIONS_PER_ELEMENT) }));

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
  const editing = reprice.isPending || (draft !== null && !same(draft, saved));
  const empty = draft !== null && !Object.values(draft).some((v) => v.length);
  const busy = plan.isPending || start.isPending || remove.isPending || editing;

  const elementCount = Object.values(picks).filter((v) => v.length).length;
  const questionTotal = Object.values(picks).reduce((n, v) => n + v.length, 0);

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[94vh] flex-col gap-0 p-0 sm:max-w-5xl">
        <DialogHeader className="border-b px-6 pt-5 pb-4">
          <div className="flex items-start gap-3">
            <span className="bg-primary text-primary-foreground flex size-11 shrink-0 items-center justify-center rounded-xl">
              <MessageCircleQuestionIcon className="size-6" />
            </span>
            <div className="flex flex-col gap-1">
              <DialogTitle className="text-xl">{d?.name ?? "RFI"}</DialogTitle>
              <DialogDescription className="text-sm">
                {active > 0
                  ? "Its reviews are running. Findings appear below as each element finishes."
                  : planned.length || !d?.reviews.length
                    ? "Check the price, tick or untick questions, then press Start. Nothing is sent to the AI until you do."
                    : "Its reviews have finished. Accept the findings you want as RFIs, or price it again to run it once more."}
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <div className="bg-muted/30 flex flex-col gap-4 overflow-y-auto px-6 py-5">
          {detail.isLoading || !d ? (
            <Spinner />
          ) : (
            <>
              <Step n={1} title={<>Sheets to read <span className="text-muted-foreground font-normal">({d.sheets.length})</span></>}>
                <ul className="flex flex-wrap gap-2">
                  {d.sheets.map((n) => (
                    <li key={n} className="sheet-reference bg-muted rounded-md border px-2 py-1 text-xs font-medium">{n}</li>
                  ))}
                </ul>
              </Step>

              <Step n={2} title={<>Questions to check <span className="text-muted-foreground font-normal">({elementCount} element{elementCount === 1 ? "" : "s"})</span></>}
                note={active === 0 ? "Open an element to tick or untick its questions; the price updates by itself." : undefined}>
                {empty && <Notice tone="error">Keep at least one question ticked, or delete the RFI.</Notice>}
                {reprice.error && <Notice tone="error">{(reprice.error as Error).message}</Notice>}
                <ul className="flex flex-col gap-1.5">
                  {order.current.map((elementId) => {
                    const item = { elementId, questionIds: picks[elementId] ?? [] };
                    const element = libElements.get(elementId);
                    const total = element ? allQuestions(element).length : item.questionIds.length;
                    const changed = (saved[elementId] ?? []).join("|") !== item.questionIds.join("|");
                    const run = changed ? undefined : newestPerElement(d.reviews).find((r) => r.library?.element.id === item.elementId);
                    const err = errorOf(item.elementId) ?? (run?.status === "failed" || run?.status === "stale" ? run.error : null);
                    const cost = run?.estimate ? usd(run.estimate.costLowUsd, run.estimate.costHighUsd) : null;
                    const isOpen = openElement === elementId;
                    const name = run?.library?.element.name ?? names.get(item.elementId) ?? item.elementId;
                    const Icon = elementIcon(name, item.elementId);
                    return (
                      <li key={item.elementId}
                        className={cn("rounded-lg border shadow-xs", item.questionIds.length ? "border-primary/40 bg-primary/5" : "bg-card")}>
                        <div className="flex items-center gap-3 px-3 py-2.5">
                          {active === 0 && element && (
                            <AllBox label="" count={item.questionIds.length} total={total}
                              onChange={() => setPick(elementId, item.questionIds.length ? [] : startQuestions(element))} />
                          )}
                          <button type="button" disabled={!element || active > 0}
                            className="flex min-w-0 flex-1 items-center gap-2 text-left disabled:cursor-default"
                            onClick={() => setOpenElement(isOpen ? null : elementId)}>
                            {element && active === 0 && (isOpen ? <ChevronDownIcon className="size-4 shrink-0" /> : <ChevronRightIcon className="size-4 shrink-0" />)}
                            <Icon className="text-primary size-5 shrink-0" aria-hidden />
                            <span className="truncate text-sm font-medium sm:text-base">{name}</span>
                          </button>
                          {run && run.candidates > 0 && <Badge variant="outline">{run.candidates} found</Badge>}
                          {item.questionIds.length > 0 && cost && run?.status === "planned" && (
                            <span className="bg-primary/10 text-primary shrink-0 rounded-full px-3 py-1 text-xs font-semibold">≈ {cost}</span>
                          )}
                          <span className="text-muted-foreground flex w-36 shrink-0 flex-col items-end gap-1 border-l pl-3 text-right text-xs leading-tight">
                            {item.questionIds.length ? `${item.questionIds.length} of ${total} questions` : "left out"}
                            {item.questionIds.length > 0 && (
                              <Badge variant={run ? (run.status === "failed" ? "destructive" : "outline") : "secondary"}>
                                {run ? REVIEW_LABEL[run.status] : editing ? "Pricing…" : "Not priced"}
                              </Badge>
                            )}
                          </span>
                        </div>
                        {isOpen && element && active === 0 && (
                          <div className="border-t px-4 py-3">
                            <QuestionTree projectId={projectId} element={element} selected={item.questionIds}
                              onSelect={(ids) => setPick(elementId, ids)} roomy />
                          </div>
                        )}
                        {run && ACTIVE.includes(run.status) && (
                          <div className="px-3 pb-3">
                            <JobProgress
                              text={run.status === "queued" ? "Waiting for a free slot…" : `${RFI_REVIEW_STAGE_LABELS[run.stage ?? "discovery"]}…`}
                              percent={run.progress}
                              label={`${name} review`}
                            />
                          </div>
                        )}
                        {run?.status === "failed" && !errorOf(item.elementId) ? (
                          <div className="px-3 pb-3"><ProblemNotice detail={run.error} /></div>
                        ) : (
                          err && <p className="text-destructive px-3 pb-3 text-xs">{userMessage(err)}</p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </Step>

              <Step n={3} title={<>Findings {pending.length > 0 && <span className="text-muted-foreground font-normal">({pending.length} to review)</span>}</>}>
                <SetFindings projectId={projectId} setId={setId} onFinished={onFinished} showRuns={false} />
              </Step>
            </>
          )}
        </div>

        {d && (
          <DialogFooter className="flex-col items-stretch gap-2 border-t px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
            <span className="bg-muted/60 text-muted-foreground flex items-center gap-2 rounded-lg px-3 py-2 text-sm" role="status">
              {editing && !empty ? <Spinner /> : <InfoIcon className="text-primary size-4 shrink-0" />}
              {editing && !empty ? (
                "Updating the price for your changes…"
              ) : (
                <span>
                  {elementCount} element{elementCount === 1 ? "" : "s"} · {questionTotal} question{questionTotal === 1 ? "" : "s"} ·{" "}
                  {d.sheets.length} sheet{d.sheets.length === 1 ? "" : "s"}
                  {planned.length > 0 && " · nothing sent to the AI yet"}
                  {aloneCost && ` · read once for all (${aloneCost} if each read alone)`}
                </span>
              )}
            </span>
            <div className="flex gap-2">
              <Button variant="ghost" disabled={busy} onClick={() => remove.mutate()}>
                <Trash2Icon /> Delete RFI
              </Button>
              {active === 0 && (
                <Button variant="outline" disabled={busy} onClick={() => plan.mutate()}>
                  {plan.isPending ? <Spinner /> : <RefreshCwIcon />}
                  {planned.length ? "Price again" : "Price it again"}
                </Button>
              )}
              {planned.length > 0 && (
                <Button disabled={busy} onClick={() => start.mutate()}>
                  {start.isPending ? <Spinner /> : <PlayIcon />}
                  Start {planned.length} review{planned.length === 1 ? "" : "s"}
                  {plannedCost ? ` · est. ${plannedCost}` : ""}
                </Button>
              )}
            </div>
          </DialogFooter>
        )}
        {(plan.error || start.error || remove.error) && (
          <div className="px-6 pb-4">
            <Notice tone="error">{((plan.error ?? start.error ?? remove.error) as Error).message}</Notice>
          </div>
        )}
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
