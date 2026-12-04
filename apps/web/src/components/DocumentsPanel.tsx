import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  DOCUMENT_STAGES,
  documentPercent,
  documentStageText,
  type DocumentDto,
  type DocumentStatus,
} from "@cdip/shared";
import { FileTextIcon, UploadIcon } from "lucide-react";
import { api } from "@/api";
import { CompareDrawingsButton, ComparisonsList } from "@/components/CompareDrawings";
import { useProcessingQueue } from "@/components/Processing";
import { ConfirmDialog, JobProgress, ProblemNotice, Spinner } from "@/components/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Checkbox } from "@/components/ui/checkbox";
import { STATUS_COLORS } from "@/charts/palette";
import { uploadPdf } from "@/upload";

/** Dot colours come from the same tokens as the dashboard's status donut. */
const statusDot: Record<DocumentStatus, string> = {
  uploaded: STATUS_COLORS.uploaded!,
  processing: STATUS_COLORS.processing!,
  completed: STATUS_COLORS.completed!,
  failed: STATUS_COLORS.failed!,
};

/** FR-9: per-document status, polled while anything is still in flight.
 * FR-4: "New revision" replaces a document; superseded revisions are listed
 * greyed-out for history but leave the combined set. */
export function DocumentsPanel({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const [uploads, setUploads] = useState<Record<string, number | "error">>({});
  // When set, the next chosen file uploads as a new revision of this document.
  const [replaceTarget, setReplaceTarget] = useState<string | undefined>(
    undefined,
  );
  const [deleting, setDeleting] = useState<DocumentDto | null>(null);
  const queue = useProcessingQueue(projectId);

  function refreshProject() {
    for (const key of ["documents", "manifest", "portions"]) {
      void queryClient.invalidateQueries({ queryKey: [key, projectId] });
    }
  }

  const remove = useMutation({
    mutationFn: (documentId: string) => api.deleteDocument(projectId, documentId),
    onSuccess: () => {
      setDeleting(null);
      refreshProject();
    },
  });

  // Retrying is only offered on a failed document (see below), and the button
  // reports its own progress rather than firing silently.
  const retry = useMutation({
    mutationFn: (documentId: string) => api.reprocessDocument(projectId, documentId),
    onSuccess: refreshProject,
  });

  // A historical RFI is the answer key for an RFI review, never its input.
  // Uploads that look like one are excluded automatically; this is the
  // person's override either way.
  const rfiAnalysis = useMutation({
    mutationFn: ({ documentId, include }: { documentId: string; include: boolean }) =>
      api.setDocumentRfiAnalysis(projectId, documentId, include),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["documents", projectId] }),
  });

  const documents = useQuery({
    queryKey: ["documents", projectId],
    queryFn: () => api.listDocuments(projectId),
    refetchInterval: (query) =>
      query.state.data?.some(
        (d) => d.status === "uploaded" || d.status === "processing",
      ) || waitingRevisions(query.state.data).length
        ? 2000
        : false,
  });
  const docs = documents.data ?? [];
  const live = new Set(docs.filter((d) => !d.supersededAt).map((d) => d.id));
  const replacedBy = new Set(docs.map((d) => d.previousVersionId).filter(Boolean));
  // The viewer swaps sets when a waiting revision retires the older one.
  const waitingKey = waitingRevisions(docs).join();
  const lastWaiting = useRef(waitingKey);
  useEffect(() => {
    if (lastWaiting.current && lastWaiting.current !== waitingKey) refreshProject();
    lastWaiting.current = waitingKey;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waitingKey]);

  async function onFiles(files: FileList | null, replacesDocumentId?: string) {
    if (!files) return;
    for (const file of Array.from(files)) {
      setUploads((u) => ({ ...u, [file.name]: 0 }));
      try {
        await uploadPdf(
          projectId,
          file,
          (fraction) => setUploads((u) => ({ ...u, [file.name]: fraction })),
          replacesDocumentId,
        );
        setUploads((u) => {
          const { [file.name]: _done, ...rest } = u;
          return rest;
        });
      } catch (err) {
        console.error(err);
        setUploads((u) => ({ ...u, [file.name]: "error" }));
      }
      queryClient.invalidateQueries({ queryKey: ["documents", projectId] });
      queryClient.invalidateQueries({ queryKey: ["manifest", projectId] });
      queryClient.invalidateQueries({ queryKey: ["portions", projectId] });
    }
  }

  return (
    <section>
      <div className="flex items-center justify-between gap-3 px-4">
        <h3 className="text-sm font-semibold">Documents</h3>
        <div className="flex items-center gap-2">
          <CompareDrawingsButton projectId={projectId} documents={documents.data ?? []} />
          <Button
            variant="outline"
            size="sm"
            className="text-xs mt-1"
            onClick={() => {
              setReplaceTarget(undefined);
              fileInput.current?.click();
            }}
          >
            <UploadIcon />
            Upload PDFs
          </Button>
        </div>
      </div>
      <div className="px-4 pt-1 pb-3">
        <input
          ref={fileInput}
          type="file"
          accept="application/pdf"
          multiple
          hidden
          onChange={(e) => {
            void onFiles(e.target.files, replaceTarget);
            e.target.value = "";
            setReplaceTarget(undefined);
          }}
        />
        {Object.entries(uploads).map(([name, progress]) => (
          <div key={name} className="mt-2 text-xs">
            <div className="truncate text-muted-foreground">{name}</div>
            {progress === "error" ? (
              <div className="text-destructive">
                upload failed: select the file again to resume
              </div>
            ) : (
              <Progress className="mt-1 h-1.5" value={Math.round(progress * 100)} />
            )}
          </div>
        ))}
      </div>

      <ul className="divide-y border-t">
        {documents.data?.map((doc) => {
          // A revision waits for its sheets to be sorted before it replaces the older
          // version; until then the older one stays in the viewer, chat and search.
          const replacing = !!doc.previousVersionId && live.has(doc.previousVersionId);
          return (
          <li
            key={doc.id}
            className={`px-4 py-3 text-sm ${doc.supersededAt ? "opacity-50" : ""}`}
          >
            <div className="flex items-center gap-2">
              <FileTextIcon className="text-muted-foreground size-4 shrink-0" aria-hidden />
              <span className="truncate font-medium" title={doc.filename}>
                {doc.filename}
              </span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              {doc.status === "completed" && !doc.supersededAt && queue.waitingIn(doc.id) > 0 ? (
                // Quick pass done, full reading not started: the worker reads one PDF at a time.
                <Badge
                  variant="outline"
                  className="gap-1.5 font-normal"
                  title={`${queue.waitingIn(doc.id)} pages wait their turn. The worker reads one PDF at a time.`}
                >
                  <span className="size-1.5 rounded-full" style={{ background: statusDot.uploaded }} aria-hidden />
                  Waiting to process
                </Badge>
              ) : (
                <Badge variant="outline" className="gap-1.5 font-normal">
                  <span
                    className="size-1.5 rounded-full"
                    style={{ background: statusDot[doc.status] }}
                    aria-hidden
                  />
                  {doc.status.charAt(0).toUpperCase() + doc.status.slice(1)}
                </Badge>
              )}
              {doc.revision > 1 && <Badge variant="secondary">rev {doc.revision}</Badge>}
              {doc.supersededAt ? (
                <span className="text-xs text-muted-foreground">superseded</span>
              ) : (
                <>
                  {doc.pages > 0 && (
                    <span className="text-xs text-muted-foreground">
                      {doc.pages} pages
                    </span>
                  )}
                  {replacing && (
                    <span
                      className="text-xs text-muted-foreground"
                      title="The older version stays in the viewer, chat and search until this one's sheets are sorted and processed."
                    >
                      replacing the older version
                    </span>
                  )}
                  {doc.status === "completed" && !replacedBy.has(doc.id) && (
                    <Button
                      variant="link"
                      className="ml-auto h-auto p-0 text-xs"
                      title="Upload a newer revision of this drawing set (FR-4)"
                      onClick={() => {
                        setReplaceTarget(doc.id);
                        fileInput.current?.click();
                      }}
                    >
                      New revision
                    </Button>
                  )}
                  {/* While a document is uploading or processing there is
                      nothing to retry — the worker is mid-run and a second job
                      would only race it. Show progress instead; Retry appears
                      only once the pipeline has actually given up. */}
                  <label
                    className="text-muted-foreground inline-flex items-center gap-1 text-xs"
                    title={
                      doc.includeInRfiAnalysis
                        ? "Used as evidence by RFI reviews. Untick for an RFI or other reference document."
                        : (doc.rfiExclusionReason ?? "Kept out of RFI review input")
                    }
                  >
                    <Checkbox
                      checked={doc.includeInRfiAnalysis}
                      disabled={rfiAnalysis.isPending}
                      onCheckedChange={(v) => rfiAnalysis.mutate({ documentId: doc.id, include: v === true })}
                      aria-label={`Use ${doc.filename} in RFI reviews`}
                    />
                    RFI review input
                  </label>
                  {(doc.status === "failed" || isFrozen(doc)) && (
                    <Button
                      variant="link"
                      className="ml-auto h-auto gap-1.5 p-0 text-xs"
                      title="Re-run processing. Finished pages are skipped, so it resumes where it stopped."
                      disabled={retry.isPending}
                      onClick={() => retry.mutate(doc.id)}
                    >
                      {retry.isPending && <Spinner />}
                      {retry.isPending ? "Retrying…" : "Retry"}
                    </Button>
                  )}
                  {(doc.status === "failed" || isFrozen(doc)) && (
                    <Button
                      variant="link"
                      className="text-destructive h-auto p-0 text-xs"
                      title="Delete this document everywhere (database, storage, search index)"
                      onClick={() => {
                        remove.reset();
                        setDeleting(doc);
                      }}
                    >
                      Delete
                    </Button>
                  )}
                </>
              )}
            </div>
            {!doc.supersededAt && <ProcessingStatus doc={doc} />}
            {!doc.supersededAt && !doc.includeInRfiAnalysis && (
              <p className="text-muted-foreground mt-1 text-xs">
                Not used by RFI reviews: {doc.rfiExclusionReason ?? "excluded"}
              </p>
            )}
          </li>
          );
        })}
        {documents.data?.length === 0 && (
          <li className="text-muted-foreground px-4 py-3 text-sm">No documents yet.</li>
        )}
      </ul>
      <ComparisonsList projectId={projectId} />

      {retry.isError && (
        <p className="text-destructive px-4 py-2 text-xs">
          {(retry.error as Error).message}
        </p>
      )}

      {deleting && (
        <ConfirmDialog
          title={`Delete "${deleting.filename}"?`}
          tone="danger"
          confirmLabel="Delete document"
          busyLabel="Deleting…"
          busy={remove.isPending}
          error={remove.isError ? remove.error : undefined}
          onCancel={() => setDeleting(null)}
          onConfirm={() => remove.mutate(deleting.id)}
          message={
            <>
              <p>
                This removes the PDF from storage along with its pages, chunks and
                search index. It cannot be undone.
              </p>
              <p className="mt-2 text-xs text-muted-foreground">
                Other documents in this project are renumbered afterwards.
              </p>
            </>
          }
        />
      )}
    </section>
  );
}

/** No progress written for this long while "processing" means the worker
 * probably stopped (restarted, crashed, or out of memory). */
const FROZEN_MS = 10 * 60_000;

function lastUpdate(doc: DocumentDto): number | null {
  const at = doc.progress?.at ?? doc.problem?.at;
  return at ? Date.parse(at) : null;
}

/** Processing, but silent for long enough that Retry should be offered. */
function isFrozen(doc: DocumentDto): boolean {
  const at = lastUpdate(doc);
  return doc.status === "processing" && !doc.problem?.retrying && at !== null && Date.now() - at > FROZEN_MS;
}

/** FR-9 in words: what is happening to this PDF now, or why it stopped. */
function ProcessingStatus({ doc }: { doc: DocumentDto }) {
  const problem = doc.problem;
  const stopped = doc.progress ? DOCUMENT_STAGES[doc.progress.stage]?.label : undefined;

  if (doc.status === "failed") {
    return (
      <div className="mt-2">
        <ProblemNotice
          kind={problem?.kind ?? "unknown"}
          detail={problem?.detail}
          extra={stopped && ` Stopped at the step: ${stopped}.`}
        />
      </div>
    );
  }
  if (doc.status !== "uploaded" && doc.status !== "processing") return null;

  const frozen = isFrozen(doc);
  return (
    <div className="mt-2 space-y-1.5">
      {problem?.retrying && (
        <ProblemNotice
          kind={problem.kind}
          detail={problem.detail}
          retrying={`Trying again automatically${
            problem.attempt && problem.attempts ? ` (attempt ${problem.attempt + 1} of ${problem.attempts})` : ""
          }.`}
          extra={
            (doc.progress?.done ?? 0) > 0 && (
              <p className="text-muted-foreground mt-0.5">Pages already read are kept.</p>
            )
          }
        />
      )}
      <JobProgress
        text={doc.status === "uploaded" && !doc.progress ? "Waiting for a free processing slot…" : documentStageText(doc.progress)}
        percent={documentPercent(doc.progress)}
        label={`${doc.filename} processing`}
        stalled={frozen}
      />
      {frozen && (
        <p className="border-warning/40 bg-warning/10 rounded-md border p-2 text-xs">
          No progress for over 10 minutes. The processing server may have stopped; press Retry to
          continue from where it left off.
        </p>
      )}
    </div>
  );
}

/** Revisions whose older version is still live (they wait for their sheets to be sorted). */
export function waitingRevisions(docs: DocumentDto[] | undefined): string[] {
  const live = new Set((docs ?? []).filter((d) => !d.supersededAt).map((d) => d.id));
  return (docs ?? []).filter((d) => d.previousVersionId && live.has(d.previousVersionId)).map((d) => d.id);
}
