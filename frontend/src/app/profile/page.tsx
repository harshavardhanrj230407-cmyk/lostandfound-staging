"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest, ApiError, formatDate } from "@/lib/api";
import { ErrorBanner, LoadingState, PageHeader, SuccessBanner } from "@/components/ui";

interface ProfileData {
  id: string;
  email: string;
  full_name: string;
  role: string;
  email_verified: boolean;
  phone: string | null;
  phone_verified: boolean;
  address: string | null;
  totp_enabled: boolean;
  dpdp_consent_at: string | null;
  marketing_consent: boolean;
}

export default function ProfilePage() {
  const router = useRouter();
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [address, setAddress] = useState("");
  const [marketingConsent, setMarketingConsent] = useState(false);

  const [mfaSecret, setMfaSecret] = useState<string | null>(null);
  const [mfaUri, setMfaUri] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState("");

  const [phoneInput, setPhoneInput] = useState("");
  const [phoneOtp, setPhoneOtp] = useState("");
  const [debugPhoneOtp, setDebugPhoneOtp] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function loadProfile() {
    try {
      const data = await apiRequest<ProfileData>("/api/v1/profile");
      setProfile(data);
      setFullName(data.full_name);
      setPhone(data.phone || "");
      setPhoneInput(data.phone || "");
      setAddress(data.address || "");
      setMarketingConsent(data.marketing_consent);
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "Please sign in to manage your profile and privacy settings."
          : err instanceof Error
            ? err.message
            : "Failed to load profile.",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const t = setTimeout(() => {
      void loadProfile();
    }, 0);
    return () => clearTimeout(t);
  }, []);

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiRequest<ProfileData>("/api/v1/profile", {
        method: "PATCH",
        body: JSON.stringify({
          full_name: fullName.trim(),
          phone: phone.trim(),
          address: address.trim(),
          marketing_consent: marketingConsent,
        }),
      });
      setProfile(updated);
      setSuccess("Profile updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update profile.");
    }
  }

  async function setupMfa() {
    setError(null);
    setSuccess(null);
    try {
      const res = await apiRequest<{ secret: string; otpauth_uri: string }>(
        "/api/v1/auth/mfa/setup",
        { method: "POST" },
      );
      setMfaSecret(res.secret);
      setMfaUri(res.otpauth_uri);
      setSuccess("Scan the provisioning URI or enter the secret in your authenticator app.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "MFA setup failed.");
    }
  }

  async function enableMfa() {
    setError(null);
    setSuccess(null);
    try {
      await apiRequest("/api/v1/auth/mfa/enable", {
        method: "POST",
        body: JSON.stringify({ code: mfaCode.trim() }),
      });
      setSuccess("TOTP MFA enabled on your account.");
      setMfaSecret(null);
      setMfaCode("");
      await loadProfile();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Invalid TOTP code.");
    }
  }

  async function disableMfa() {
    setError(null);
    setSuccess(null);
    try {
      await apiRequest("/api/v1/auth/mfa/disable", {
        method: "POST",
        body: JSON.stringify({ code: mfaCode.trim() }),
      });
      setSuccess("TOTP MFA disabled.");
      setMfaCode("");
      await loadProfile();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not disable MFA.");
    }
  }

  async function requestPhoneOtp() {
    setError(null);
    setSuccess(null);
    try {
      const res = await apiRequest<{ message: string; debug_phone_otp?: string }>(
        "/api/v1/auth/phone/request-otp",
        { method: "POST", body: JSON.stringify({ phone: phoneInput.trim() }) },
      );
      setDebugPhoneOtp(res.debug_phone_otp || null);
      if (res.debug_phone_otp) setPhoneOtp(res.debug_phone_otp);
      setSuccess(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not send phone OTP.");
    }
  }

  async function verifyPhoneOtp() {
    setError(null);
    setSuccess(null);
    try {
      await apiRequest("/api/v1/auth/phone/verify-otp", {
        method: "POST",
        body: JSON.stringify({ otp_code: phoneOtp.trim() }),
      });
      setSuccess("Phone number verified.");
      await loadProfile();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Phone OTP verification failed.");
    }
  }

  async function exportData() {
    setError(null);
    try {
      const data = await apiRequest("/api/v1/profile/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "findit-personal-data-export.json";
      a.click();
      URL.revokeObjectURL(url);
      setSuccess("Data export downloaded.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Data export failed.");
    }
  }

  async function deleteAccount() {
    if (!window.confirm("Permanently erase your account and all your reports? This cannot be undone.")) {
      return;
    }
    setError(null);
    try {
      await apiRequest("/api/v1/profile", { method: "DELETE" });
      router.push("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete account.");
    }
  }

  if (loading) return <LoadingState message="Loading profile..." />;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        eyebrow="Privacy & Security"
        title="Profile & DPDP Controls"
        description="Manage encrypted personal info, multi-factor authentication, data export, and account erasure."
      />
      {error ? <ErrorBanner message={error} /> : null}
      {success ? <SuccessBanner message={success} /> : null}

      {profile ? (
        <>
          <form onSubmit={saveProfile} className="card space-y-4">
            <h2 className="text-base font-bold text-slate-900">Personal details</h2>
            <p className="text-xs text-slate-600">
              Email: <strong>{profile.email}</strong> (
              {profile.email_verified ? "Verified" : "Unverified"}) · Role:{" "}
              <strong>{profile.role}</strong> · DPDP consent:{" "}
              <strong>{formatDate(profile.dpdp_consent_at)}</strong>
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="prof-name" className="label">
                  Full name
                </label>
                <input
                  id="prof-name"
                  className="input"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="prof-phone" className="label">
                  Phone (encrypted at rest)
                </label>
                <input
                  id="prof-phone"
                  className="input"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              </div>
            </div>
            <div>
              <label htmlFor="prof-addr" className="label">
                Address (encrypted at rest)
              </label>
              <input
                id="prof-addr"
                className="input"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                className="h-4 w-4 accent-emerald-700"
                checked={marketingConsent}
                onChange={(e) => setMarketingConsent(e.target.checked)}
              />
              Optional product/campus notification updates consent
            </label>
            <button type="submit" className="btn-primary">
              Save profile
            </button>
          </form>

          <section className="card space-y-4">
            <h2 className="text-base font-bold text-slate-900">
              Phone OTP Verification ({profile.phone_verified ? "Verified" : "Optional"})
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <input
                className="input"
                aria-label="Phone number for OTP"
                placeholder="+919876543210"
                value={phoneInput}
                onChange={(e) => setPhoneInput(e.target.value)}
              />
              <button type="button" onClick={requestPhoneOtp} className="btn-secondary">
                Send phone OTP
              </button>
            </div>
            {debugPhoneOtp ? (
              <p className="text-xs text-amber-800">
                Mock SMS OTP (dev mode): <strong>{debugPhoneOtp}</strong>
              </p>
            ) : null}
            <div className="grid gap-3 sm:grid-cols-2">
              <input
                className="input"
                aria-label="Phone OTP code"
                placeholder="6-digit OTP"
                value={phoneOtp}
                onChange={(e) => setPhoneOtp(e.target.value)}
              />
              <button type="button" onClick={verifyPhoneOtp} className="btn-primary">
                Verify phone OTP
              </button>
            </div>
          </section>

          <section className="card space-y-4">
            <h2 className="text-base font-bold text-slate-900">
              Two-Factor Authentication (TOTP MFA):{" "}
              <span className={profile.totp_enabled ? "text-emerald-700" : "text-slate-500"}>
                {profile.totp_enabled ? "Enabled" : "Not enabled"}
              </span>
            </h2>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={setupMfa} className="btn-secondary">
                Start MFA setup
              </button>
            </div>
            {mfaSecret ? (
              <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-700">
                <p>
                  Secret: <code className="font-mono font-bold">{mfaSecret}</code>
                </p>
                {mfaUri ? <p className="mt-1 break-all text-slate-500">{mfaUri}</p> : null}
              </div>
            ) : null}
            <div className="flex flex-wrap gap-2">
              <input
                className="input max-w-xs"
                aria-label="6-digit TOTP code"
                placeholder="6-digit TOTP code"
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
              />
              <button type="button" onClick={enableMfa} className="btn-primary">
                Enable MFA
              </button>
              {profile.totp_enabled && profile.role !== "admin" ? (
                <button type="button" onClick={disableMfa} className="btn-danger">
                  Disable MFA
                </button>
              ) : null}
            </div>
          </section>

          <section className="card space-y-4">
            <h2 className="text-base font-bold text-slate-900">DPDP Privacy Actions</h2>
            <div className="flex flex-wrap gap-3">
              <button type="button" onClick={exportData} className="btn-secondary">
                Download my data (JSON)
              </button>
              <button type="button" onClick={deleteAccount} className="btn-danger">
                Delete account &amp; erase data
              </button>
            </div>
          </section>
        </>
      ) : null}
    </div>
  );
}
