"use client";

import { useEffect, useState } from "react";
import { apiRequest, ApiError, API_BASE } from "@/lib/api";
import { ErrorBanner, LoadingState, PageHeader } from "@/components/ui";

interface CohortMetrics {
  cohort: string;
  lost_reports: number;
  found_reports: number;
  matches_generated: number;
  successful_recoveries: number;
  avg_time_to_recovery_hours: number | null;
  false_match_rate: number | null;
  avg_satisfaction: number | null;
  rating_count: number;
}

function CohortCard({ title, note, data }: { title: string; note: string; data: CohortMetrics }) {
  return (
    <section className="card space-y-4">
      <div>
        <h2 className="text-base font-bold text-slate-900">{title}</h2>
        <p className="text-xs text-slate-600">{note}</p>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">Lost reports</p>
          <p className="text-xl font-extrabold text-slate-900">{data.lost_reports}</p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">Found reports</p>
          <p className="text-xl font-extrabold text-slate-900">{data.found_reports}</p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">Matches generated</p>
          <p className="text-xl font-extrabold text-slate-900">{data.matches_generated}</p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">Recoveries</p>
          <p className="text-xl font-extrabold text-emerald-700">{data.successful_recoveries}</p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">Avg recovery time (h)</p>
          <p className="text-lg font-bold text-slate-900">
            {data.avg_time_to_recovery_hours ?? "—"}
          </p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">False match rate</p>
          <p className="text-lg font-bold text-slate-900">
            {data.false_match_rate !== null ? `${(data.false_match_rate * 100).toFixed(1)}%` : "—"}
          </p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">Avg satisfaction (1–5)</p>
          <p className="text-lg font-bold text-slate-900">{data.avg_satisfaction ?? "—"}</p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-xs text-slate-500">Ratings count</p>
          <p className="text-lg font-bold text-slate-900">{data.rating_count}</p>
        </div>
      </div>
    </section>
  );
}

export default function PilotMetricsPage() {
  const [metrics, setMetrics] = useState<{
    pilot_real: CohortMetrics;
    demo_seed: CohortMetrics;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<{ pilot_real: CohortMetrics; demo_seed: CohortMetrics }>(
      "/api/v1/admin/pilot/metrics",
    )
      .then(setMetrics)
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : "Admin MFA access required.");
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingState message="Loading pilot metrics..." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <PageHeader
          eyebrow="Pilot Analytics"
          title="Bengaluru Pilot Metrics"
          description="Live database metrics with strict separation between real pilot records and @example.test demo/seed data."
        />
        {metrics ? (
          <a
            href={`${API_BASE}/api/v1/admin/pilot/metrics.csv`}
            className="btn-secondary"
            download="findit_pilot_metrics.csv"
          >
            Export CSV
          </a>
        ) : null}
      </div>

      {error ? <ErrorBanner message={error} /> : null}
      {metrics ? (
        <div className="space-y-5">
          <CohortCard
            title="Real Pilot Cohort (excluding @example.test)"
            note="Real opt-in Bengaluru pilot users only. Shows '—' when no records exist yet."
            data={metrics.pilot_real}
          />
          <CohortCard
            title="Demo / Seed Cohort (@example.test)"
            note="Synthetic demo and automated test data kept completely separate from pilot results."
            data={metrics.demo_seed}
          />
        </div>
      ) : null}
    </div>
  );
}
