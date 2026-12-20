"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Clock } from "lucide-react";
import { apiRequest, ApiError, formatDate } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, StatusBadge } from "@/components/ui";

interface HistoryEntry {
  id: string;
  from_status: string | null;
  from_status_label: string | null;
  to_status: string;
  to_status_label: string;
  actor_role: string;
  reason: string;
  created_at: string;
}

interface HistoryResponse {
  report_type: string;
  report_id: string;
  current_status: string;
  current_status_label: string;
  history: HistoryEntry[];
}

export default function ReportHistoryPage() {
  const params = useParams<{ type: string; id: string }>();
  const reportType = params?.type || "lost";
  const reportId = params?.id || "";
  const [data, setData] = useState<HistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!reportId) return;
    apiRequest<HistoryResponse>(`/api/v1/reports/${reportType}/${reportId}/history`)
      .then(setData)
      .catch((err) =>
        setError(
          err instanceof ApiError && err.status === 401
            ? "Please sign in to view report status history."
            : err instanceof Error
              ? err.message
              : "Could not load status history.",
        ),
      )
      .finally(() => setLoading(false));
  }, [reportType, reportId]);

  if (loading) return <LoadingState message="Loading status history..." />;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        eyebrow="Audit Trail"
        title="Report Status History"
        description={`Every transition recorded with date, actor role, and reason for this ${reportType} report.`}
        actions={
          <Link href="/dashboard" className="btn-secondary">
            Back to dashboard
          </Link>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      {data ? (
        <div className="card space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Report ID
              </p>
              <p className="font-mono text-xs text-slate-700">{data.report_id}</p>
            </div>
            <StatusBadge status={data.current_status} label={data.current_status_label} />
          </div>

          {data.history.length === 0 ? (
            <EmptyState
              title="No history entries yet"
              description="Status transitions will appear here as the report is reviewed and processed."
            />
          ) : (
            <ol className="relative space-y-5 border-l-2 border-emerald-200 pl-6">
              {data.history.map((entry) => (
                <li key={entry.id} className="relative">
                  <span
                    className="absolute -left-[31px] top-1 flex h-4 w-4 items-center justify-center rounded-full bg-emerald-700 text-white"
                    aria-hidden="true"
                  >
                    <Clock className="h-2.5 w-2.5" />
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={entry.to_status} label={entry.to_status_label} />
                    <span className="text-xs font-semibold uppercase text-slate-500">
                      by {entry.actor_role}
                    </span>
                    <span className="text-xs text-slate-500">{formatDate(entry.created_at)}</span>
                  </div>
                  <p className="mt-1.5 text-sm text-slate-800">{entry.reason || "Status updated."}</p>
                  {entry.from_status_label ? (
                    <p className="mt-0.5 text-xs text-slate-500">
                      Previous: {entry.from_status_label}
                    </p>
                  ) : null}
                </li>
              ))}
            </ol>
          )}
        </div>
      ) : null}
    </div>
  );
}
