"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiRequest, ApiError } from "@/lib/api";
import { ErrorBanner, PageHeader, SuccessBanner } from "@/components/ui";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [mfaRequired, setMfaRequired] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setInfo(null);
    if (!email.trim() || !password) {
      setError("Please enter both email and password.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiRequest<{
        user: { role: string };
        requires_mfa_enrollment?: boolean;
      }>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: email.trim(),
          password,
          totp_code: totpCode.trim() || undefined,
        }),
      });
      if (res.requires_mfa_enrollment) {
        setInfo("Admin account requires MFA setup. Redirecting to Profile...");
        router.push("/profile");
      } else {
        router.push(res.user.role === "admin" ? "/admin" : "/dashboard");
      }
      router.refresh();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.mfaRequired) setMfaRequired(true);
        setError(err.message);
      } else {
        setError("Unable to sign in right now. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader
        eyebrow="Account"
        title="Sign in"
        description="Access your reports, matches, claims, and status history using secure cookie sessions."
      />
      <form onSubmit={onSubmit} className="card space-y-4" noValidate>
        {error ? <ErrorBanner message={error} /> : null}
        {info ? <SuccessBanner message={info} /> : null}

        <div>
          <label htmlFor="login-email" className="label">
            Email address
          </label>
          <input
            id="login-email"
            type="email"
            autoComplete="email"
            required
            className="input"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="student@example.test"
          />
        </div>

        <div>
          <label htmlFor="login-password" className="label">
            Password
          </label>
          <input
            id="login-password"
            type="password"
            autoComplete="current-password"
            required
            className="input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>

        <div>
          <label htmlFor="login-totp" className="label">
            TOTP MFA code {mfaRequired ? "(required)" : "(optional unless enabled)"}
          </label>
          <input
            id="login-totp"
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            className="input"
            value={totpCode}
            onChange={(e) => setTotpCode(e.target.value)}
            placeholder="6-digit authenticator code"
          />
        </div>

        <button type="submit" disabled={loading} className="btn-primary w-full">
          {loading ? "Signing in..." : "Sign in"}
        </button>

        <p className="text-center text-xs text-slate-600">
          New to FindIt?{" "}
          <Link href="/signup" className="font-semibold text-emerald-700 hover:underline">
            Create an account
          </Link>
        </p>
      </form>
    </div>
  );
}
