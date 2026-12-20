"use client";

import { useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { ErrorBanner, PageHeader, SuccessBanner } from "@/components/ui";

interface SafeSpot {
  name: string;
  type: string;
}

export default function HandoverPage() {
  const [spots, setSpots] = useState<SafeSpot[]>([]);
  const [tips, setTips] = useState<string[]>([]);
  const [claimId, setClaimId] = useState("");
  const [spot, setSpot] = useState("Campus / Office Main Gate Security Office");
  const [generatedCode, setGeneratedCode] = useState<string | null>(null);
  const [expiresAt, setExpiresAt] = useState<string | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const [confirmCode, setConfirmCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<{ recommended_spots: SafeSpot[]; safety_tips: string[] }>(
      "/api/v1/handovers/safe-spots",
    )
      .then((res) => {
        setSpots(res.recommended_spots);
        setTips(res.safety_tips);
        if (res.recommended_spots.length > 0) setSpot(res.recommended_spots[0].name);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!expiresAt) return;
    const tick = () => {
      setSecondsLeft(Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000)));
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [expiresAt]);

  async function generateCode(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    if (!claimId.trim()) {
      setError("Enter a verified Claim ID.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiRequest<{
        handover_code: string;
        expires_at: string;
        recommended_spot: string;
      }>(`/api/v1/claims/${encodeURIComponent(claimId.trim())}/handover/generate`, {
        method: "POST",
        body: JSON.stringify({ recommended_spot: spot }),
      });
      setGeneratedCode(res.handover_code);
      setExpiresAt(res.expires_at);
      setSuccess(`One-time code generated for handover at ${res.recommended_spot}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not generate handover code.");
    } finally {
      setLoading(false);
    }
  }

  async function confirmHandover(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    if (!claimId.trim() || !/^\d{6}$/.test(confirmCode.trim())) {
      setError("Enter a valid Claim ID and 6-digit handover code.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiRequest<{ status: string }>(
        `/api/v1/claims/${encodeURIComponent(claimId.trim())}/handover/confirm`,
        {
          method: "POST",
          body: JSON.stringify({ code: confirmCode.trim() }),
        },
      );
      setSuccess(`Item handover confirmed! Final status: ${res.status}.`);
      setConfirmCode("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not confirm handover.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Safe Return"
        title="Handover & one-time code"
        description="Meet in a well-lit public campus location and share the 6-digit code only after inspecting your item."
      />

      {error ? <ErrorBanner message={error} /> : null}
      {success ? <SuccessBanner message={success} /> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <form onSubmit={generateCode} className="card space-y-4">
          <h2 className="text-base font-bold text-slate-900">Owner: Generate 6-digit code</h2>
          <div>
            <label htmlFor="ho-claim-id" className="label">
              Verified Claim ID
            </label>
            <input
              id="ho-claim-id"
              className="input"
              value={claimId}
              onChange={(e) => setClaimId(e.target.value)}
              placeholder="Paste verified claim ID"
            />
          </div>
          <div>
            <label htmlFor="ho-spot" className="label">
              Recommended safe spot
            </label>
            <select
              id="ho-spot"
              className="input"
              value={spot}
              onChange={(e) => setSpot(e.target.value)}
            >
              {spots.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>
          <button type="submit" disabled={loading} className="btn-primary w-full">
            Generate handover code
          </button>

          {generatedCode ? (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-center">
              <p className="text-xs font-semibold uppercase tracking-wide text-emerald-800">
                One-time handover code
              </p>
              <p className="mt-1 font-mono text-3xl font-extrabold tracking-widest text-emerald-950">
                {generatedCode}
              </p>
              <p className="mt-1 text-xs text-emerald-800">
                Expires in {Math.floor(secondsLeft / 3600)}h{" "}
                {Math.floor((secondsLeft % 3600) / 60)}m {secondsLeft % 60}s
              </p>
            </div>
          ) : null}
        </form>

        <form onSubmit={confirmHandover} className="card space-y-4">
          <h2 className="text-base font-bold text-slate-900">Finder: Confirm return</h2>
          <p className="text-xs text-slate-600">
            Enter the 6-digit code shared by the verified owner at the time of handover to close the
            report.
          </p>
          <div>
            <label htmlFor="ho-confirm-code" className="label">
              6-digit handover code
            </label>
            <input
              id="ho-confirm-code"
              inputMode="numeric"
              maxLength={6}
              className="input font-mono"
              value={confirmCode}
              onChange={(e) => setConfirmCode(e.target.value)}
              placeholder="000000"
            />
          </div>
          <button type="submit" disabled={loading} className="btn-secondary w-full">
            Confirm item returned
          </button>
        </form>
      </div>

      <section className="card">
        <div className="mb-3 flex items-center gap-2">
          <ShieldAlert className="h-5 w-5 text-amber-600" aria-hidden="true" />
          <h2 className="text-base font-bold text-slate-900">Safety Tips</h2>
        </div>
        <ul className="list-disc space-y-1.5 pl-5 text-sm text-slate-700">
          {tips.map((tip) => (
            <li key={tip}>{tip}</li>
          ))}
        </ul>
      </section>
    </div>
  );
}
