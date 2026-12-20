"use client";

import { useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";
import { ErrorBanner, PageHeader, SuccessBanner } from "@/components/ui";

export default function AnonymousSurveyPage() {
  const enabled = process.env.NEXT_PUBLIC_ENABLE_SURVEY === "true";
  const [ageBand, setAgeBand] = useState("18-24");
  const [role, setRole] = useState("Student");
  const [city, setCity] = useState("Bengaluru");
  const [lostRecently, setLostRecently] = useState("Yes");
  const [wouldUse, setWouldUse] = useState("Probably yes");
  const [trust, setTrust] = useState(3);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  if (!enabled) {
    return (
      <div className="mx-auto max-w-xl space-y-4">
        <PageHeader
          eyebrow="User Research"
          title="Anonymous Survey"
          description="This optional in-app survey is currently disabled. Set NEXT_PUBLIC_ENABLE_SURVEY=true and FINDIT_ENABLE_ANONYMOUS_SURVEY=true to open it."
        />
      </div>
    );
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await apiRequest("/api/v1/survey/anonymous", {
        method: "POST",
        body: JSON.stringify({
          age_band: ageBand,
          primary_role: role,
          city,
          lost_item_recently: lostRecently,
          would_use_findit: wouldUse,
          trust_strangers: trust,
        }),
      });
      setSuccess("Thank you — your anonymous response has been recorded.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit survey.");
    }
  }

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <PageHeader
        eyebrow="Anonymous Survey"
        title="Bengaluru Lost & Found Research"
        description="Voluntary and anonymous. Do not enter your name, email, phone number, or home address."
      />
      <form onSubmit={onSubmit} className="card space-y-4">
        {error ? <ErrorBanner message={error} /> : null}
        {success ? <SuccessBanner message={success} /> : null}
        <select className="input" value={ageBand} onChange={(e) => setAgeBand(e.target.value)} aria-label="Age band">
          <option value="Under 18">Under 18</option>
          <option value="18-24">18–24</option>
          <option value="25-34">25–34</option>
          <option value="35-44">35–44</option>
          <option value="45+">45+</option>
        </select>
        <select className="input" value={role} onChange={(e) => setRole(e.target.value)} aria-label="Primary role">
          <option value="Student">Student</option>
          <option value="Working professional">Working professional</option>
          <option value="Commuter">Commuter</option>
          <option value="Venue staff">Retail / Venue staff</option>
          <option value="Other">Other</option>
        </select>
        <input className="input" value={city} onChange={(e) => setCity(e.target.value)} aria-label="City" />
        <select className="input" value={lostRecently} onChange={(e) => setLostRecently(e.target.value)} aria-label="Lost item in past 12 months">
          <option value="Yes">Lost an item in past 12 months: Yes</option>
          <option value="No">Lost an item in past 12 months: No</option>
        </select>
        <select className="input" value={wouldUse} onChange={(e) => setWouldUse(e.target.value)} aria-label="Would use FindIt">
          <option value="Definitely yes">Definitely yes</option>
          <option value="Probably yes">Probably yes</option>
          <option value="Unsure">Unsure</option>
          <option value="Probably no">Probably no</option>
          <option value="Definitely no">Definitely no</option>
        </select>
        <select className="input" value={trust} onChange={(e) => setTrust(Number(e.target.value))} aria-label="Trust in strangers">
          {[1, 2, 3, 4, 5].map((n) => (
            <option key={n} value={n}>Trust in strangers: {n}/5</option>
          ))}
        </select>
        <button type="submit" className="btn-primary w-full">Submit anonymous response</button>
      </form>
    </div>
  );
}
