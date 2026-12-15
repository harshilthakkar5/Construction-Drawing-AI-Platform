/**
 * Emits workers/src/generated.py from the contracts in src/index.ts.
 *
 * Three things have to agree across the TypeScript/Python boundary — queue
 * names, job payload fields, and object keys — and all three used to be typed
 * out twice with a "keep in sync" comment above them. That is a request for a
 * human to be perfect forever, and it already failed once in production.
 *
 *   npm run codegen           writes the file
 *   npm run codegen -- --check exits non-zero if it is stale (CI / vitest)
 */
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import {
  JOB_FIELDS,
  JOB_FIELD_TYPES,
  OBJECT_KEY_TEMPLATES,
  PROBLEMS,
  PROBLEM_RULES,
  RFI_CHECK_LABELS,
  RFI_SCOPE_TOPICS,
  RFI_SETTINGS_DEFAULTS,
  TECHNICAL_PATTERN,
  QUEUES,
  RFI_REVIEW_CATALOGUE_VERSION,
  RFI_REVIEW_CHECKS,
  RFI_REVIEW_DEPTHS,
  RFI_REVIEW_INPUT_LIMITS,
  RFI_REVIEW_THINKING_LIMITS,
  RFI_CUSTOM_QUESTION_CHARS,
  RFI_CUSTOM_QUESTION_IDS,
  RFI_PROJECT_CHECK_TYPES,
  RFI_QUESTION_CODE_CHECKS,
  RFI_QUESTION_DISCIPLINES,
} from "./dist/index.js";

const here = dirname(fileURLToPath(import.meta.url));
export const OUTPUT_PATH = join(here, "..", "..", "workers", "src", "generated.py");

/** A JSON-shaped value as a Python literal (True/False/None, not true/false/null). */
function py(value, indent = "") {
  if (value === null || value === undefined) return "None";
  if (value === true) return "True";
  if (value === false) return "False";
  if (typeof value === "number" || typeof value === "string") return JSON.stringify(value);
  const inner = `${indent}    `;
  if (Array.isArray(value)) {
    if (value.length === 0) return "[]";
    return `[\n${value.map((v) => `${inner}${py(v, inner)},`).join("\n")}\n${indent}]`;
  }
  const entries = Object.entries(value);
  if (entries.length === 0) return "{}";
  return `{\n${entries.map(([k, v]) => `${inner}${JSON.stringify(k)}: ${py(v, inner)},`).join("\n")}\n${indent}}`;
}

const snake = (name) => name.replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`);

/** `{projectId}` → `{project_id}`, and the argument list to go with it. */
function pythonTemplate(template) {
  const args = [];
  const body = template.replace(/\{(\w+)\}/g, (_match, key) => {
    const arg = snake(key);
    if (!args.includes(arg)) args.push(arg);
    return `{${arg}}`;
  });
  return { body, args };
}

function render() {
  const lines = [
    '"""Contracts shared with the Node API — GENERATED, do not edit.',
    "",
    "Written by packages/shared/codegen.mjs from packages/shared/src/index.ts,",
    "which is the single source for queue names, job payload fields and object",
    "keys. Editing this file by hand is pointless: `npm test` regenerates it and",
    "fails if the checked-in copy differs.",
    "",
    "    npm run codegen -w @cdip/shared",
    '"""',
    "",
    "from __future__ import annotations",
    "",
    "# --- Queue names ---",
    "",
  ];

  for (const [name, value] of Object.entries(QUEUES)) {
    lines.push(`${snake(name).toUpperCase()}_QUEUE = ${JSON.stringify(value)}`);
  }

  lines.push("", "# --- Object keys (Spaces/MinIO bucket layout) ---", "");
  for (const [name, template] of Object.entries(OBJECT_KEY_TEMPLATES)) {
    const { body, args } = pythonTemplate(template);
    const signature = args
      .map((a) => `${a}: ${a === "page" ? "int" : "str"}`)
      .join(", ");
    lines.push(`def ${snake(name)}_key(${signature}) -> str:`);
    lines.push(`    return f${JSON.stringify(body)}`);
    lines.push("");
  }

  lines.push("", "# --- Job payload fields ---", "");
  lines.push("# name -> (payload key, python attribute, is_optional, cast)");
  lines.push("JOB_FIELDS: dict[str, tuple[tuple[str, str, bool, str], ...]] = {");
  for (const [job, spec] of Object.entries(JOB_FIELDS)) {
    const entries = spec.fields.map((field) => {
      const optional = spec.optional.includes(field);
      const cast = JOB_FIELD_TYPES[field] ?? "str";
      return `        (${JSON.stringify(field)}, ${JSON.stringify(snake(field))}, ${
        optional ? "True" : "False"
      }, ${JSON.stringify(cast)}),`;
    });
    lines.push(`    ${JSON.stringify(job)}: (`);
    lines.push(...entries);
    lines.push("    ),");
  }
  lines.push("}");
  lines.push("");

  lines.push("", "# --- Why a job stopped: raw error text -> plain-words kind (doc_errors.py) ---", "");
  lines.push(`PROBLEM_RULES = ${py(PROBLEM_RULES)}`);
  lines.push("");
  lines.push(`PROBLEMS = ${py(PROBLEMS)}`);
  lines.push("");
  lines.push(`TECHNICAL_PATTERN = ${py(TECHNICAL_PATTERN)}`);
  lines.push("");
  lines.push(`RFI_CHECK_LABELS = ${py(RFI_CHECK_LABELS)}`);
  lines.push("");
  lines.push(`RFI_SCOPE_TOPICS = ${py(RFI_SCOPE_TOPICS)}`);
  lines.push("");
  lines.push(`RFI_DEFAULT_OUT_OF_SCOPE = ${py(RFI_SETTINGS_DEFAULTS.scope.outOfScope)}`);
  lines.push("");

  lines.push("", "# --- Targeted RFI review: check catalogue and depth caps ---", "");
  lines.push(`RFI_REVIEW_CHECKS = ${py(RFI_REVIEW_CHECKS)}`);
  lines.push("");
  lines.push(`RFI_REVIEW_DEPTHS = ${py(RFI_REVIEW_DEPTHS)}`);
  lines.push("");
  lines.push(`RFI_REVIEW_CATALOGUE_VERSION = ${py(RFI_REVIEW_CATALOGUE_VERSION)}`);
  lines.push(`RFI_REVIEW_INPUT_LIMITS = ${py(RFI_REVIEW_INPUT_LIMITS)}`);
  lines.push(`RFI_REVIEW_THINKING_LIMITS = ${py(RFI_REVIEW_THINKING_LIMITS)}`);
  lines.push("");
  lines.push("", "# --- Scoped scans: questions answered by code, custom question ids ---", "");
  lines.push(`RFI_QUESTION_CODE_CHECKS = ${py(RFI_QUESTION_CODE_CHECKS)}`);
  lines.push(`RFI_QUESTION_DISCIPLINES = ${py(RFI_QUESTION_DISCIPLINES)}`);
  lines.push(`RFI_PROJECT_CHECK_TYPES = ${py(RFI_PROJECT_CHECK_TYPES)}`);
  lines.push(`RFI_CUSTOM_QUESTION_IDS = ${py(RFI_CUSTOM_QUESTION_IDS)}`);
  lines.push(`RFI_CUSTOM_QUESTION_CHARS = ${py(RFI_CUSTOM_QUESTION_CHARS)}`);
  lines.push("");
  return lines.join("\n");
}

export function generated() {
  return render();
}

export function isStale() {
  let current = "";
  try {
    current = readFileSync(OUTPUT_PATH, "utf8");
  } catch {
    return true;
  }
  return createHash("sha256").update(current).digest("hex") !==
    createHash("sha256").update(render()).digest("hex");
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (process.argv.includes("--check")) {
    if (isStale()) {
      console.error(
        `[codegen] ${OUTPUT_PATH} is stale. Run: npm run codegen -w @cdip/shared`,
      );
      process.exit(1);
    }
    console.log("[codegen] generated.py is up to date");
  } else {
    writeFileSync(OUTPUT_PATH, render());
    console.log(`[codegen] wrote ${OUTPUT_PATH}`);
  }
}
