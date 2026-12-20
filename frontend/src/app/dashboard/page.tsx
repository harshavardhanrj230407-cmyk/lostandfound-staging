"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError, formatDate, UserSummary } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, StatusBadge } from "@/components/ui";

interface MyLost {
  id: string;
  category: string;
  title: string;
  approx_area_name: string;
  lost_at: string;
  status: string;
}

interface MyFound {
  id: string;
  category: string;
  public_summary: string;
  approx_area_name: string;
  found_at: string;
  status: string;
}

export default function DashboardPage() {
  const [user, setUser] = useState<UserSummary | null>(null);
  const [lost, setLost] = useState<MyLost[]>([]);
  const [found, setFound] = useState<MyFound[]>([]);
  const [matchCount, setMatchCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const [me, reports, matches] = await Promise.all([
          apiRequest<UserSummary>("/api/v1/auth/me"),
          apiRequest<{ lost_reports: MyLost[]; found_reports: MyFound[] }>("/api/v1/reports/mine"),
          apiRequest<{ matches: unknown[] }>("/api/v1/matches/mine"),
        ]);
        if (!active) return;
        setUser(me);
        setLost(reports.lost_reports);
        setFound(reports.found_reports);
        setMatchCount(matches.matches.length);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError && err.status === 401
            ? "Please sign in to view your dashboard."
            : err instanceof Error
              ? err.message
              : "Failed to load dashboard.",
        );
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  if (loading) return <LoadingState message="Loading your dashboard..." />;

  if (error) {
    return (
      <div>
        <PageHeader eyebrow="Dashboard" title="Your FindIt workspace" />
        <ErrorBanner message={error} />
        <Link href="/login" className="btn-primary">
          Sign in
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Dashboard"
        title={`Welcome, ${user?.full_name ?? "Member"}`}
        description="Track your submitted campus reports, check match leads, and inspect status histories."
        actions={
          <>
            <Link href="/report-lost" className="btn-primary">
              Report Lost
            </Link>
            <Link href="/report-found" className="btn-secondary">
              Report Found
            </Link>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="card">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Lost reports
          </p>
          <p className="mt-1 text-3xl font-extrabold text-slate-900">{lost.length}</p>
        </div>
        <div className="card">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Found reports
          </p>
          <p className="mt-1 text-3xl font-extrabold text-slate-900">{found.length}</p>
        </div>
        <div className="card">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Match leads
          </p>
          <p className="mt-1 text-3xl font-extrabold text-emerald-700">{matchCount}</p>
          <Link href="/matches" className="mt-2 inline-block text-xs font-semibold text-emerald-700 hover:underline">
            View leads →
          </Link>
        </div>
      </div>

      <section className="space-y-3">
        <h2 className="text-lg font-bold text-slate-900">My Lost Reports</h2>
        {lost.length === 0 ? (
          <EmptyState
            title="No lost reports yet"
            description="Report a misplaced item so our matching engine and campus desk can help find it."
            action={
              <Link href="/report-lost" className="btn-primary">
                Report Lost Item
              </Link>
            }
          />
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {lost.map((r) => (
              <article key={r.id} className="card flex flex-col justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                      {r.category}
                    </span>
                    <StatusBadge status={r.status} />
                  </div>
                  <h3 className="mt-2 text-base font-bold text-slate-900">{r.title}</h3>
                  <p className="mt-1 text-xs text-slate-600">
                    Area: {r.approx_area_name} · Lost: {formatDate(r.lost_at)}
                  </p>
                </div>
                <Link
                  href={`/reports/lost/${r.id}`}
                  className="text-xs font-semibold text-emerald-700 hover:underline"
                >
                  View status history →
                </Link>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-bold text-slate-900">My Found Reports</h2>
        {found.length === 0 ? (
          <EmptyState
            title="No found reports yet"
            description="Found something on campus? Submit it privately with safe inspection notes."
            action={
              <Link href="/report-found" className="btn-secondary">
                Report Found Item
              </Link>
            }
          />
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {found.map((r) => (
              <article key={r.id} className="card flex flex-col justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                      {r.category}
                    </span>
                    <StatusBadge status={r.status} />
                  </div>
                  <h3 className="mt-2 text-base font-bold text-slate-900">{r.public_summary}</h3>
                  <p className="mt-1 text-xs text-slate-600">
                    Area: {r.approx_area_name} · Found: {formatDate(r.found_at)}
                  </p>
                </div>
                <Link
                  href={`/reports/found/${r.id}`}
                  className="text-xs font-semibold text-emerald-700 hover:underline"
                >
                  View status history →
                </Link>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
