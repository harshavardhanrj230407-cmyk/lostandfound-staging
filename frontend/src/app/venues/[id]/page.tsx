"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { ErrorBanner, LoadingState, PageHeader } from "@/components/ui";

interface PublicVenueDetail {
  id: string;
  legal_name: string;
  venue_type: string;
  city: string;
  state: string;
  country: string;
  hours: string;
  handover_instructions: string;
  verified_at: string | null;
}

export default function VenueProfilePage() {
  const params = useParams<{ id: string }>();
  const [venue, setVenue] = useState<PublicVenueDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!params?.id) return;
    apiRequest<PublicVenueDetail>(`/api/v1/venues/${encodeURIComponent(params.id)}/public`)
      .then(setVenue)
      .catch(() => setError("Verified venue not found."))
      .finally(() => setLoading(false));
  }, [params?.id]);

  if (loading) return <LoadingState message="Loading venue profile..." />;
  if (error || !venue) {
    return (
      <div className="space-y-4">
        <ErrorBanner message={error || "Venue not found."} />
        <Link href="/venues" className="btn-secondary">
          Back to venues
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <PageHeader
        eyebrow={venue.venue_type.replace(/_/g, " ")}
        title={venue.legal_name}
        description={`${venue.city}, ${venue.state}, ${venue.country}`}
      />
      <div className="card space-y-4 text-sm text-slate-700">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800">
          <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          Verified Drop-off Venue
        </span>
        {venue.hours ? (
          <div>
            <h2 className="text-xs font-bold uppercase text-slate-500">Operating hours</h2>
            <p className="mt-1">{venue.hours}</p>
          </div>
        ) : null}
        <div>
          <h2 className="text-xs font-bold uppercase text-slate-500">Handover instructions</h2>
          <p className="mt-1">
            {venue.handover_instructions ||
              "Bring your 6-digit FindIt handover code to the venue security / lost-and-found desk."}
          </p>
        </div>
        <p className="text-xs text-slate-500">
          No internal staff contact details, registration numbers, or private documents are shown on
          public venue profiles.
        </p>
      </div>
      <Link href="/venues" className="btn-secondary">
        Back to verified venues
      </Link>
    </div>
  );
}
