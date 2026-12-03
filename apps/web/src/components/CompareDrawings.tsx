import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { DocumentDto } from "@cdip/shared";
import { GitCompareIcon } from "lucide-react";
import { api, statusOf, type ComparisonDto } from "@/api";
import { openCompare } from "@/compare";
import { Modal, Notice, SheetLink } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAppStore } from "@/store";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

/**
 * Docs tab: pick an OLD and a NEW drawing set and open them in Drawing Compare,
 * paired sheet by sheet on the sheet numbers the title-block read stored.
 */
export function CompareDrawingsButton({
  projectId,
  documents,
}: {
  projectId: string;
  documents: DocumentDto[];
}) {
  const [open, setOpen] = useState(false);
  const usable = documents.filter(
    (d) => d.status === "completed" || d.pages > 0,
  );
  if (usable.length < 2) return null;
  return (
    <>
      <Button
        variant="outline"
        size="sm"
        className="mt-1 text-xs"
        onClick={() => setOpen(true)}
      >
        <GitCompareIcon />
        Compare drawings
      </Button>
      {open && (
        <CompareDialog
          projectId={projectId}
          documents={usable}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

function CompareDialog({
  projectId,
  documents,
  onClose,
}: {
  projectId: string;
  documents: DocumentDto[];
  onClose: () => void;
}) {
  // A newer revision defaults to its older one; otherwise the two most recent uploads.
  const revised = documents.find(
    (d) =>
      d.previousVersionId &&
      documents.some((o) => o.id === d.previousVersionId),
  );
  const [newId, setNewId] = useState(
    revised?.id ?? documents[documents.length - 1]!.id,
  );
  const [oldId, setOldId] = useState(
    revised?.previousVersionId ?? documents[documents.length - 2]!.id,
  );
  const [error, setError] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  const same = oldId === newId;
  const pairs = useQuery({
    queryKey: ["compare-pairs", projectId, oldId, newId],
    queryFn: () => api.comparePairs(projectId, oldId, newId),
    enabled: !same,
  });
  const all = pairs.data?.pairs ?? [];
  // Every sheet in both sets, or only the ones ticked (one sheet = its old and new page).
  const [choose, setChoose] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const chosen = picked.filter((s) => all.some((p) => p.sheet === s)); // drop ticks the new pair of sets lacks
  const count = choose ? chosen.length : all.length;
  const shown = all.filter((p) => p.sheet.toLowerCase().includes(search.trim().toLowerCase()));

  async function start() {
    setError(null);
    setOpening(true);
    try {
      await openCompare(() =>
        api.compareDrawingsTicket(projectId, oldId, newId, choose ? chosen : undefined),
      );
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setOpening(false);
    }
  }

  const picker = (
    label: string,
    value: string,
    onChange: (id: string) => void,
  ) => (
    <div className="grid gap-1.5">
      <Label>{label}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {documents.map((d) => (
            <SelectItem key={d.id} value={d.id}>
              {d.filename}
              {d.revision > 1 ? ` (rev ${d.revision})` : ""}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );

  return (
    <Modal
      title="Compare drawings"
      description="Finds every change between an older and a newer drawing set. Sheets are paired by their sheet number and open in Drawing Compare."
      onClose={onClose}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={same || count === 0 || opening}
            onClick={() => void start()}
          >
            {choose
              ? `Open ${count} ${count === 1 ? "sheet" : "sheets"} in Drawing Compare`
              : "Open in Drawing Compare"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4">
        {picker("Old set", oldId, setOldId)}
        {picker("New set", newId, setNewId)}
        <p className="text-muted-foreground text-sm" role="status">
          {same
            ? "Choose two different sets."
            : pairs.isPending
              ? "Matching sheet numbers..."
              : pairs.isError
                ? "The sheets could not be matched."
                : all.length === 0
                  ? "No sheet number appears in both sets. Check that the title block was read for both."
                  : `${all.length} ${all.length === 1 ? "sheet is" : "sheets are"} in both sets` +
                    (pairs.data!.newOnly
                      ? `, ${pairs.data!.newOnly} only in the new set`
                      : "") +
                    (pairs.data!.oldOnly
                      ? `, ${pairs.data!.oldOnly} only in the old set`
                      : "") +
                    "."}
        </p>
        {!same && all.length > 0 && (
          <div className="grid gap-2">
            <ToggleGroup
              type="single"
              variant="outline"
              size="sm"
              className="w-full"
              value={choose ? "choose" : "all"}
              onValueChange={(v) => v && setChoose(v === "choose")}
            >
              <ToggleGroupItem value="all" className="flex-1 text-xs">
                All {all.length} {all.length === 1 ? "sheet" : "sheets"}
              </ToggleGroupItem>
              <ToggleGroupItem value="choose" className="flex-1 text-xs">
                Choose sheets
              </ToggleGroupItem>
            </ToggleGroup>
            {choose && (
              <>
                <Input
                  placeholder="Search sheet number, e.g. S101"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  aria-label="Search sheets"
                />
                <ul className="max-h-60 divide-y overflow-y-auto rounded-md border">
                  {shown.map((p) => (
                    <li key={p.sheet}>
                      <label className="hover:bg-muted/50 flex cursor-pointer items-center gap-2 px-3 py-1.5 text-sm">
                        <Checkbox
                          checked={picked.includes(p.sheet)}
                          onCheckedChange={(v) =>
                            setPicked((now) => (v === true ? [...now, p.sheet] : now.filter((s) => s !== p.sheet)))
                          }
                        />
                        <span className="sheet-reference">{p.sheet}</span>
                        <span className="text-muted-foreground ml-auto text-xs">
                          page {p.oldPage} → page {p.newPage}
                        </span>
                      </label>
                    </li>
                  ))}
                  {shown.length === 0 && <li className="text-muted-foreground px-3 py-2 text-xs">No sheet matches.</li>}
                </ul>
                <p className="text-muted-foreground text-xs">
                  {chosen.length === 0
                    ? "Tick the sheets to compare. One sheet compares its page in each set."
                    : `${chosen.length} chosen.`}
                </p>
              </>
            )}
          </div>
        )}
        {error && <Notice tone="error">{error}</Notice>}
      </div>
    </Modal>
  );
}

/**
 * Docs tab: the comparisons made from this project's sets (read from Drawing Compare), each one
 * reopened in Drawing Compare or expanded to its changes. A change opens its spot on the drawing
 * here, and an APPROVED change can become a draft RFI.
 */
export function ComparisonsList({ projectId }: { projectId: string }) {
  const list = useQuery({
    queryKey: ["comparisons", projectId],
    queryFn: () => api.comparisons(projectId),
    retry: false,
  });
  const [openId, setOpenId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (list.isError) {
    return statusOf(list.error) === 503 ? (
      <p className="text-muted-foreground px-4 py-3 text-xs">
        Drawing Compare isn't running, so this project's comparisons can't be listed.
      </p>
    ) : null;
  }
  const rows = list.data?.comparisons ?? [];
  if (rows.length === 0) return null;

  async function reopen(c: ComparisonDto) {
    setError(null);
    try {
      await openCompare(() => api.compareDrawingsTicket(projectId, c.oldDocumentId, c.newDocumentId, c.sheetNames));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="border-t px-4 py-3">
      <h3 className="mb-2 text-sm font-semibold">Drawing comparisons</h3>
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="divide-y rounded-md border">
        {rows.map((c) => (
          <li key={c.id} className="px-3 py-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <GitCompareIcon className="text-muted-foreground size-4 shrink-0" aria-hidden />
              <span className="min-w-0 flex-1 truncate font-medium" title={c.name}>
                {c.old ?? "Old set"} → {c.new ?? "New set"}
              </span>
              <Button variant="outline" size="sm" className="h-7 text-xs" onClick={() => void reopen(c)}>
                Open
              </Button>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 text-xs"
                aria-expanded={openId === c.id}
                onClick={() => setOpenId(openId === c.id ? null : c.id)}
              >
                {openId === c.id ? "Hide changes" : "Changes"}
              </Button>
            </div>
            <p className="text-muted-foreground mt-1 text-xs">
              {c.sheets} {c.sheets === 1 ? "sheet" : "sheets"}
              {/* A comparison of a few chosen sheets names them; rows of one pair of sets otherwise read alike. */}
              {c.sheetNames && c.sheets <= 3 && <span className="sheet-reference"> ({c.sheetNames.join(", ")})</span>} · {c.compared} compared · {c.changes}{" "}
              {c.changes === 1 ? "change" : "changes"} ({c.approved} approved, {c.denied} denied)
            </p>
            {openId === c.id && <ComparisonChanges projectId={projectId} comparison={c} />}
          </li>
        ))}
      </ul>
    </div>
  );
}

const VERDICT: Record<string, { label: string; variant: "success" | "destructive" | "outline" }> = {
  approved: { label: "Approved", variant: "success" },
  denied: { label: "Denied", variant: "destructive" },
  review: { label: "To review", variant: "outline" },
};

function ComparisonChanges({ projectId, comparison }: { projectId: string; comparison: ComparisonDto }) {
  const queryClient = useQueryClient();
  const requestJump = useAppStore((s) => s.requestJump);
  const changes = useQuery({
    queryKey: ["comparison-changes", projectId, comparison.id],
    queryFn: () => api.comparisonChanges(projectId, comparison.id),
    retry: false,
  });
  const [made, setMade] = useState<string | null>(null);
  const makeRfi = useMutation({
    mutationFn: (v: { sheetKey: string; changeId: string }) =>
      api.rfiFromChange(projectId, comparison.id, v.sheetKey, v.changeId),
    onSuccess: (rfi) => {
      setMade(`RFI ${String(rfi.number).padStart(3, "0")} was made as a draft. Find it in the RFIs tab.`);
      void queryClient.invalidateQueries({ queryKey: ["comparison-changes", projectId, comparison.id] });
      void queryClient.invalidateQueries({ queryKey: ["rfis", projectId] });
    },
  });

  if (changes.isPending) return <p className="text-muted-foreground mt-2 text-xs">Reading the changes…</p>;
  if (changes.isError) return <Notice tone="error">{changes.error.message}</Notice>;
  return (
    <div className="mt-2 grid gap-2">
      {made && <Notice tone="ok">{made}</Notice>}
      {makeRfi.isError && <Notice tone="error">{makeRfi.error.message}</Notice>}
      {changes.data.sheetChanges.map((s) => (
        <div key={s.key} className="bg-muted/40 rounded-md p-2">
          <div className="mb-1 flex items-center gap-2">
            <SheetLink
              sheet={s.sheet}
              page={s.combinedPageNumber}
              onOpen={() => requestJump(s.combinedPageNumber)}
            />
            {!s.compared && (
              <span className="text-muted-foreground text-xs">Not compared yet. Compare it in Drawing Compare.</span>
            )}
            {s.compared && s.changes.length === 0 && (
              <span className="text-muted-foreground text-xs">No changes found.</span>
            )}
          </div>
          {s.changes.length > 0 && (
            <ul className="grid gap-1">
              {s.changes.map((c) => {
                const verdict = VERDICT[c.verdict ?? "review"]!;
                return (
                  <li key={c.id} className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="sheet-reference font-medium">{c.id}</span>
                    <span className="text-muted-foreground">{c.type || "Change"}</span>
                    {(c.oldText || c.newText) && (
                      <span>
                        {c.oldText || "—"} → {c.newText || "—"}
                      </span>
                    )}
                    <Badge variant={verdict.variant}>{verdict.label}</Badge>
                    <span className="ml-auto flex items-center gap-1">
                      <Button
                        variant="link"
                        className="h-auto p-0 text-xs"
                        disabled={s.combinedPageNumber === null}
                        title="Open this change on the drawing"
                        onClick={() => requestJump(s.combinedPageNumber, c.bbox)}
                      >
                        Show
                      </Button>
                      {c.rfiNumber !== null ? (
                        <span className="text-muted-foreground">RFI {String(c.rfiNumber).padStart(3, "0")}</span>
                      ) : (
                        c.verdict === "approved" && (
                          <Button
                            variant="link"
                            className="h-auto p-0 text-xs"
                            disabled={makeRfi.isPending}
                            onClick={() => makeRfi.mutate({ sheetKey: s.key, changeId: c.id })}
                          >
                            Create RFI
                          </Button>
                        )
                      )}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      ))}
    </div>
  );
}
