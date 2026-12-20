"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, SuccessBanner } from "@/components/ui";

interface MyVenue {
  id: string;
  legal_name: string;
  venue_type: string;
  city: string;
  verification_status: string;
  duplicate_flag: boolean;
}

interface InvItem {
  id: string;
  item_summary: string;
  category: string;
  storage_location: string;
  received_by_name: string;
  status: string;
}

export default function VenueDashboardPage() {
  const [venues, setVenues] = useState<MyVenue[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [inventory, setInventory] = useState<InvItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [itemSummary, setItemSummary] = useState("");
  const [category, setCategory] = useState("wallet");
  const [storageLoc, setStorageLoc] = useState("");
  const [receivedBy, setReceivedBy] = useState("");

  useEffect(() => {
    apiRequest<{ venues: MyVenue[] }>("/api/v1/venues/mine")
      .then((res) => {
        setVenues(res.venues);
        if (res.venues.length > 0) setSelectedId(res.venues[0].id);
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : "Sign in to view your venue workspace.");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const selected = venues.find((v) => v.id === selectedId);
    if (!selected || selected.verification_status !== "verified") {
      return;
    }
    let active = true;
    apiRequest<{ items: InvItem[] }>(`/api/v1/venues/${selectedId}/inventory`)
      .then((res) => {
        if (active) setInventory(res.items);
      })
      .catch(() => {
        if (active) setInventory([]);
      });
    return () => {
      active = false;
    };
  }, [selectedId, venues]);

  async function onAddInventory(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await apiRequest(`/api/v1/venues/${selectedId}/inventory`, {
        method: "POST",
        body: JSON.stringify({
          item_summary: itemSummary.trim(),
          category,
          storage_location: storageLoc.trim(),
          received_by_name: receivedBy.trim(),
        }),
      });
      setItemSummary("");
      setStorageLoc("");
      setReceivedBy("");
      setSuccess("Inventory item logged.");
      const res = await apiRequest<{ items: InvItem[] }>(`/api/v1/venues/${selectedId}/inventory`);
      setInventory(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add item.");
    }
  }

  if (loading) return <LoadingState message="Loading venue workspace..." />;

  const active = venues.find((v) => v.id === selectedId);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Venue Workspace"
        title="Manage Venue Inventory"
        description="Track found items physically held at your verified venue counter and coordinate secure handovers."
      />

      {error ? <ErrorBanner message={error} /> : null}
      {success ? <SuccessBanner message={success} /> : null}

      {venues.length === 0 ? (
        <EmptyState
          title="No venue registrations found"
          description="Register your organization from the Verified Venues page to request verification."
          action={
            <Link href="/venues" className="btn-primary">
              Go to Venues
            </Link>
          }
        />
      ) : (
        <div className="space-y-6">
          <div className="card space-y-2">
            <label htmlFor="venue-select" className="label">
              Select venue
            </label>
            <select
              id="venue-select"
              className="input max-w-md"
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
            >
              {venues.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.legal_name} ({v.verification_status})
                </option>
              ))}
            </select>
          </div>

          {active && active.verification_status !== "verified" ? (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              Status: <strong>{active.verification_status}</strong>. This venue has{" "}
              <strong>no venue powers</strong> until a Platform Admin completes verification.
            </div>
          ) : (
            <>
              <form onSubmit={onAddInventory} className="card space-y-3">
                <h2 className="text-base font-bold text-slate-900">Log item held in custody</h2>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <input
                    required
                    className="input"
                    placeholder="Item summary"
                    value={itemSummary}
                    onChange={(e) => setItemSummary(e.target.value)}
                  />
                  <select
                    className="input"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                  >
                    <option value="wallet">Wallet</option>
                    <option value="phone">Phone</option>
                    <option value="keys">Keys</option>
                    <option value="bag">Bag</option>
                    <option value="documents">Documents</option>
                    <option value="other">Other</option>
                  </select>
                  <input
                    required
                    className="input"
                    placeholder="Storage location (e.g. Vault B2)"
                    value={storageLoc}
                    onChange={(e) => setStorageLoc(e.target.value)}
                  />
                  <input
                    required
                    className="input"
                    placeholder="Received by (staff name)"
                    value={receivedBy}
                    onChange={(e) => setReceivedBy(e.target.value)}
                  />
                </div>
                <button type="submit" className="btn-primary">
                  Add to inventory
                </button>
              </form>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {inventory.map((it) => (
                  <article key={it.id} className="card space-y-1 text-xs">
                    <div className="font-bold uppercase text-slate-500">
                      {it.category} · {it.status}
                    </div>
                    <h3 className="text-sm font-bold text-slate-900">{it.item_summary}</h3>
                    <p className="text-slate-600">Storage: {it.storage_location}</p>
                    <p className="text-slate-500">Received by: {it.received_by_name}</p>
                  </article>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
