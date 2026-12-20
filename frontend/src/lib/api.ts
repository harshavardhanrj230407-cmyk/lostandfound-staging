export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL !== undefined
    ? process.env.NEXT_PUBLIC_API_BASE_URL.replace(/\/$/, "")
    : "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  retryAfter?: number;
  mfaRequired?: boolean;

  constructor(message: string, status: number, retryAfter?: number, mfaRequired?: boolean) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
    this.mfaRequired = mfaRequired;
  }
}

export function getCsrfCookie(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie
    .split(";")
    .map((p) => p.trim())
    .find((p) => p.startsWith("findit_csrf="));
  return match ? decodeURIComponent(match.slice("findit_csrf=".length)) : "";
}

export async function ensureCsrfToken(): Promise<string> {
  const existing = getCsrfCookie();
  if (existing) return existing;
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/csrf`, {
      credentials: "include",
    });
    if (res.ok) {
      const data = (await res.json()) as { csrf_token?: string };
      return data.csrf_token || getCsrfCookie();
    }
  } catch {
    // Let caller surface network error on actual mutation
  }
  return getCsrfCookie();
}

export async function apiRequest<T = unknown>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = await ensureCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
  });

  if (!res.ok) {
    const retryHeader = res.headers.get("Retry-After");
    const retryAfter = retryHeader ? Number.parseInt(retryHeader, 10) : undefined;
    const validRetry = Number.isFinite(retryAfter) ? retryAfter : undefined;

    let message =
      res.status === 401
        ? "Your session has expired or you are not signed in. Please sign in and try again."
        : res.status === 403
          ? "You do not have permission to perform this action."
          : res.status === 429
            ? validRetry
              ? `Too many requests. Please wait ${validRetry} seconds and try again.`
              : "Too many requests. Please wait a moment and try again."
            : `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: string | { msg?: string }[] };
      if (typeof data.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data.detail) && data.detail[0]?.msg) {
        message = data.detail.map((d) => d.msg).join("; ");
      }
    } catch {
      // keep friendly status-specific fallback message
    }
    const mfaRequired = res.headers.get("X-MFA-Required") === "true";
    throw new ApiError(message, res.status, validRetry, mfaRequired);
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  role: "user" | "moderator" | "admin";
  email_verified: boolean;
  phone_verified: boolean;
  totp_enabled: boolean;
  trust_score: number;
  rating_count: number;
  mfa_session_verified?: boolean;
}

export interface CategoryItem {
  id: string;
  name: string;
  description: string;
  is_active: number | boolean;
}

export interface CampusLocationItem {
  id: string;
  name: string;
  area_type: string;
  description: string;
  latitude: number;
  longitude: number;
  is_active: number | boolean;
}

export function formatStatusLabel(status: string, explicit?: string): string {
  if (explicit) return explicit;
  const map: Record<string, string> = {
    pending_review: "Submitted/Pending Review",
    open: "Approved/Published",
    potential_match: "Approved/Published",
    verification_pending: "Claim Submitted/Verification in Progress",
    passed_awaiting_finder: "Claim Submitted/Verification in Progress",
    passed_awaiting_admin: "Claim Submitted/Verification in Progress",
    verified: "Claim Submitted/Verification in Progress",
    handover_scheduled: "Claim Submitted/Verification in Progress",
    returned_closed: "Returned to Owner/Closed",
    rejected: "Rejected",
    admin_declined: "Rejected",
    expired: "Expired",
    disputed: "Disputed",
    locked_out: "Locked Out",
  };
  return map[status] || status;
}

export function statusBadgeClass(status: string): string {
  switch (status) {
    case "open":
    case "potential_match":
      return "bg-emerald-50 text-emerald-800 border-emerald-200";
    case "pending_review":
      return "bg-amber-50 text-amber-800 border-amber-200";
    case "verification_pending":
    case "passed_awaiting_finder":
    case "passed_awaiting_admin":
    case "verified":
    case "handover_scheduled":
      return "bg-sky-50 text-sky-800 border-sky-200";
    case "returned_closed":
      return "bg-slate-100 text-slate-800 border-slate-300";
    case "rejected":
    case "admin_declined":
    case "locked_out":
    case "disputed":
      return "bg-rose-50 text-rose-800 border-rose-200";
    default:
      return "bg-slate-50 text-slate-700 border-slate-200";
  }
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
