import type {
  BBox,
  DismissChoice,
  DismissalRuleDto,
  AuthResponseDto,
  ChatHistoryWindow,
  ChatMessageDto,
  ChatResponseDto,
  ChatSessionDto,
  ChunkLocationDto,
  DashboardDto,
  DocumentDto,
  InitiateUploadResponse,
  ManifestEntryDto,
  PortionDto,
  ProcessingStateDto,
  ProjectDto,
  RegionBox,
  RegionPreviewDto,
  RfiCandidateDto,
  RfiCandidateStatus,
  RfiSetDetailDto,
  RfiSetDto,
  RfiSetItem,
  RfiConfidence,
  RfiDto,
  RfiFullScanAvailability,
  RfiFullScanDto,
  RfiPriority,
  RfiPackageDto,
  RfiPackageItemRef,
  RfiReviewCheckId,
  RfiReviewCheckMode,
  RfiReviewComparisonDto,
  RfiReviewDepth,
  RfiReviewEstimateDto,
  RfiReviewModelOptionDto,
  RfiReviewProvider,
  RfiReviewRunDto,
  RfiReviewTarget,
  RfiReviewThinking,
  RfiScanDisciplineDto,
  RfiScanDto,
  RfiScanScopeDto,
  RfiStatus,
  RfiUsageTotalsDto,
  SheetRegionDto,
  SummaryDto,
  SummaryDetail,
  SummaryEstimateDto,
  SummaryStatusDto,
  SupportTicketDto,
  UserDto,
  RfiProjectSettings,
  RfiLibraryDto,
} from "@cdip/shared";
import { userMessage } from "@cdip/shared";

export const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:4000";

const TOKEN_KEY = "cdip-token";

export const authToken = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

/** Thrown on 401 so the app can drop back to the login screen. */
export class UnauthorizedError extends Error {}

/** A failed request: `message` is plain words for the person, `status` is
 * what code branches on (0 when the server could not be reached). */
export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

/** The HTTP status of a failed request, or 0. */
export const statusOf = (err: unknown): number => (err instanceof ApiError ? err.status : 0);

/**
 * Endpoints where a 401 means "those credentials are wrong", NOT "your session
 * ended". Treating them the same told someone who mistyped their password that
 * their session had expired, and cleared the token of whoever was already
 * signed in in another tab.
 */
const CREDENTIAL_PATHS = [
  "/auth/login",
  "/auth/register",
  "/auth/forgot-password",
  "/auth/reset-password",
];

export interface RfiReviewPlanRequest {
  target: RfiReviewTarget;
  checkMode: RfiReviewCheckMode;
  checkIds: RfiReviewCheckId[];
  depth: RfiReviewDepth;
  thinking: RfiReviewThinking;
  provider?: RfiReviewProvider;
  model?: string;
  maxInputTokens?: number;
  maxThinkingTokens?: number | null;
  useBatch?: boolean;
  excludePageIds: string[];
  /** "By element": the library element and the questions chosen from it. */
  library?: { elementId: string; questionIds: string[] };
}

export interface RfiFullScanList {
  availability: RfiFullScanAvailability;
  models: Pick<RfiReviewOptions, "default" | "options">;
  /** The latest plan's price per `provider|model`, batch and direct. */
  prices: Record<string, { batch: { low: number; high: number } | null; direct: { low: number; high: number } | null }>;
  scans: RfiFullScanDto[];
}

export interface RfiFullScanStart {
  provider?: RfiReviewProvider;
  model?: string;
  useBatch: boolean;
  budgetUsd?: number;
  maxTotalTokens?: number;
}

export interface RfiReviewOptions {
  catalogueVersion: string;
  inputLimits: { min: number; max: number; default: number };
  thinkingLimits: { min: number; max: number };
  default: { provider: RfiReviewProvider; model: string };
  options: RfiReviewModelOptionDto[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = authToken.get();
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: {
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init?.headers,
      },
    });
  } catch (err) {
    // The browser's own wording ("Failed to fetch") becomes "lost its connection".
    throw new ApiError(userMessage(String(err)), 0);
  }
  if (res.status === 401 && !CREDENTIAL_PATHS.some((p) => path.startsWith(p))) {
    authToken.clear();
    throw new UnauthorizedError("session expired, sign in again");
  }
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    // Only plain words reach the screen: the API's own sentence when it reads
    // like one, otherwise the kind of problem (userMessage). The method, path,
    // status and any setup hint are for the server log, not the person.
    let detail = body;
    try {
      detail = (JSON.parse(body) as { error?: string }).error ?? "";
    } catch {
      // not JSON: a proxy's page or a crash, never shown as it is
      detail = "";
    }
    console.warn(`${init?.method ?? "GET"} ${path} → ${res.status}`, body);
    throw new ApiError(userMessage(res.status >= 500 && !detail ? "internal error" : detail), res.status);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Media <img> elements can't send Authorization headers; these GET endpoints
 * accept the session token as a query parameter and redirect to a presigned
 * URL (presigned-URL-only media access). */
const withToken = (url: string) => {
  const token = authToken.get();
  return token ? `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(token)}` : url;
};

export interface ComparisonDto {
  id: string;
  name: string;
  oldDocumentId: string;
  newDocumentId: string;
  old: string | null;
  new: string | null;
  sheets: number;
  /** Its sheet numbers: reopening asks for exactly these, so a one-sheet comparison is not rebuilt whole. */
  sheetNames?: string[];
  compared: number;
  changes: number;
  approved: number;
  denied: number;
}

export interface ComparisonChangeDto {
  id: string;
  type: string;
  oldText: string;
  newText: string;
  verdict: "approved" | "denied" | null;
  bbox: BBox | null;
  rfiNumber: number | null;
}

export interface ComparisonSheetDto {
  key: string;
  sheet: string;
  compared: boolean;
  combinedPageNumber: number | null;
  changes: ComparisonChangeDto[];
}

export interface RfiSetEstimate {
  model: string;
  depth: string;
  elements: {
    elementId: string;
    questions: number;
    /** Including the element at all: its review reads the sheets. */
    baseUsd: number | null;
    /** What one more ticked question adds. */
    perQuestionUsd: number | null;
    costLowUsd: number | null;
    costHighUsd: number | null;
  }[];
  costLowUsd: number | null;
  costHighUsd: number | null;
}

export const api = {
  register: (body: {
    email: string;
    password: string;
    firstName: string;
    lastName?: string;
    company?: string;
  }) => request<AuthResponseDto>("/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: { email: string; password: string }) =>
    request<AuthResponseDto>("/auth/login", { method: "POST", body: JSON.stringify(body) }),
  logout: () => request<void>("/auth/logout", { method: "POST", body: JSON.stringify({}) }),

  /** Ask for a reset link. Always succeeds — the API never reveals whether the
   * address is registered, so the UI must not either. */
  forgotPassword: (email: string) =>
    request<{ sent: boolean; message: string }>("/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),

  /** Is a reset link still good? Checked before showing the form. */
  checkResetToken: (token: string) =>
    request<{ valid: boolean }>("/auth/reset-password/check", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),

  /** Redeem a reset link; signs the user straight in. */
  resetPassword: (token: string, password: string) =>
    request<AuthResponseDto>("/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ token, password }),
    }),
  me: () => request<UserDto>("/auth/me"),
  /** One-time pass that signs this user in to Drawing Compare. */
  compareTicket: () =>
    request<{ ticket: string }>("/auth/compare-ticket", { method: "POST", body: JSON.stringify({}) }),
  /** Account page: update the signed-in user's own profile. */
  updateProfile: (body: {
    firstName?: string;
    lastName?: string;
    company?: string | null;
    email?: string;
  }) => request<UserDto>("/auth/me", { method: "PATCH", body: JSON.stringify(body) }),
  changePassword: (body: { currentPassword: string; newPassword: string }) =>
    request<void>("/auth/password", { method: "POST", body: JSON.stringify(body) }),

  /** Everything the dashboard shows, in one call. `days` sets the activity
   * window the API aggregates (7 / 14 / 30 / 90). */
  dashboard: (days?: number) =>
    request<DashboardDto>(`/dashboard${days ? `?days=${days}` : ""}`),

  submitSupport: (body: { name: string; email: string; subject: string; message: string }) =>
    request<{ id: string; createdAt: string }>("/support", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listSupportTickets: () => request<SupportTicketDto[]>("/support"),

  listProjects: () => request<ProjectDto[]>("/projects"),
  createProject: (body: { name: string; description?: string; roles?: string[] }) =>
    request<ProjectDto>("/projects", { method: "POST", body: JSON.stringify(body) }),
  updateProject: (
    id: string,
    body: {
      name?: string;
      description?: string | null;
      roles?: string[];
      rfiAutoScanUsd?: number | null;
      rfiSettings?: RfiProjectSettings | null;
    },
  ) =>
    request<ProjectDto>(`/projects/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: "DELETE" }),

  listDocuments: (projectId: string) =>
    request<DocumentDto[]>(`/projects/${projectId}/documents`),
  initiateUpload: (
    projectId: string,
    body: { filename: string; size: number; replacesDocumentId?: string },
  ) =>
    request<InitiateUploadResponse & { partCount: number }>(`/projects/${projectId}/documents`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  partUrls: (projectId: string, documentId: string, uploadId: string, partNumbers: number[]) =>
    request<{ urls: Record<number, string> }>(
      `/projects/${projectId}/documents/${documentId}/upload/${encodeURIComponent(uploadId)}/part-urls`,
      { method: "POST", body: JSON.stringify({ partNumbers }) },
    ),
  uploadedParts: (projectId: string, documentId: string, uploadId: string) =>
    request<{ parts: { partNumber: number; size: number }[] }>(
      `/projects/${projectId}/documents/${documentId}/upload/${encodeURIComponent(uploadId)}/parts`,
    ),
  completeUpload: (projectId: string, documentId: string, uploadId: string) =>
    request<{ documentId: string }>(
      `/projects/${projectId}/documents/${documentId}/upload/${encodeURIComponent(uploadId)}/complete`,
      { method: "POST", body: JSON.stringify({}) },
    ),
  abortUpload: (projectId: string, documentId: string, uploadId: string) =>
    request<void>(
      `/projects/${projectId}/documents/${documentId}/upload/${encodeURIComponent(uploadId)}/abort`,
      { method: "POST", body: JSON.stringify({}) },
    ),

  /** Re-run processing for a stuck/failed document (resumes where it stopped). */
  reprocessDocument: (projectId: string, documentId: string) =>
    request<{ documentId: string; status: string }>(
      `/projects/${projectId}/documents/${documentId}/reprocess`,
      { method: "POST", body: JSON.stringify({}) },
    ),
  /** "Compare drawings": the sheets two sets share, by sheet number. */
  comparePairs: (projectId: string, oldDocumentId: string, newDocumentId: string) =>
    request<{ pairs: { sheet: string; oldPage: number; newPage: number }[]; oldOnly: number; newOnly: number }>(
      `/projects/${projectId}/documents/compare-pairs?${new URLSearchParams({ oldDocumentId, newDocumentId })}`,
    ),
  /** A Drawing Compare ticket that signs in and opens those sheets. */
  compareDrawingsTicket: (projectId: string, oldDocumentId: string, newDocumentId: string, sheets?: string[]) =>
    request<{ ticket: string; sheets: number }>(`/projects/${projectId}/documents/compare-ticket`, {
      method: "POST",
      body: JSON.stringify({ oldDocumentId, newDocumentId, sheets }),
    }),
  /** Drawing comparisons of this project, read from Drawing Compare (503 when it is not running). */
  comparisons: (projectId: string) =>
    request<{ comparisons: ComparisonDto[] }>(`/projects/${projectId}/comparisons`),
  comparisonChanges: (projectId: string, comparisonId: string) =>
    request<ComparisonDto & { sheetChanges: ComparisonSheetDto[] }>(
      `/projects/${projectId}/comparisons/${encodeURIComponent(comparisonId)}/changes`,
    ),
  /** A draft RFI from an APPROVED change. */
  rfiFromChange: (projectId: string, comparisonId: string, sheetKey: string, changeId: string) =>
    request<RfiDto>(`/projects/${projectId}/comparisons/${encodeURIComponent(comparisonId)}/rfi`, {
      method: "POST",
      body: JSON.stringify({ sheetKey, changeId }),
    }),
  /** Delete a document everywhere (DB, storage, vectors). */
  deleteDocument: (projectId: string, documentId: string) =>
    request<void>(`/projects/${projectId}/documents/${documentId}`, { method: "DELETE" }),

  // --- Title-block region: one box per project, applied to every page ---

  /** null when the user hasn't drawn a box yet (the API answers 404). */
  getRegion: async (projectId: string) => {
    try {
      return await request<SheetRegionDto>(`/projects/${projectId}/region`);
    } catch (err) {
      if (statusOf(err) === 404) return null;
      throw err;
    }
  },

  /** Save the box and kick off a whole-project re-scrape. */
  saveRegion: (
    projectId: string,
    body: RegionBox & { sampleDocumentId?: string; samplePageNumber?: number },
  ) =>
    request<SheetRegionDto & { jobId: string }>(`/projects/${projectId}/region`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  /** Re-run the scrape without moving the box. */
  rescrapeRegion: (projectId: string) =>
    request<SheetRegionDto & { jobId: string }>(`/projects/${projectId}/region/rescrape`, {
      method: "POST",
    }),

  /** Stop a running or queued read ("Re-read sheets"). */
  stopRescrape: (projectId: string) =>
    request<SheetRegionDto>(`/projects/${projectId}/region/rescrape/stop`, { method: "POST" }),

  deleteRegion: (projectId: string) =>
    request<void>(`/projects/${projectId}/region`, { method: "DELETE" }),

  /** Dry run on a few sample pages; returns the job id to poll. */
  previewRegion: (projectId: string, body: RegionBox & { sampleSize?: number }) =>
    request<{ jobId: string }>(`/projects/${projectId}/region/preview`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /** null while the job is still running; throws if the job failed, so the
   * caller shows the error instead of polling forever. */
  regionPreview: async (projectId: string, jobId: string) => {
    const result = await request<
      RegionPreviewDto | { status: "pending" } | { status: "failed"; error: string }
    >(`/projects/${projectId}/region/preview/${jobId}`);
    if ("status" in result) {
      if (result.status === "failed") throw new Error(userMessage(result.error));
      return null;
    }
    return result;
  },

  listPortions: (projectId: string) => request<PortionDto[]>(`/projects/${projectId}/portions`),

  /** What will this discipline's summary cost at this size? Backs the confirm dialog. */
  summaryEstimate: (projectId: string, portionId: string, detail?: SummaryDetail) =>
    request<SummaryEstimateDto>(
      `/projects/${projectId}/portions/${portionId}/summarize/estimate${
        detail ? `?detail=${detail}` : ""
      }`,
    ),

  /** What will the project rollup cost at this size? */
  projectSummaryEstimate: (projectId: string, detail?: SummaryDetail) =>
    request<SummaryEstimateDto>(
      `/projects/${projectId}/summaries/project/estimate${detail ? `?detail=${detail}` : ""}`,
    ),

  /** FR-10/12 on demand: summarize ONE discipline, because the user asked. */
  summarizePortion: (projectId: string, portionId: string, detail?: SummaryDetail) =>
    request<{ queued: boolean; jobId: string }>(
      `/projects/${projectId}/portions/${portionId}/summarize`,
      { method: "POST", body: JSON.stringify(detail ? { detail } : {}) },
    ),

  /** Roll the existing per-discipline summaries up into the project summary. */
  generateProjectSummary: (projectId: string, detail?: SummaryDetail) =>
    request<{ queued: boolean; jobId: string; portionsUsed: number }>(
      `/projects/${projectId}/summaries/project`,
      { method: "POST", body: JSON.stringify(detail ? { detail } : {}) },
    ),

  listSummaries: (projectId: string) => request<SummaryDto[]>(`/projects/${projectId}/summaries`),

  /** Why is there no summary? Reports what each tier produced, plus a hint. */
  summaryStatus: (projectId: string) =>
    request<SummaryStatusDto>(`/projects/${projectId}/summaries/status`),

  /** Re-run the summarize job without re-uploading anything. */
  rebuildSummaries: (projectId: string) =>
    request<{ queued: boolean; jobId: string }>(`/projects/${projectId}/summaries/rebuild`, {
      method: "POST",
    }),

  /** FR-19: resolve a summary item's chunk to page + bbox for highlighting. */
  chunkLocation: (projectId: string, chunkId: string) =>
    request<ChunkLocationDto>(`/projects/${projectId}/chunks/${chunkId}/location`),

  sendChatToReview: (projectId: string, body: { messageId: string; subject: string; question: string }) =>
    request<RfiCandidateDto>(`/projects/${projectId}/rfis/generated/from-chat`, { method: "POST", body: JSON.stringify(body) }),
  ask: (projectId: string, body: { question: string; sessionId?: string; portionId?: string }) =>
    request<ChatResponseDto>(`/projects/${projectId}/chat`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /** Past conversations for the history picker, newest activity first. */
  chatSessions: (
    projectId: string,
    params: { window: ChatHistoryWindow; from?: string; to?: string },
  ) => {
    const query = new URLSearchParams({ window: params.window });
    if (params.from) query.set("from", params.from);
    if (params.to) query.set("to", params.to);
    return request<ChatSessionDto[]>(`/projects/${projectId}/chat/sessions?${query}`);
  },

  /** Replay one past conversation (FR-23). */
  chatMessages: (projectId: string, sessionId: string) =>
    request<ChatMessageDto[]>(`/projects/${projectId}/chat/${sessionId}/messages`),

  // --- RFIs ---------------------------------------------------------------

  listRfis: (projectId: string, filters?: { status?: RfiStatus; discipline?: string }) => {
    const query = new URLSearchParams();
    if (filters?.status) query.set("status", filters.status);
    if (filters?.discipline) query.set("discipline", filters.discipline);
    const suffix = query.toString() ? `?${query}` : "";
    return request<RfiDto[]>(`/projects/${projectId}/rfis${suffix}`);
  },

  /** The detail read is the only one carrying the audit trail. */
  getRfi: (projectId: string, rfiId: string) =>
    request<RfiDto>(`/projects/${projectId}/rfis/${rfiId}`),

  createRfi: (
    projectId: string,
    body: {
      subject: string;
      question: string;
      discipline?: string | null;
      priority?: RfiPriority;
      dueAt?: string | null;
      issue?: boolean;
      locations?: { documentId: string; pageNumber: number }[];
    },
  ) =>
    request<RfiDto>(`/projects/${projectId}/rfis`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateRfi: (
    projectId: string,
    rfiId: string,
    body: {
      subject?: string;
      question?: string;
      discipline?: string | null;
      priority?: RfiPriority;
      dueAt?: string | null;
    },
  ) =>
    request<RfiDto>(`/projects/${projectId}/rfis/${rfiId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  /** Every transition except answering, which carries content of its own. */
  setRfiStatus: (projectId: string, rfiId: string, status: RfiStatus) =>
    request<RfiDto>(`/projects/${projectId}/rfis/${rfiId}/status`, {
      method: "POST",
      body: JSON.stringify({ status }),
    }),

  /** Human-authored, always — nothing generated is ever posted here. */
  answerRfi: (projectId: string, rfiId: string, answer: string) =>
    request<RfiDto>(`/projects/${projectId}/rfis/${rfiId}/answer`, {
      method: "POST",
      body: JSON.stringify({ answer }),
    }),

  addRfiLocation: (
    projectId: string,
    rfiId: string,
    body: { documentId: string; pageNumber: number },
  ) =>
    request<RfiDto>(`/projects/${projectId}/rfis/${rfiId}/locations`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  removeRfiLocation: (projectId: string, rfiId: string, locationId: string) =>
    request<RfiDto>(`/projects/${projectId}/rfis/${rfiId}/locations/${locationId}`, {
      method: "DELETE",
    }),

  // --- Generated RFIs ------------------------------------------------------

  /** The most recent scan, or null if this project has never been scanned. */
  latestRfiScan: (projectId: string) =>
    request<RfiScanDto | null>(`/projects/${projectId}/rfis/generated/scan`),

  /** Everything the project has spent on RFI wording, across every scan. */
  rfiUsage: (projectId: string) =>
    request<RfiUsageTotalsDto>(`/projects/${projectId}/rfis/generated/usage`),

  /** `scope`: which disciplines to compare and which questions to ask;
   * omitted = everything. */
  startRfiScan: (projectId: string, options: { fresh?: boolean; scope?: RfiScanScopeDto } = {}) =>
    request<RfiScanDto>(`/projects/${projectId}/rfis/generated/scan`, {
      method: "POST",
      body: JSON.stringify({ fresh: options.fresh ?? false, ...(options.scope ? { scope: options.scope } : {}) }),
    }),

  /** The disciplines this project has sheets of, for the scan's dropdowns. */
  rfiScanDisciplines: (projectId: string) =>
    request<RfiScanDisciplineDto[]>(`/projects/${projectId}/rfis/generated/disciplines`),

  /** Stop the queued or running scan; pages already read stay read. */
  stopRfiScan: (projectId: string) =>
    request<RfiScanDto>(`/projects/${projectId}/rfis/generated/scan/stop`, { method: "POST" }),

  listRfiCandidates: (projectId: string, status: RfiCandidateStatus = "pending") =>
    request<{ candidates: RfiCandidateDto[]; counts: Partial<Record<RfiCandidateStatus, number>> }>(
      `/projects/${projectId}/rfis/generated?status=${status}`,
    ),

  /** Keep a finding: it becomes a numbered, open RFI pinned where it was found. */
  acceptRfiCandidate: (projectId: string, candidateId: string) =>
    request<RfiDto>(`/projects/${projectId}/rfis/generated/${candidateId}/accept`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  acceptAllRfiCandidates: (projectId: string, minConfidence: RfiConfidence) =>
    request<{ accepted: RfiDto[]; skipped: number }>(
      `/projects/${projectId}/rfis/generated/accept-all`,
      { method: "POST", body: JSON.stringify({ minConfidence }) },
    ),

  dismissRfiCandidate: (projectId: string, candidateId: string, choice: DismissChoice = {}) =>
    request<{ dismissed: true; alsoDismissed: number }>(`/projects/${projectId}/rfis/generated/${candidateId}/dismiss`, {
      method: "POST",
      body: JSON.stringify(choice),
    }),

  /** Dismissals remembered beyond one finding (a mark, a tag, a whole mark family). */
  listDismissalRules: (projectId: string) =>
    request<DismissalRuleDto[]>(`/projects/${projectId}/rfis/generated/dismissal-rules`),

  forgetDismissalRule: (projectId: string, ruleId: string) =>
    request<{ deleted: true }>(`/projects/${projectId}/rfis/generated/dismissal-rules/${ruleId}`, { method: "DELETE" }),

  /** Undo an accept: the RFI is voided (its number kept) and its finding is pending again. */
  returnRfiToReview: (projectId: string, rfiId: string) =>
    request<{ returned: true; candidateId: string }>(`/projects/${projectId}/rfis/generated/from-rfi/${rfiId}/return`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  restoreRfiCandidate: (projectId: string, candidateId: string) =>
    request<{ restored: true }>(`/projects/${projectId}/rfis/generated/${candidateId}/restore`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  /** A proposal the review set aside, kept anyway: a low-confidence finding. */
  keepSetAside: (projectId: string, runId: string, checkId: string, index: number) =>
    request<RfiCandidateDto>(`/projects/${projectId}/rfis/reviews/${runId}/set-aside/keep`, {
      method: "POST",
      body: JSON.stringify({ checkId, index }),
    }),
  deleteRfiCandidate: (projectId: string, candidateId: string) =>
    request<{ deleted: true }>(`/projects/${projectId}/rfis/generated/${candidateId}`, { method: "DELETE" }),

  // --- Targeted RFI review --------------------------------------------------

  /** Resolve the sheet(s), pick checks, retrieve related pages and price it.
   * Nothing is sent to a review model until startRfiReview. */
  planRfiReview: (projectId: string, body: RfiReviewPlanRequest) =>
    request<RfiReviewRunDto>(`/projects/${projectId}/rfis/reviews/plan`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /** The catalogue, depths, limits and the models a review can run on. */
  rfiReviewOptions: (projectId: string) => request<RfiReviewOptions>(`/projects/${projectId}/rfis/reviews/options`),

  /** What an already-planned scope would cost on another model. Stores nothing. */
  reestimateRfiReview: (
    projectId: string,
    runId: string,
    body: Pick<RfiReviewPlanRequest, "provider" | "model" | "maxInputTokens" | "maxThinkingTokens" | "thinking" | "useBatch">,
  ) =>
    request<RfiReviewEstimateDto>(`/projects/${projectId}/rfis/reviews/${runId}/estimate`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  /** `key` makes a double click or a retry start ONE review: the API returns
   * the run it already started for a key it has seen. */
  startRfiReview: (projectId: string, runId: string, key: string) =>
    request<RfiReviewRunDto>(`/projects/${projectId}/rfis/reviews/${runId}/start`, {
      method: "POST",
      body: JSON.stringify({}),
      headers: { "Idempotency-Key": key },
    }),

  compareRfiReviews: (projectId: string, runId: string, otherId: string) =>
    request<RfiReviewComparisonDto>(`/projects/${projectId}/rfis/reviews/${runId}/compare/${otherId}`),

  rfiReviewReportUrl: (projectId: string, runId: string, kind: "draft" | "accepted", format: "pdf" | "json") =>
    withToken(`${API_URL}/projects/${projectId}/rfis/reviews/${runId}/report.${format}?kind=${kind}`),

  // --- Full AI scan ---------------------------------------------------------

  /** The project's full scans, newest first. Rejects (404) when the feature
   * is turned off on this server. */
  listRfiFullScans: (projectId: string) => request<RfiFullScanList>(`/projects/${projectId}/rfis/full-scans`),

  getRfiFullScan: (projectId: string, scanId: string) =>
    request<RfiFullScanDto>(`/projects/${projectId}/rfis/full-scans/${scanId}`),

  /** A short-lived download link for one run's diagnostic export (404 when
   * the worker did not record one — RFI_DIAGNOSTICS was off). */
  getRfiDiagnostics: (projectId: string, kind: "full-scan" | "review", runId: string) =>
    request<{ downloadUrl: string }>(`/projects/${projectId}/rfis/diagnostics/${kind}/${runId}`),

  /** Catalogue every page, pair the sheets that should agree, count tokens.
   * No model call. */
  planRfiFullScan: (projectId: string, scope?: RfiScanScopeDto) =>
    request<RfiFullScanDto>(`/projects/${projectId}/rfis/full-scans`, {
      method: "POST",
      body: JSON.stringify(scope ? { scope } : {}),
    }),

  /** `key` makes a double click start ONE scan. */
  startRfiFullScan: (projectId: string, scanId: string, body: RfiFullScanStart, key: string) =>
    request<RfiFullScanDto>(`/projects/${projectId}/rfis/full-scans/${scanId}/start`, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Idempotency-Key": key },
    }),

  resumeRfiFullScan: (projectId: string, scanId: string, body: { budgetUsd?: number } = {}) =>
    request<RfiFullScanDto>(`/projects/${projectId}/rfis/full-scans/${scanId}/resume`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  cancelRfiFullScan: (projectId: string, scanId: string) =>
    request<RfiFullScanDto>(`/projects/${projectId}/rfis/full-scans/${scanId}/cancel`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  /** Ask the worker for a marked-up package: a cover form per item and the
   * drawing sheets with clouds and callouts. `reviewRunId` adds every finding
   * of that review. */
  createRfiPackage: (projectId: string, body: { items?: RfiPackageItemRef[]; reviewRunId?: string; fullScanId?: string }) =>
    request<RfiPackageDto>(`/projects/${projectId}/rfis/packages`, { method: "POST", body: JSON.stringify(body) }),

  getRfiPackage: (projectId: string, packageId: string) =>
    request<RfiPackageDto>(`/projects/${projectId}/rfis/packages/${packageId}`),

  /** Keep a document out of RFI review input, or put it back. */
  setDocumentRfiAnalysis: (projectId: string, documentId: string, include: boolean) =>
    request<DocumentDto>(`/projects/${projectId}/documents/${documentId}/rfi-analysis`, {
      method: "PATCH",
      body: JSON.stringify({ include }),
    }),

  cancelRfiReview: (projectId: string, runId: string) =>
    request<{ cancelled: true }>(`/projects/${projectId}/rfis/reviews/${runId}/cancel`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  getRfiReview: (projectId: string, runId: string) =>
    request<RfiReviewRunDto>(`/projects/${projectId}/rfis/reviews/${runId}`),

  listRfiReviews: (projectId: string) =>
    request<RfiReviewRunDto[]>(`/projects/${projectId}/rfis/reviews`),

  /** A browser download, so it goes through the ?token= path like the media
   * GETs: an <a download> cannot set an Authorization header either. */
  rfiExportUrl: (projectId: string) =>
    withToken(`${API_URL}/projects/${projectId}/rfis/export.xlsx`),

  manifest: (projectId: string) => request<ManifestEntryDto[]>(`/projects/${projectId}/manifest`),
  /** Which disciplines get the full pass (OCR + search), and how far each has got. */
  processing: (projectId: string) => request<ProcessingStateDto>(`/projects/${projectId}/processing`),
  /** "Start processing" / "Process now" / "Process all remaining". */
  startProcessing: (projectId: string, body: { disciplines?: string[]; all?: boolean }) =>
    request<{ queued: number; state: ProcessingStateDto }>(`/projects/${projectId}/processing`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  setPageDiscipline: (projectId: string, combinedPage: number, discipline: string) =>
    request<{ discipline: string }>(`/projects/${projectId}/pages/${combinedPage}/discipline`, {
      method: "PATCH",
      body: JSON.stringify({ discipline }),
    }),
  rfiLibrary: (projectId: string) => request<RfiLibraryDto>(`/projects/${projectId}/rfis/library`),
  rfiLibraryHeadings: (projectId: string) => request<Record<number, string[]>>(`/projects/${projectId}/rfis/library/headings`),
  rfiLibraryTitles: (projectId: string) => request<Record<number, string>>(`/projects/${projectId}/rfis/library/titles`),
  addLibraryQuestion: (projectId: string, body: { elementId: string; parentId?: string | null; text: string }) =>
    request<{ id: string }>(`/projects/${projectId}/rfis/library/questions`, { method: "POST", body: JSON.stringify(body) }),
  deleteLibraryQuestion: (projectId: string, questionId: string) =>
    request<{ deleted: string[] }>(`/projects/${projectId}/rfis/library/questions/${questionId}`, { method: "DELETE" }),
  addLibraryElement: (projectId: string, body: { packageId: string; name: string }) =>
    request<{ id: string; packageId: string; name: string }>(`/projects/${projectId}/rfis/library/elements`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deleteLibraryElement: (projectId: string, elementId: string) =>
    request<{ deleted: string }>(`/projects/${projectId}/rfis/library/elements/${elementId}`, { method: "DELETE" }),
  /** Named RFIs ("Create RFI"): one review per chosen element over the chosen sheets. */
  listRfiSets: (projectId: string) => request<RfiSetDto[]>(`/projects/${projectId}/rfis/sets`),
  getRfiSet: (projectId: string, setId: string) => request<RfiSetDetailDto>(`/projects/${projectId}/rfis/sets/${setId}`),
  createRfiSet: (projectId: string, body: { name: string; sheets: string[]; items: RfiSetItem[] }) =>
    request<RfiSetDetailDto>(`/projects/${projectId}/rfis/sets`, { method: "POST", body: JSON.stringify(body) }),
  editRfiSet: (projectId: string, setId: string, body: { name: string; sheets: string[]; items: RfiSetItem[] }) =>
    request<RfiSetDetailDto>(`/projects/${projectId}/rfis/sets/${setId}`, { method: "PATCH", body: JSON.stringify(body) }),
  /** A rough price while choosing: per element, what including it costs and what each question adds. No AI call. */
  estimateRfiSet: (projectId: string, items: RfiSetItem[]) =>
    request<RfiSetEstimate>(`/projects/${projectId}/rfis/sets/estimate`, { method: "POST", body: JSON.stringify({ items }) }),
  /** `onlyMissing`: price just the elements without a price (after an edit), keeping the others. */
  planRfiSet: (projectId: string, setId: string, opts?: { onlyMissing?: boolean }) =>
    request<RfiSetDetailDto>(`/projects/${projectId}/rfis/sets/${setId}/plan`, { method: "POST", body: JSON.stringify(opts ?? {}) }),
  startRfiSet: (projectId: string, setId: string) =>
    request<RfiSetDetailDto>(`/projects/${projectId}/rfis/sets/${setId}/start`, { method: "POST" }),
  deleteRfiSet: (projectId: string, setId: string) =>
    request<{ deleted: string }>(`/projects/${projectId}/rfis/sets/${setId}`, { method: "DELETE" }),
  documentFileUrl: (projectId: string, documentId: string) =>
    withToken(`${API_URL}/projects/${projectId}/documents/${documentId}/file`),
  pageThumbUrl: (projectId: string, combined: number) =>
    withToken(`${API_URL}/projects/${projectId}/pages/${combined}/thumb`),
  /** Full-resolution rendered page PNG (the viewer's main display). */
  pageImageUrl: (projectId: string, combined: number) =>
    withToken(`${API_URL}/projects/${projectId}/pages/${combined}/image`),
};
