"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, SuccessBanner } from "@/components/ui";

interface NotificationItem {
  id: string;
  kind: string;
  title: string;
  body: string;
  link_path: string | null;
  read_at: string | null;
  created_at: string;
}

interface Prefs {
  email_match_leads: boolean;
  email_claims: boolean;
  email_handover: boolean;
  web_push_enabled: boolean;
}

export default function NotificationsPage() {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [prefs, setPrefs] = useState<Prefs>({
    email_match_leads: true,
    email_claims: true,
    email_handover: true,
    web_push_enabled: false,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiRequest<{ notifications: NotificationItem[] }>("/api/v1/notifications"),
      apiRequest<Prefs>("/api/v1/notifications/preferences"),
    ])
      .then(([n, p]) => {
        setItems(n.notifications);
        setPrefs(p);
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : "Sign in to view notifications.");
      })
      .finally(() => setLoading(false));
  }, []);

  async function markRead(id: string) {
    try {
      await apiRequest(`/api/v1/notifications/${id}/read`, { method: "POST" });
      setItems((prev) =>
        prev.map((it) => (it.id === id ? { ...it, read_at: new Date().toISOString() } : it)),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not mark notification read.");
    }
  }

  async function savePrefs(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await apiRequest("/api/v1/notifications/preferences", {
        method: "PUT",
        body: JSON.stringify(prefs),
      });
      setSuccess("Notification preferences saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save preferences.");
    }
  }

  if (loading) return <LoadingState message="Loading notifications..." />;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        eyebrow="Updates"
        title="Notification Centre"
        description="Minimal, privacy-safe updates for potential matches, claims, and handovers. No contact details or private proof ever appear in notifications."
      />

      {error ? <ErrorBanner message={error} /> : null}
      {success ? <SuccessBanner message={success} /> : null}

      <section className="space-y-3">
        <h2 className="text-base font-bold text-slate-900">Recent notifications</h2>
        {items.length === 0 ? (
          <EmptyState
            title="No notifications yet"
            description="When a possible match, claim update, or handover event occurs, it will appear here."
          />
        ) : (
          items.map((n) => (
            <article
              key={n.id}
              className={`card flex flex-wrap items-start justify-between gap-3 ${
                n.read_at ? "opacity-75" : "border-emerald-200 bg-emerald-50/40"
              }`}
            >
              <div className="space-y-1">
                <p className="text-sm font-bold text-slate-900">{n.title}</p>
                <p className="text-xs text-slate-700">{n.body}</p>
                {n.link_path ? (
                  <Link
                    href={n.link_path}
                    className="inline-block text-xs font-semibold text-emerald-700 hover:underline"
                  >
                    Open details →
                  </Link>
                ) : null}
              </div>
              {!n.read_at ? (
                <button
                  type="button"
                  onClick={() => markRead(n.id)}
                  className="btn-secondary text-xs"
                >
                  Mark read
                </button>
              ) : (
                <span className="text-xs text-slate-500">Read</span>
              )}
            </article>
          ))
        )}
      </section>

      <form onSubmit={savePrefs} className="card space-y-3">
        <h2 className="text-base font-bold text-slate-900">Email &amp; alert preferences</h2>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={prefs.email_match_leads}
            onChange={(e) => setPrefs((p) => ({ ...p, email_match_leads: e.target.checked }))}
          />
          Email me when a potential match lead is detected
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={prefs.email_claims}
            onChange={(e) => setPrefs((p) => ({ ...p, email_claims: e.target.checked }))}
          />
          Email me on claim submission, approval, or rejection
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={prefs.email_handover}
            onChange={(e) => setPrefs((p) => ({ ...p, email_handover: e.target.checked }))}
          />
          Email me on handover confirmation
        </label>
        <button type="submit" className="btn-primary">
          Save preferences
        </button>
      </form>
    </div>
  );
}
