"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError } from "@/lib/api";
import { ErrorBanner, PageHeader, SuccessBanner } from "@/components/ui";

export default function SignupPage() {
  const [step, setStep] = useState<"register" | "verify">("register");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [consent, setConsent] = useState(false);
  const [captchaToken, setCaptchaToken] = useState("dev-captcha-token");
  const [otpCode, setOtpCode] = useState("");
  const [debugOtp, setDebugOtp] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(t);
  }, [cooldown]);

  async function onSignup(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    if (!fullName.trim() || !email.trim() || password.length < 10) {
      setError("Enter your name, valid email, and a password of at least 10 characters.");
      return;
    }
    if (!consent) {
      setError("You must accept the privacy consent to create an account.");
      return;
    }
    setLoading(true);
    try {
      const res = await apiRequest<{ message: string; debug_email_otp?: string }>(
        "/api/v1/auth/signup",
        {
          method: "POST",
          body: JSON.stringify({
            email: email.trim(),
            full_name: fullName.trim(),
            phone: phone.trim() || undefined,
            password,
            dpdp_consent: consent,
            marketing_consent: false,
            captcha_token: captchaToken.trim() || "dev-captcha-token",
          }),
        },
      );
      setDebugOtp(res.debug_email_otp || null);
      if (res.debug_email_otp) setOtpCode(res.debug_email_otp);
      setSuccess(res.message);
      setCooldown(60);
      setStep("verify");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed.");
    } finally {
      setLoading(false);
    }
  }

  async function onVerify(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setLoading(true);
    try {
      const res = await apiRequest<{ message: string }>("/api/v1/auth/verify-email", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), otp_code: otpCode.trim() }),
      });
      setSuccess(`${res.message} You can now sign in.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Verification failed.");
    } finally {
      setLoading(false);
    }
  }

  async function onResend() {
    setError(null);
    setSuccess(null);
    setLoading(true);
    try {
      const res = await apiRequest<{ message: string; debug_email_otp?: string }>(
        "/api/v1/auth/verify-email/resend",
        {
          method: "POST",
          body: JSON.stringify({ email: email.trim() }),
        },
      );
      if (res.debug_email_otp) {
        setDebugOtp(res.debug_email_otp);
        setOtpCode(res.debug_email_otp);
      }
      setSuccess(res.message);
      setCooldown(60);
    } catch (err) {
      if (err instanceof ApiError && err.retryAfter) setCooldown(err.retryAfter);
      setError(err instanceof ApiError ? err.message : "Could not resend verification code.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader
        eyebrow="Account"
        title={step === "register" ? "Create account" : "Verify your email"}
        description={
          step === "register"
            ? "Register with your campus or personal email to submit and track lost & found reports."
            : "Enter the 6-digit verification code sent to your email address."
        }
      />

      {step === "register" ? (
        <form onSubmit={onSignup} className="card space-y-4" noValidate>
          {error ? <ErrorBanner message={error} /> : null}
          {success ? <SuccessBanner message={success} /> : null}

          <div>
            <label htmlFor="signup-name" className="label">
              Full name
            </label>
            <input
              id="signup-name"
              required
              className="input"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Demo Student"
            />
          </div>
          <div>
            <label htmlFor="signup-email" className="label">
              Email address
            </label>
            <input
              id="signup-email"
              type="email"
              required
              className="input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.test"
            />
          </div>
          <div>
            <label htmlFor="signup-phone" className="label">
              Phone (optional, encrypted at rest)
            </label>
            <input
              id="signup-phone"
              type="tel"
              className="input"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91..."
            />
          </div>
          <div>
            <label htmlFor="signup-password" className="label">
              Password (min 10 characters)
            </label>
            <input
              id="signup-password"
              type="password"
              required
              minLength={10}
              className="input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="signup-captcha" className="label">
              CAPTCHA token (dev mode)
            </label>
            <input
              id="signup-captcha"
              className="input"
              value={captchaToken}
              onChange={(e) => setCaptchaToken(e.target.value)}
            />
          </div>
          <label className="flex items-start gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 accent-emerald-700"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />
            <span>
              I accept the{" "}
              <Link href="/terms" className="font-semibold text-emerald-700 hover:underline">
                Terms of Use
              </Link>{" "}
              and consent to encrypted storage of my report and verification data under the{" "}
              <Link href="/privacy" className="font-semibold text-emerald-700 hover:underline">
                Privacy Notice
              </Link>{" "}
              (DPDP draft).
            </span>
          </label>
          <button type="submit" disabled={loading} className="btn-primary w-full">
            {loading ? "Creating account..." : "Create account"}
          </button>
          <p className="text-center text-xs text-slate-600">
            Already registered?{" "}
            <Link href="/login" className="font-semibold text-emerald-700 hover:underline">
              Sign in
            </Link>
          </p>
        </form>
      ) : (
        <form onSubmit={onVerify} className="card space-y-4">
          {error ? <ErrorBanner message={error} /> : null}
          {success ? <SuccessBanner message={success} /> : null}
          {debugOtp ? (
            <p className="rounded-lg bg-amber-50 p-2.5 text-xs text-amber-900">
              Dev-mode OTP: <strong>{debugOtp}</strong>
            </p>
          ) : null}
          <div>
            <label htmlFor="verify-otp" className="label">
              6-digit verification code
            </label>
            <input
              id="verify-otp"
              required
              inputMode="numeric"
              className="input"
              value={otpCode}
              onChange={(e) => setOtpCode(e.target.value)}
            />
          </div>
          <button type="submit" disabled={loading} className="btn-primary w-full">
            {loading ? "Verifying..." : "Verify email"}
          </button>
          <button
            type="button"
            disabled={loading || cooldown > 0}
            onClick={onResend}
            className="btn-secondary w-full"
          >
            {cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend verification code"}
          </button>
          <p className="text-center text-xs">
            <Link href="/login" className="font-semibold text-emerald-700 hover:underline">
              Proceed to Sign in
            </Link>
          </p>
        </form>
      )}
    </div>
  );
}
