import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { format, formatDistanceToNowStrict, parseISO } from "date-fns";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDate(value?: string | null): string {
  if (!value) return "—";
  try {
    return format(parseISO(value), "MMM d, yyyy · HH:mm:ss");
  } catch {
    return value;
  }
}

export function formatShortDate(value?: string | null): string {
  if (!value) return "—";
  try {
    return format(parseISO(value), "MMM d, HH:mm");
  } catch {
    return value;
  }
}

export function formatTime(value?: string | null): string {
  if (!value) return "—";
  try {
    return format(parseISO(value), "HH:mm:ss");
  } catch {
    return value;
  }
}

export function relative(value?: string | null): string {
  if (!value) return "—";
  try {
    return formatDistanceToNowStrict(parseISO(value), { addSuffix: true });
  } catch {
    return value;
  }
}

export function duration(seconds?: number | null): string {
  if (seconds == null) return "—";
  const s = Math.max(0, Math.floor(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  if (m) return `${m}m ${s % 60}s`;
  return `${s}s`;
}

export function uptimeSince(value?: string | null): string {
  if (!value) return "—";
  const seconds = Math.max(0, (Date.now() - new Date(value).getTime()) / 1000);
  return duration(seconds);
}

export function bytes(value?: number | null): string {
  if (value == null) return "—";
  if (value >= 1024 ** 4) return `${(value / 1024 ** 4).toFixed(2)} TB`;
  if (value >= 1024 ** 3) return `${(value / 1024 ** 3).toFixed(2)} GB`;
  if (value >= 1024 ** 2) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(0)} KB`;
  return `${value} B`;
}

export function pct(value?: number | null, digits = 0): string {
  if (value == null || Number.isNaN(value)) return "—";
  return `${value.toFixed(digits)}%`;
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function initials(name: string): string {
  return name
    .split(/[\s_-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

export function truncate(value: string, length = 80): string {
  return value.length > length ? `${value.slice(0, length - 1)}…` : value;
}

export interface ValidationIssue {
  /** Field name from the request body, or "" when the whole request is invalid. */
  field: string;
  /** Human-readable reason the API rejected the value. */
  message: string;
}

function humanField(field: string): string {
  const words = field.replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "";
}

/**
 * FastAPI/pydantic rejections arrive as `details.violations`, one entry per bad
 * field. Surface them so forms can point at the exact input instead of showing
 * a blanket "Request validation failed".
 */
export function validationIssues(error: unknown): ValidationIssue[] {
  const details = (error as { details?: unknown } | null | undefined)?.details;
  if (!details || typeof details !== "object") return [];
  const violations = (details as { violations?: unknown }).violations;
  if (!Array.isArray(violations)) return [];
  const issues: ValidationIssue[] = [];
  for (const violation of violations) {
    if (!violation || typeof violation !== "object") continue;
    const entry = violation as { loc?: unknown; msg?: unknown };
    const loc = Array.isArray(entry.loc) ? entry.loc.map(String) : [];
    const field = [...loc].reverse().find((part) => part !== "body" && part !== "query" && part !== "path") ?? "";
    const message = typeof entry.msg === "string" ? entry.msg : "Invalid value";
    issues.push({ field, message });
  }
  return issues;
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) {
    const issues = validationIssues(error);
    if (issues.length) {
      const [first] = issues;
      const label = humanField(first.field);
      const more = issues.length > 1 ? ` (+${issues.length - 1} more)` : "";
      return `${error.message} — ${label ? `${label}: ` : ""}${first.message}${more}`;
    }
    return error.message;
  }
  return String(error);
}

export function downloadText(filename: string, text: string, mime = "text/plain") {
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export const stateTone: Record<string, string> = {
  CONNECTED: "mint",
  AVAILABLE: "mint",
  ACTIVE: "mint",
  SUCCEEDED: "mint",
  CONNECTING: "amber",
  RECONNECTING: "amber",
  PENDING: "amber",
  RUNNING: "amber",
  LEASED: "coral",
  FAULT: "danger",
  OFFLINE: "muted",
  DISCONNECTED: "muted",
  REVOKED: "danger",
  FAILED: "danger",
  CANCELLED: "muted",
  EXPIRED: "amber",
  RELEASED: "muted",
  APPROVED: "mint",
  REJECTED: "danger",
  success: "mint",
  failed: "danger",
  skipped: "muted",
  running: "amber",
};

export const toneClasses: Record<string, string> = {
  mint: "bg-mint/10 text-[#177A46] border-mint/20",
  coral: "bg-coral/10 text-coral-700 border-coral/20",
  amber: "bg-amber/10 text-[#9A6411] border-amber/25",
  danger: "bg-danger/10 text-danger border-danger/20",
  muted: "bg-[#F1EEE7] text-muted border-line",
  teal: "bg-teal/5 text-teal border-teal/15",
  violet: "bg-violet/10 text-violet border-violet/20",
  sky: "bg-sky/10 text-sky border-sky/20",
};

export function statusTone(status?: string | null): string {
  return toneClasses[stateTone[status ?? ""] ?? "muted"];
}

export function nodeColor(type: string): string {
  switch (type) {
    case "command":
      return "#F2A93B";
    case "script":
      return "#7C5CFC";
    case "file_write":
      return "#3B9AE1";
    case "file_upload":
    case "local_path_upload":
      return "#2FBF71";
    case "local_build":
      return "#C766D8";
    case "variable":
      return "#F26B3A";
    case "condition":
      return "#0E4B57";
    case "delay":
      return "#8A94A0";
    case "validation":
      return "#2FBF71";
    case "note":
      return "#F2A93B";
    default:
      return "#0E4B57";
  }
}
