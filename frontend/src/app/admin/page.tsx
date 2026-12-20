"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest, ApiError, CampusLocationItem, CategoryItem, formatDate } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, StatusBadge, SuccessBanner } from "@/components/ui";

type Tab = "review" | "claims" | "catalog" | "flags" | "audit" | "analytics";

interface PendingReport {
  id: string;
  category: string;
  title?: string;
  public_summary?: string;
  approx_area_name: string;
  status: string;
  status_label?: string;
  created_at: string;
}

interface AdminClaim {
  id: string;
  lost_title: string;
  found_summary: string;
  status: string;
  status_label?: string;
  attempt_count: number;
  admin_decision_reason: string | null;
}

interface FlagItem {
  id: string;
  target_type: string;
  target_id: string;
  reason: string;
  severity: string;
  status: string;
}

interface AuditEntry {
  id: string;
  action: string;
  actor_role: string;
  resource_type: string;
  resource_id: string;
  created_at: string;
}

interface Analytics {
  total_lost_reports: number;
  total_found_reports: number;
  match_rate: number;
  returned_count: number;
  open_fraud_flags: number;
  lost_by_category: Record<string, number>;
  found_by_category: Record<string, number>;
}

export default function AdminPage() {
  const [tab, setTab] = useState<Tab>("review");
  const [loading, setLoading] = useState(true);
  const [denied, setDenied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [pendingLost, setPendingLost] = useState<PendingReport[]>([]);
  const [pendingFound, setPendingFound] = useState<PendingReport[]>([]);
  const [claims, setClaims] = useState<AdminClaim[]>([]);
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<CampusLocationItem[]>([]);
  const [flags, setFlags] = useState<FlagItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditEntry[]>([]);
  const [chainValid, setChainValid] = useState(true);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);

  const [reasonDrafts, setReasonDrafts] = useState<Record<string, string>>({});
  const [newCatId, setNewCatId] = useState("");
  const [newCatName, setNewCatName] = useState("");
  const [newLocName, setNewLocName] = useState("");
  const [newLocType, setNewLocType] = useState("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    setDenied(false);
    try {
      const [pend, cl, cats, locs, mod, aud, ana] = await Promise.all([
        apiRequest<{ lost_reports: PendingReport[]; found_reports: PendingReport[] }>(
          "/api/v1/admin/reports/pending",
        ),
        apiRequest<{ claims: AdminClaim[] }>("/api/v1/admin/claims"),
        apiRequest<{ categories: CategoryItem[] }>("/api/v1/admin/categories"),
        apiRequest<{ locations: CampusLocationItem[] }>("/api/v1/admin/locations"),
        apiRequest<{ flags: FlagItem[] }>("/api/v1/admin/moderation"),
        apiRequest<{ chain_valid: boolean; logs: AuditEntry[] }>("/api/v1/admin/audit-logs?limit=50"),
        apiRequest<Analytics>("/api/v1/admin/analytics"),
      ]);
      setPendingLost(pend.lost_reports);
      setPendingFound(pend.found_reports);
      setClaims(cl.claims);
      setCategories(cats.categories);
      setLocations(locs.locations);
      setFlags(mod.flags);
      setAuditLogs(aud.logs);
      setChainValid(aud.chain_valid);
      setAnalytics(ana);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setDenied(true);
        setError(err.message);
      } else {
        setError(err instanceof Error ? err.message : "Failed to load admin console.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      void loadAll();
    }, 0);
    return () => clearTimeout(t);
  }, [loadAll]);

  async function reviewReport(type: "lost" | "found", id: string, decision: "approve" | "reject") {
    setError(null);
    setSuccess(null);
    const reason =
      reasonDrafts[id]?.trim() ||
      (decision === "approve" ? "Approved for campus publication." : "Rejected as spam/duplicate.");
    try {
      await apiRequest(`/api/v1/admin/reports/${type}/${id}/review`, {
        method: "POST",
        body: JSON.stringify({ decision, reason }),
      });
      setSuccess(`Report ${decision === "approve" ? "approved & published" : "rejected"}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Review action failed.");
    }
  }

  async function decideClaim(claimId: string, decision: "approve" | "decline") {
    setError(null);
    setSuccess(null);
    const reason =
      reasonDrafts[claimId]?.trim() ||
      (decision === "approve" ? "Verified by campus admin." : "Insufficient ownership proof.");
    try {
      await apiRequest(`/api/v1/admin/claims/${claimId}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, reason }),
      });
      setSuccess(
        decision === "approve"
          ? "Claim approved."
          : "Claim declined; item returned to Approved/Published.",
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Claim decision failed.");
    }
  }

  async function recordHandover(claimId: string) {
    setError(null);
    setSuccess(null);
    try {
      await apiRequest(`/api/v1/admin/claims/${claimId}/handover`, {
        method: "POST",
        body: JSON.stringify({
          note: reasonDrafts[claimId]?.trim() || "Handed over at KSIT Main Gate Security Desk.",
        }),
      });
      setSuccess("Handover recorded. Report marked Returned to Owner/Closed.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not record handover.");
    }
  }

  async function addCategory(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/admin/categories", {
        method: "POST",
        body: JSON.stringify({ id: newCatId.trim(), name: newCatName.trim(), description: "" }),
      });
      setNewCatId("");
      setNewCatName("");
      setSuccess("Category added.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add category.");
    }
  }

  async function addLocation(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiRequest("/api/v1/admin/locations", {
        method: "POST",
        body: JSON.stringify({
          name: newLocName.trim(),
          area_type: newLocType.trim(),
          description: "KSIT campus area",
        }),
      });
      setNewLocName("");
      setNewLocType("");
      setSuccess("Campus location added.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add location.");
    }
  }

  async function resolveFlag(flagId: string, status: "resolved_action" | "dismissed") {
    setError(null);
    try {
      await apiRequest(`/api/v1/admin/flags/${flagId}/resolve`, {
        method: "POST",
        body: JSON.stringify({ status, resolution_note: "Reviewed by campus admin." }),
      });
      setSuccess("Flag updated.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not resolve flag.");
    }
  }

  if (loading) return <LoadingState message="Loading admin console..." />;

  if (denied) {
    return (
      <div className="mx-auto max-w-xl">
        <PageHeader
          eyebrow="Restricted"
          title="Access denied"
          description="Only authenticated campus administrators with MFA enabled can access the admin console."
        />
        <ErrorBanner message={error || "Admin privileges required (403 Forbidden)."} />
      </div>
    );
  }

  const tabs: { id: Tab; label: string }[] = [
    { id: "review", label: `Review Queue (${pendingLost.length + pendingFound.length})` },
    { id: "claims", label: `Claims (${claims.length})` },
    { id: "catalog", label: "Categories & Locations" },
    { id: "flags", label: `Spam/Flags (${flags.length})` },
    { id: "audit", label: "Audit Log" },
    { id: "analytics", label: "Analytics" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration"
        title="Campus Admin Dashboard"
        description="Review pending reports, decide claims, manage KSIT areas/categories, inspect audit logs, and monitor analytics."
      />
      {error ? <ErrorBanner message={error} /> : null}
      {success ? <SuccessBanner message={success} /> : null}

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Admin sections">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={tab === t.id ? "btn-primary text-xs" : "btn-secondary text-xs"}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "review" ? (
        <div className="space-y-4">
          {pendingLost.length === 0 && pendingFound.length === 0 ? (
            <EmptyState title="Review queue is empty" description="All submitted reports have been reviewed." />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {[...pendingLost.map((r) => ({ ...r, _type: "lost" as const })), ...pendingFound.map((r) => ({ ...r, _type: "found" as const }))].map(
                (r) => (
                  <article key={r.id} className="card space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold uppercase text-slate-500">
                        {r._type} · {r.category}
                      </span>
                      <StatusBadge status={r.status} label={r.status_label} />
                    </div>
                    <h3 className="text-base font-bold text-slate-900">
                      {r.title || r.public_summary}
                    </h3>
                    <p className="text-xs text-slate-600">
                      Area: {r.approx_area_name} · Submitted: {formatDate(r.created_at)}
                    </p>
                    <input
                      className="input text-xs"
                      aria-label={`Review reason for ${r.id}`}
                      placeholder="Reason (required for reject, optional for approve)"
                      value={reasonDrafts[r.id] || ""}
                      onChange={(e) => setReasonDrafts((p) => ({ ...p, [r.id]: e.target.value }))}
                    />
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => reviewReport(r._type, r.id, "approve")}
                        className="btn-primary flex-1 text-xs"
                      >
                        Approve &amp; Publish
                      </button>
                      <button
                        type="button"
                        onClick={() => reviewReport(r._type, r.id, "reject")}
                        className="btn-danger flex-1 text-xs"
                      >
                        Reject
                      </button>
                    </div>
                  </article>
                ),
              )}
            </div>
          )}
        </div>
      ) : null}

      {tab === "claims" ? (
        <div className="space-y-4">
          {claims.length === 0 ? (
            <EmptyState title="No claims yet" description="Claims appear here once owners submit verification answers." />
          ) : (
            claims.map((c) => (
              <article key={c.id} className="card space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-slate-900">
                    {c.lost_title} ↔ {c.found_summary}
                  </h3>
                  <StatusBadge status={c.status} label={c.status_label} />
                </div>
                <p className="text-xs text-slate-600">
                  Attempts: {c.attempt_count}
                  {c.admin_decision_reason ? ` · Last reason: ${c.admin_decision_reason}` : ""}
                </p>
                <input
                  className="input text-xs"
                  aria-label={`Decision reason for claim ${c.id}`}
                  placeholder="Recorded reason / handover desk note"
                  value={reasonDrafts[c.id] || ""}
                  onChange={(e) => setReasonDrafts((p) => ({ ...p, [c.id]: e.target.value }))}
                />
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => decideClaim(c.id, "approve")}
                    className="btn-primary text-xs"
                  >
                    Approve claim
                  </button>
                  <button
                    type="button"
                    onClick={() => decideClaim(c.id, "decline")}
                    className="btn-danger text-xs"
                  >
                    Decline (return to Published)
                  </button>
                  <button
                    type="button"
                    onClick={() => recordHandover(c.id)}
                    className="btn-secondary text-xs"
                  >
                    Record handover (Returned/Closed)
                  </button>
                </div>
              </article>
            ))
          )}
        </div>
      ) : null}

      {tab === "catalog" ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <section className="card space-y-4">
            <h2 className="text-base font-bold text-slate-900">Categories</h2>
            <ul className="divide-y divide-slate-100 text-sm">
              {categories.map((c) => (
                <li key={c.id} className="flex items-center justify-between py-2">
                  <span>
                    <strong>{c.name}</strong> <span className="text-xs text-slate-500">({c.id})</span>
                  </span>
                  <span className="text-xs text-slate-500">{c.is_active ? "Active" : "Inactive"}</span>
                </li>
              ))}
            </ul>
            <form onSubmit={addCategory} className="grid gap-2 sm:grid-cols-3">
              <input
                className="input text-xs"
                placeholder="slug (e.g. books)"
                value={newCatId}
                onChange={(e) => setNewCatId(e.target.value)}
                required
              />
              <input
                className="input text-xs"
                placeholder="Display name"
                value={newCatName}
                onChange={(e) => setNewCatName(e.target.value)}
                required
              />
              <button type="submit" className="btn-primary text-xs">
                Add category
              </button>
            </form>
          </section>

          <section className="card space-y-4">
            <h2 className="text-base font-bold text-slate-900">KSIT Campus Locations</h2>
            <ul className="divide-y divide-slate-100 text-sm">
              {locations.map((loc) => (
                <li key={loc.id} className="flex items-center justify-between py-2">
                  <span>
                    <strong>{loc.name}</strong>{" "}
                    <span className="text-xs text-slate-500">({loc.area_type})</span>
                  </span>
                  <span className="text-xs text-slate-500">{loc.is_active ? "Active" : "Inactive"}</span>
                </li>
              ))}
            </ul>
            <form onSubmit={addLocation} className="grid gap-2 sm:grid-cols-3">
              <input
                className="input text-xs"
                placeholder="Location name"
                value={newLocName}
                onChange={(e) => setNewLocName(e.target.value)}
                required
              />
              <input
                className="input text-xs"
                placeholder="Area type"
                value={newLocType}
                onChange={(e) => setNewLocType(e.target.value)}
                required
              />
              <button type="submit" className="btn-primary text-xs">
                Add location
              </button>
            </form>
          </section>
        </div>
      ) : null}

      {tab === "flags" ? (
        <div className="space-y-3">
          {flags.length === 0 ? (
            <EmptyState title="No open flags" description="No spam or duplicate flags require attention." />
          ) : (
            flags.map((f) => (
              <article key={f.id} className="card flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                <div>
                  <p className="text-xs font-bold uppercase text-rose-700">
                    {f.severity} · {f.target_type}
                  </p>
                  <p className="text-sm font-semibold text-slate-900">{f.reason}</p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => resolveFlag(f.id, "resolved_action")}
                    className="btn-primary text-xs"
                  >
                    Resolve
                  </button>
                  <button
                    type="button"
                    onClick={() => resolveFlag(f.id, "dismissed")}
                    className="btn-secondary text-xs"
                  >
                    Dismiss
                  </button>
                </div>
              </article>
            ))
          )}
        </div>
      ) : null}

      {tab === "audit" ? (
        <section className="card space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-slate-900">Append-Only Audit Log</h2>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                chainValid ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-800"
              }`}
            >
              Hash chain: {chainValid ? "Valid" : "Tampered"}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 pr-3">Action</th>
                  <th className="py-2 pr-3">Role</th>
                  <th className="py-2">Resource</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {auditLogs.map((log) => (
                  <tr key={log.id}>
                    <td className="whitespace-nowrap py-2 pr-3 text-slate-500">
                      {formatDate(log.created_at)}
                    </td>
                    <td className="py-2 pr-3 font-mono font-semibold text-slate-800">{log.action}</td>
                    <td className="py-2 pr-3 text-slate-600">{log.actor_role}</td>
                    <td className="py-2 font-mono text-slate-600">
                      {log.resource_type}:{log.resource_id.slice(0, 8)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {tab === "analytics" && analytics ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="card">
            <p className="text-xs font-semibold text-slate-500">Total lost reports</p>
            <p className="mt-1 text-3xl font-extrabold text-slate-900">{analytics.total_lost_reports}</p>
          </div>
          <div className="card">
            <p className="text-xs font-semibold text-slate-500">Total found reports</p>
            <p className="mt-1 text-3xl font-extrabold text-slate-900">{analytics.total_found_reports}</p>
          </div>
          <div className="card">
            <p className="text-xs font-semibold text-slate-500">Items returned</p>
            <p className="mt-1 text-3xl font-extrabold text-emerald-700">{analytics.returned_count}</p>
          </div>
          <div className="card">
            <p className="text-xs font-semibold text-slate-500">Match rate</p>
            <p className="mt-1 text-3xl font-extrabold text-slate-900">
              {Math.round(analytics.match_rate * 100)}%
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
