"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Building2, ShieldCheck } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, SuccessBanner } from "@/components/ui";

interface PublicVenue {
  id: string;
  legal_name: string;
  venue_type: string;
  city: string;
  locality_id: string | null;
  hours: string;
  handover_instructions: string;
  verified: boolean;
}

interface LocalityOption {
  id: string;
  name: string;
}

const VENUE_TYPES = [
  { value: "railway_metro", label: "Railway / Metro station" },
  { value: "bus_terminal", label: "Bus terminal" },
  { value: "mall", label: "Shopping mall" },
  { value: "college", label: "College / University" },
  { value: "restaurant", label: "Restaurant / Cafe" },
  { value: "hotel", label: "Hotel" },
  { value: "office", label: "Office / Tech park" },
  { value: "event_organiser", label: "Event organiser" },
  { value: "other", label: "Other" },
];

export default function VenuesPage() {
  const [venues, setVenues] = useState<PublicVenue[]>([]);
  const [localities, setLocalities] = useState<LocalityOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);

  const [legalName, setLegalName] = useState("");
  const [venueType, setVenueType] = useState("mall");
  const [address, setAddress] = useState("");
  const [localityId, setLocalityId] = useState("blr-jayanagar");
  const [officialEmail, setOfficialEmail] = useState("");
  const [officialPhone, setOfficialPhone] = useState("");
  const [website, setWebsite] = useState("");
  const [regRef, setRegRef] = useState("");
  const [hours, setHours] = useState("09:00 - 20:00");
  const [instructions, setInstructions] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiRequest<{ venues: PublicVenue[] }>("/api/v1/venues/public"),
      apiRequest<{ localities: LocalityOption[] }>("/api/v1/localities?region_id=bengaluru"),
    ])
      .then(([v, l]) => {
        setVenues(v.venues);
        setLocalities(l.localities);
      })
      .catch(() => {
        setError("Could not load verified venues.");
      })
      .finally(() => setLoading(false));
  }, []);

  async function onSubmitVenue(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const res = await apiRequest<{
        id: string;
        verification_status: string;
        duplicate_flag: boolean;
      }>("/api/v1/venues/register", {
        method: "POST",
        body: JSON.stringify({
          legal_name: legalName.trim(),
          venue_type: venueType,
          address: address.trim(),
          locality_id: localityId,
          city: "Bengaluru",
          state: "Karnataka",
          country: "India",
          latitude: 12.9716,
          longitude: 77.5946,
          official_email: officialEmail.trim(),
          official_phone: officialPhone.trim() || undefined,
          website: website.trim() || undefined,
          registration_ref: regRef.trim() || undefined,
          hours: hours.trim(),
          handover_instructions: instructions.trim(),
          captcha_token: "dev-captcha-token",
        }),
      });
      setSuccess(
        `Venue registration submitted (status: ${res.verification_status}).` +
          (res.duplicate_flag
            ? " Flagged for extra manual review by platform admins."
            : " A platform admin must verify your venue before venue tools are unlocked."),
      );
      setShowForm(false);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Sign in first to register a venue for verification.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <PageHeader
          eyebrow="City Network · Bengaluru"
          title="Verified Lost & Found Venues"
          description="Metro stations, bus terminals, malls, colleges, offices, and event counters verified by platform admins for safe handovers."
        />
        <div className="flex gap-2">
          <Link href="/venue-dashboard" className="btn-secondary">
            Venue Dashboard
          </Link>
          <button
            type="button"
            onClick={() => setShowForm((s) => !s)}
            className="btn-primary gap-1.5"
          >
            <Building2 className="h-4 w-4" aria-hidden="true" />
            {showForm ? "Close form" : "Register a Venue"}
          </button>
        </div>
      </div>

      {error ? <ErrorBanner message={error} /> : null}
      {success ? <SuccessBanner message={success} /> : null}

      {showForm ? (
        <form onSubmit={onSubmitVenue} className="card space-y-4">
          <h2 className="text-base font-bold text-slate-900">Register venue for verification</h2>
          <p className="text-xs text-slate-600">
            Venue accounts have zero venue powers until verified by a Platform Admin (official email
            domain, document review, and callback confirmation).
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="v-name" className="label">
                Legal / Official name *
              </label>
              <input
                id="v-name"
                required
                className="input"
                value={legalName}
                onChange={(e) => setLegalName(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="v-type" className="label">
                Venue type *
              </label>
              <select
                id="v-type"
                className="input"
                value={venueType}
                onChange={(e) => setVenueType(e.target.value)}
              >
                {VENUE_TYPES.map((vt) => (
                  <option key={vt.value} value={vt.value}>
                    {vt.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="v-locality" className="label">
                Locality
              </label>
              <select
                id="v-locality"
                className="input"
                value={localityId}
                onChange={(e) => setLocalityId(e.target.value)}
              >
                {localities.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="v-email" className="label">
                Official email *
              </label>
              <input
                id="v-email"
                type="email"
                required
                className="input"
                value={officialEmail}
                onChange={(e) => setOfficialEmail(e.target.value)}
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="v-addr" className="label">
                Street address *
              </label>
              <input
                id="v-addr"
                required
                className="input"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="v-phone" className="label">
                Official phone (optional, private)
              </label>
              <input
                id="v-phone"
                className="input"
                value={officialPhone}
                onChange={(e) => setOfficialPhone(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="v-ref" className="label">
                Registration / Authorisation ref
              </label>
              <input
                id="v-ref"
                className="input"
                value={regRef}
                onChange={(e) => setRegRef(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="v-web" className="label">
                Website
              </label>
              <input
                id="v-web"
                className="input"
                value={website}
                onChange={(e) => setWebsite(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="v-hours" className="label">
                Operating hours
              </label>
              <input
                id="v-hours"
                className="input"
                value={hours}
                onChange={(e) => setHours(e.target.value)}
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="v-inst" className="label">
                Public handover instructions
              </label>
              <input
                id="v-inst"
                className="input"
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                placeholder="e.g. Visit Ground Floor Help Desk with your 6-digit handover code."
              />
            </div>
          </div>
          <button type="submit" disabled={submitting} className="btn-primary">
            {submitting ? "Submitting..." : "Submit for verification"}
          </button>
        </form>
      ) : null}

      {loading ? (
        <LoadingState message="Loading verified venues..." />
      ) : venues.length === 0 ? (
        <EmptyState
          title="No verified venues published yet"
          description="Organizations such as metro stations, malls, colleges, and offices can register above for manual verification."
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {venues.map((v) => (
            <article key={v.id} className="card space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  {v.venue_type.replace(/_/g, " ")}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  Verified
                </span>
              </div>
              <h3 className="text-base font-bold text-slate-900">{v.legal_name}</h3>
              <p className="text-xs text-slate-600">{v.city}</p>
              {v.hours ? <p className="text-xs text-slate-500">Hours: {v.hours}</p> : null}
              <Link
                href={`/venues/${v.id}`}
                className="inline-block text-xs font-semibold text-emerald-700 hover:underline"
              >
                View public venue profile →
              </Link>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
