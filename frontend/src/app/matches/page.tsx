"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiRequest, ApiError } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, StatusBadge } from "@/components/ui";

interface MatchItem {
  match_id: string;
  lost_report_id: string;
  found_report_id: string;
  score_total: number;
  distance_km: number;
  status: string;
  found_summary?: string;
  approx_area_name?: string;
  explanation?: string[] | Record<string, unknown>;
}

export default function MatchesPage() {
  const router = useRouter();
  const [matches, setMatches] = useState<MatchItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [startingId, setStartingId] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<{ matches: MatchItem[] }>("/api/v1/matches/mine")
      .then((res) => setMatches(res.matches))
      .catch((err) =>
        setError(
          err instanceof ApiError && err.status === 401
            ? "Please sign in to view possible matches."
            : err instanceof Error
              ? err.message
              : "Failed to load matches.",
        ),
      )
      .finally(() => setLoading(false));
  }, []);

  async function startClaim(matchId: string) {
    setStartingId(matchId);
    setError(null);
    try {
      const claim = await apiRequest<{ claim_id: string }>("/api/v1/claims/start", {
        method: "POST",
        body: JSON.stringify({ match_id: matchId, captcha_token: "dev-captcha-token" }),
      });
      router.push(`/verification?claimId=${encodeURIComponent(claim.claim_id)}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start claim.");
    } finally {
      setStartingId(null);
    }
  }

  if (loading) return <LoadingState message="Checking possible matches..." />;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Lead Only"
        title="Possible matches"
        description="Matches are leads only. Finder identities, exact holding locations, and private proof details are never revealed here."
      />
      {error ? <ErrorBanner message={error} /> : null}
      {matches.length === 0 ? (
        <EmptyState
          title="No match leads yet"
          description="When an approved lost and found report match on category, text, location, and time, a lead appears here."
          action={
            <Link href="/search" className="btn-secondary">
              Browse approved listings
            </Link>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {matches.map((m) => (
            <article key={m.match_id} className="card space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-extrabold text-emerald-800">
                  {Math.round(m.score_total * 100)}% match lead
                </span>
                <StatusBadge status={m.status} />
              </div>
              <h2 className="text-base font-bold text-slate-900">
                {m.found_summary || "Potential campus match"}
              </h2>
              <p className="text-xs text-slate-600">
                Area: {m.approx_area_name || "Near campus"} · Distance: {m.distance_km.toFixed(2)} km
              </p>
              <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
                <strong>Privacy notice:</strong> This is only a suggested lead. You must answer
                automated ownership questions and receive admin approval before handover.
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={startingId === m.match_id}
                  onClick={() => startClaim(m.match_id)}
                  className="btn-primary"
                >
                  {startingId === m.match_id ? "Starting..." : "Start Claim & Verification"}
                </button>
                <Link href={`/reports/lost/${m.lost_report_id}`} className="btn-secondary">
                  Status history
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
