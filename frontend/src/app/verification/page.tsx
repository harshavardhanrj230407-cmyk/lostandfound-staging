"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { apiRequest, ApiError } from "@/lib/api";
import { ErrorBanner, LoadingState, PageHeader, StatusBadge, SuccessBanner } from "@/components/ui";

interface Question {
  question_id: string;
  prompt: string;
}

interface ClaimView {
  claim_id: string;
  match_id: string;
  status: string;
  status_label?: string;
  attempt_count: number;
  attempts_remaining: number;
  locked_until: string | null;
  questions: Question[];
}

function VerificationContent() {
  const params = useSearchParams();
  const initialClaimId = params.get("claimId") || "";
  const [claimIdInput, setClaimIdInput] = useState(initialClaimId);
  const [claim, setClaim] = useState<ClaimView | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [lockSeconds, setLockSeconds] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resultMsg, setResultMsg] = useState<string | null>(null);

  useEffect(() => {
    if (lockSeconds <= 0) return;
    const t = setInterval(() => setLockSeconds((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, [lockSeconds]);

  useEffect(() => {
    if (initialClaimId) {
      const t = setTimeout(() => {
        void loadClaim(initialClaimId);
      }, 0);
      return () => clearTimeout(t);
    }
  }, [initialClaimId]);

  async function loadClaim(id: string) {
    if (!id.trim()) return;
    setLoading(true);
    setError(null);
    setResultMsg(null);
    try {
      const data = await apiRequest<ClaimView>(`/api/v1/claims/${encodeURIComponent(id.trim())}`);
      setClaim(data);
      if (data.locked_until) {
        const diff = Math.max(0, Math.floor((new Date(data.locked_until).getTime() - Date.now()) / 1000));
        setLockSeconds(diff);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load claim.");
    } finally {
      setLoading(false);
    }
  }

  async function submitAnswers(e: React.FormEvent) {
    e.preventDefault();
    if (!claim) return;
    setLoading(true);
    setError(null);
    setResultMsg(null);
    try {
      const payload = {
        answers: claim.questions.map((q) => ({
          question_id: q.question_id,
          answer: (answers[q.question_id] || "").trim(),
        })),
      };
      const res = await apiRequest<{
        passed: boolean;
        status: string;
        status_label?: string;
        summary: string;
        attempts_remaining: number;
        locked_until: string | null;
      }>(`/api/v1/claims/${claim.claim_id}/verify`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setClaim({
        ...claim,
        status: res.status,
        status_label: res.status_label,
        attempts_remaining: res.attempts_remaining,
        attempt_count: claim.attempt_count + 1,
        locked_until: res.locked_until,
      });
      if (res.locked_until) {
        setLockSeconds(
          Math.max(0, Math.floor((new Date(res.locked_until).getTime() - Date.now()) / 1000)),
        );
      }
      if (res.passed) {
        setResultMsg(
          `Verification passed! ${res.summary} Status: ${res.status_label || res.status}. Next: admin approval.`,
        );
      } else {
        setError(`${res.summary} Attempts remaining: ${res.attempts_remaining}.`);
      }
    } catch (err) {
      if (err instanceof ApiError && err.retryAfter) setLockSeconds(err.retryAfter);
      setError(err instanceof ApiError ? err.message : "Verification submission failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <PageHeader
        eyebrow="Ownership Check"
        title="Claim & Verification"
        description="Answer automated ownership questions generated from encrypted proof. Maximum 3 attempts before a 24-hour lockout."
      />

      <form
        onSubmit={(e) => {
          e.preventDefault();
          loadClaim(claimIdInput);
        }}
        className="card flex flex-col gap-3 sm:flex-row sm:items-end"
      >
        <div className="flex-1">
          <label htmlFor="claim-id-lookup" className="label">
            Claim ID
          </label>
          <input
            id="claim-id-lookup"
            className="input"
            value={claimIdInput}
            onChange={(e) => setClaimIdInput(e.target.value)}
            placeholder="Paste claim ID or open from Possible Matches"
          />
        </div>
        <button type="submit" disabled={loading} className="btn-secondary">
          Load claim
        </button>
      </form>

      {error ? <ErrorBanner message={error} /> : null}
      {resultMsg ? <SuccessBanner message={resultMsg} /> : null}
      {loading ? <LoadingState message="Loading verification questions..." /> : null}

      {claim ? (
        <form onSubmit={submitAnswers} className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <StatusBadge status={claim.status} label={claim.status_label} />
            <span className="text-xs font-semibold text-slate-600">
              Attempts remaining: <strong>{claim.attempts_remaining}</strong>
            </span>
          </div>

          {lockSeconds > 0 ? (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs font-semibold text-rose-800">
              Claim temporarily locked. Time remaining: {Math.floor(lockSeconds / 3600)}h{" "}
              {Math.floor((lockSeconds % 3600) / 60)}m {lockSeconds % 60}s
            </div>
          ) : null}

          {["passed_awaiting_finder", "passed_awaiting_admin", "verified", "handover_scheduled", "returned_closed"].includes(claim.status) ? (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-900">
              Ownership verification is complete for this claim ({claim.status_label || claim.status}).
            </div>
          ) : null}

          <div className="space-y-4">
            {claim.questions.map((q, idx) => (
              <div key={q.question_id}>
                <label htmlFor={`q-${q.question_id}`} className="label">
                  {idx + 1}. {q.prompt}
                </label>
                <input
                  id={`q-${q.question_id}`}
                  required
                  className="input"
                  value={answers[q.question_id] || ""}
                  onChange={(e) =>
                    setAnswers((prev) => ({ ...prev, [q.question_id]: e.target.value }))
                  }
                  disabled={
                    lockSeconds > 0 ||
                    ["passed_awaiting_finder", "passed_awaiting_admin", "verified", "handover_scheduled", "returned_closed"].includes(claim.status)
                  }
                />
              </div>
            ))}
          </div>

          <button
            type="submit"
            disabled={
              loading ||
              lockSeconds > 0 ||
              claim.attempts_remaining === 0 ||
              ["passed_awaiting_finder", "passed_awaiting_admin", "verified", "handover_scheduled", "returned_closed"].includes(claim.status)
            }
            className="btn-primary w-full"
          >
            Submit ownership answers
          </button>
        </form>
      ) : null}
    </div>
  );
}

export default function VerificationPage() {
  return (
    <Suspense fallback={<LoadingState message="Loading claim view..." />}>
      <VerificationContent />
    </Suspense>
  );
}
