"use client";

import { useEffect, useState } from "react";
import { apiRequest, ApiError, formatDate } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, StatusBadge } from "@/components/ui";

interface ThreadSummary {
  thread_id: string;
  claim_id: string;
  status: string;
  claim_status: string;
  my_role: string;
}

interface ChatMessage {
  id: string;
  sender_role: string;
  is_mine: boolean;
  message: string;
  created_at: string;
}

interface ThreadDetail {
  thread_id: string;
  claim_id: string;
  status: string;
  my_role: string;
  owner_contact_opt_in: boolean;
  finder_contact_opt_in: boolean;
  contact_shared: boolean;
  counterpart_contact: { full_name: string; email: string; phone: string | null } | null;
  safety_tips: string[];
  messages: ChatMessage[];
}

export default function ChatPage() {
  const [threads, setThreads] = useState<ThreadSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ThreadDetail | null>(null);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<{ threads: ThreadSummary[] }>("/api/v1/chats/mine")
      .then((res) => {
        setThreads(res.threads);
        if (res.threads.length > 0) setSelectedId(res.threads[0].thread_id);
      })
      .catch((err) =>
        setError(
          err instanceof ApiError && err.status === 401
            ? "Please sign in to access encrypted chat."
            : err instanceof Error
              ? err.message
              : "Failed to load chats.",
        ),
      )
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    apiRequest<ThreadDetail>(`/api/v1/chats/${selectedId}`)
      .then(setDetail)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load messages."));
  }, [selectedId]);

  async function sendMessage(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedId || !draft.trim()) return;
    setError(null);
    try {
      await apiRequest(`/api/v1/chats/${selectedId}/messages`, {
        method: "POST",
        body: JSON.stringify({ message: draft.trim() }),
      });
      setDraft("");
      const updated = await apiRequest<ThreadDetail>(`/api/v1/chats/${selectedId}`);
      setDetail(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not send message.");
    }
  }

  async function toggleOptIn() {
    if (!detail || !selectedId) return;
    const mine =
      detail.my_role === "owner" ? detail.owner_contact_opt_in : detail.finder_contact_opt_in;
    try {
      await apiRequest(`/api/v1/chats/${selectedId}/contact-opt-in`, {
        method: "POST",
        body: JSON.stringify({ opt_in: !mine }),
      });
      const updated = await apiRequest<ThreadDetail>(`/api/v1/chats/${selectedId}`);
      setDetail(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update contact preference.");
    }
  }

  if (loading) return <LoadingState message="Loading encrypted chats..." />;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Private Messaging"
        title="Encrypted Chat"
        description="Messages are envelope-encrypted at rest. Contact details are revealed only when both sides opt in."
      />
      {error ? <ErrorBanner message={error} /> : null}
      {threads.length === 0 ? (
        <EmptyState
          title="No active chat threads"
          description="Chat opens automatically once a claim is verified and approved."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          <aside className="card space-y-2">
            <h2 className="text-sm font-bold text-slate-800">Conversations</h2>
            {threads.map((t) => (
              <button
                key={t.thread_id}
                type="button"
                onClick={() => setSelectedId(t.thread_id)}
                className={`w-full rounded-lg border p-3 text-left text-xs transition ${
                  selectedId === t.thread_id
                    ? "border-emerald-300 bg-emerald-50"
                    : "border-slate-200 hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold uppercase text-slate-700">{t.my_role}</span>
                  <StatusBadge status={t.status} />
                </div>
                <p className="mt-1 truncate text-slate-500">Claim: {t.claim_id}</p>
              </button>
            ))}
          </aside>

          <section className="card flex flex-col gap-4 lg:col-span-2">
            {detail ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div>
                    <h2 className="text-sm font-bold text-slate-900">
                      Role: {detail.my_role.toUpperCase()}
                    </h2>
                    <p className="text-xs text-slate-500">
                      Contact shared: {detail.contact_shared ? "Yes (mutual opt-in)" : "No"}
                    </p>
                  </div>
                  <button type="button" onClick={toggleOptIn} className="btn-secondary text-xs">
                    Toggle contact opt-in
                  </button>
                </div>

                {detail.counterpart_contact ? (
                  <div className="rounded-lg bg-emerald-50 p-3 text-xs text-emerald-900">
                    <strong>Shared contact:</strong> {detail.counterpart_contact.full_name} ·{" "}
                    {detail.counterpart_contact.email}
                    {detail.counterpart_contact.phone
                      ? ` · ${detail.counterpart_contact.phone}`
                      : ""}
                  </div>
                ) : null}

                <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                  {detail.messages.length === 0 ? (
                    <p className="text-xs text-slate-500">No messages yet. Say hello safely.</p>
                  ) : (
                    detail.messages.map((m) => (
                      <div
                        key={m.id}
                        className={`rounded-lg p-3 text-sm ${
                          m.is_mine
                            ? "ml-auto max-w-[85%] bg-emerald-700 text-white"
                            : "mr-auto max-w-[85%] bg-slate-100 text-slate-900"
                        }`}
                      >
                        <p>{m.message}</p>
                        <p
                          className={`mt-1 text-[10px] ${m.is_mine ? "text-emerald-100" : "text-slate-500"}`}
                        >
                          {m.sender_role} · {formatDate(m.created_at)}
                        </p>
                      </div>
                    ))
                  )}
                </div>

                <form onSubmit={sendMessage} className="flex gap-2">
                  <input
                    className="input"
                    aria-label="Chat message"
                    placeholder="Coordinate a safe campus desk handover..."
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    disabled={detail.status !== "active"}
                  />
                  <button type="submit" disabled={detail.status !== "active"} className="btn-primary">
                    Send
                  </button>
                </form>
              </>
            ) : null}
          </section>
        </div>
      )}
    </div>
  );
}
