import { randomBytes } from "node:crypto";
import type { NextFunction, Request, Response } from "express";
import type { User } from "@prisma/client";
import { prisma } from "./db.js";
import { redis } from "./redis.js";
import { resolveProjectAccess, type ProjectAccess } from "./security.js";

/**
 * Phase 5 auth + project RBAC.
 *
 * - Passwords: scrypt via ./security.ts, stored as "salt:hash" hex.
 * - Sessions: opaque bearer tokens in Redis ("Redis for cache/sessions" per
 *   CLAUDE.md) with a sliding TTL — nothing secret is stored client-side but
 *   the random token.
 * - RBAC (owner/member): the project owner manages the project and its
 *   members; members can view, upload, and chat. Projects created before auth
 *   existed (ownerId NULL) are open to any authenticated user.
 */

const SESSION_TTL_SECONDS = 7 * 24 * 3600;
const sessionKey = (token: string) => `session:${token}`;
/** Reverse index: which sessions belong to a user, so all can be revoked. */
const userSessionsKey = (userId: string) => `user-sessions:${userId}`;

export { hashPassword, verifyPassword } from "./security.js";
export type { ProjectAccess } from "./security.js";

export async function createSession(userId: string): Promise<string> {
  const token = randomBytes(32).toString("hex");
  await redis
    .multi()
    .set(sessionKey(token), userId, "EX", SESSION_TTL_SECONDS)
    .sadd(userSessionsKey(userId), token)
    // The set can outlive its members; expiring it stops abandoned accounts
    // accumulating token lists forever. Stale members are harmless — revoking
    // deletes keys that may already be gone.
    .expire(userSessionsKey(userId), SESSION_TTL_SECONDS)
    .exec();
  return token;
}

export async function destroySession(token: string): Promise<void> {
  const userId = await redis.get(sessionKey(token));
  const pipeline = redis.multi().del(sessionKey(token));
  if (userId) pipeline.srem(userSessionsKey(userId), token);
  await pipeline.exec();
}

/**
 * Revoke every session a user has. Called after a password reset: the whole
 * point of resetting is that someone else may hold a live session, so leaving
 * those valid would defeat it.
 */
export async function destroyAllSessions(userId: string): Promise<number> {
  const key = userSessionsKey(userId);
  const tokens = await redis.smembers(key);
  const pipeline = redis.multi();
  for (const token of tokens) pipeline.del(sessionKey(token));
  pipeline.del(key);
  await pipeline.exec();
  return tokens.length;
}

/**
 * Drawing Compare (a separate app on its own port) signs people in with a
 * one-time ticket: the sidebar link asks for one, the compare server redeems it
 * here server-to-server. Single use, 60 s, so a ticket in a URL or a log is
 * worthless by the time anyone reads it.
 */
const COMPARE_TICKET_TTL_SECONDS = 60;
const compareTicketKey = (ticket: string) => `compare-ticket:${ticket}`;

/** What the ticket asks Drawing Compare to open, besides signing in (the Docs tab's "Compare drawings"). */
export interface CompareRequest {
  projectId: string;
  oldDocumentId: string;
  newDocumentId: string;
  /** Only these sheet numbers; unset = every sheet in both sets. */
  sheets?: string[];
}

export async function createCompareTicket(userId: string, compare?: CompareRequest): Promise<string> {
  return storeTicket({ userId, compare });
}

/**
 * A ticket THIS server sends with its own call to Drawing Compare about one project
 * (`compareClient.ts`). Drawing Compare redeems it like a sign-in ticket, which is
 * how it knows the call came from here, so the two apps share no key.
 */
export async function createInternalCompareTicket(projectId: string): Promise<string> {
  return storeTicket({ internal: projectId });
}

async function storeTicket(value: { userId?: string; compare?: CompareRequest; internal?: string }) {
  const ticket = randomBytes(32).toString("hex");
  await redis.set(compareTicketKey(ticket), JSON.stringify(value), "EX", COMPARE_TICKET_TTL_SECONDS);
  return ticket;
}

/** What the ticket was issued for, or null; the ticket is spent either way. */
export async function redeemCompareTicket(
  ticket: string,
): Promise<{ user: User; compare?: CompareRequest } | { internal: string } | null> {
  if (!/^[a-f0-9]{64}$/.test(ticket)) return null;
  const stored = await redis.getdel(compareTicketKey(ticket));
  if (!stored) return null;
  const { userId, compare, internal } = JSON.parse(stored) as {
    userId?: string;
    compare?: CompareRequest;
    internal?: string;
  };
  if (internal) return { internal };
  const user = userId ? await prisma.user.findUnique({ where: { id: userId } }) : null;
  return user ? { user, compare } : null;
}

/** The projects a person may open, by the rule GET /projects lists them with. */
export async function accessibleProjectIds(userId: string): Promise<string[]> {
  const rows = await prisma.project.findMany({
    where: { OR: [{ ownerId: null }, { ownerId: userId }, { members: { some: { userId } } }] },
    select: { id: true },
  });
  return rows.map((r) => r.id);
}

export interface AuthedRequest extends Request {
  user: User;
}

/** The authenticated user, set by requireAuth. */
export function currentUser(req: Request): User {
  const user = (req as AuthedRequest).user;
  if (!user) throw new Error("requireAuth middleware missing on this route");
  return user;
}

function extractToken(req: Request): string | null {
  const header = req.headers.authorization;
  if (header?.startsWith("Bearer ")) return header.slice("Bearer ".length).trim();
  // <img>/<Document> media loads can't set headers; those GET endpoints accept
  // the session token as a query parameter instead (still redirects to a
  // short-lived presigned URL — the token never reaches object storage).
  const query = req.query.token;
  if (typeof query === "string" && query.length > 0 && req.method === "GET") return query;
  return null;
}

export async function requireAuth(req: Request, res: Response, next: NextFunction) {
  try {
    const token = extractToken(req);
    if (!token) return void res.status(401).json({ error: "authentication required" });
    const userId = await redis.get(sessionKey(token));
    if (!userId) return void res.status(401).json({ error: "invalid or expired session" });
    const user = await prisma.user.findUnique({ where: { id: userId } });
    if (!user) return void res.status(401).json({ error: "invalid or expired session" });
    await redis.expire(sessionKey(token), SESSION_TTL_SECONDS); // sliding TTL
    (req as AuthedRequest).user = user;
    next();
  } catch (err) {
    next(err);
  }
}

export async function projectAccessFor(projectId: string, userId: string): Promise<ProjectAccess | "missing"> {
  const project = await prisma.project.findUnique({
    where: { id: projectId },
    select: { ownerId: true },
  });
  if (!project) return "missing";
  const membership = await prisma.projectMember.findUnique({
    where: { projectId_userId: { projectId, userId } },
    select: { role: true },
  });
  return resolveProjectAccess(project, membership, userId);
}

/** Mounted on /projects/:projectId — every project-scoped route needs at least membership. */
export async function requireProjectMember(req: Request, res: Response, next: NextFunction) {
  try {
    const raw = req.params.projectId;
    const projectId = Array.isArray(raw) ? raw[0] : raw;
    if (!projectId) return void res.status(400).json({ error: "projectId missing" });
    const access = await projectAccessFor(projectId, currentUser(req).id);
    if (access === "missing") return void res.status(404).json({ error: "not found" });
    if (access === "none") return void res.status(403).json({ error: "not a member of this project" });
    next();
  } catch (err) {
    next(err);
  }
}

/** For owner-only operations inside handlers (project update/delete, member management). */
export async function assertProjectOwner(req: Request, projectId: string): Promise<boolean> {
  return (await projectAccessFor(projectId, currentUser(req).id)) === "owner";
}

/** The addresses in ADMIN_EMAILS, lower-cased. Pure, so the rule is testable without a server. */
export function isAdmin(email: string, adminEmails: string): boolean {
  return adminEmails.split(",").map((e) => e.trim().toLowerCase()).filter(Boolean).includes(email.toLowerCase());
}

/** Instance-wide operations (every project's jobs): only the operators named in ADMIN_EMAILS.
 * Registration is open, so "signed in" alone would hand them to anyone. */
export function requireAdmin(req: Request, res: Response, next: NextFunction) {
  // Read here rather than through env.ts: importing env from auth.ts would make every test that loads auth need a full env.
  if (!isAdmin(currentUser(req).email, process.env.ADMIN_EMAILS ?? "")) {
    return void res.status(403).json({ error: "only an administrator can manage the job queues" });
  }
  next();
}
