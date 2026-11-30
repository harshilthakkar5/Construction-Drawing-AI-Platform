import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { DocumentDto } from "@cdip/shared";
import { GitCompareIcon } from "lucide-react";
import { api } from "@/api";
import { openCompare } from "@/compare";
import { Modal, Notice } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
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
  const count = pairs.data?.pairs.length ?? 0;

  async function start() {
    setError(null);
    setOpening(true);
    try {
      await openCompare(() =>
        api.compareDrawingsTicket(projectId, oldId, newId),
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
            Open in Drawing Compare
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
                : count === 0
                  ? "No sheet number appears in both sets. Check that the title block was read for both."
                  : `${count} ${count === 1 ? "sheet is" : "sheets are"} in both sets` +
                    (pairs.data!.newOnly
                      ? `, ${pairs.data!.newOnly} only in the new set`
                      : "") +
                    (pairs.data!.oldOnly
                      ? `, ${pairs.data!.oldOnly} only in the old set`
                      : "") +
                    "."}
        </p>
        {error && <Notice tone="error">{error}</Notice>}
      </div>
    </Modal>
  );
}
