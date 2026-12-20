"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError, CampusLocationItem, CategoryItem } from "@/lib/api";
import { ErrorBanner, PageHeader, SuccessBanner } from "@/components/ui";

export default function ReportFoundPage() {
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<CampusLocationItem[]>([]);
  const [category, setCategory] = useState("bag");
  const [description, setDescription] = useState("");
  const [brand, setBrand] = useState("");
  const [color, setColor] = useState("");
  const [marks, setMarks] = useState("");
  const [locationId, setLocationId] = useState("ksit-library");
  const [heldAtType, setHeldAtType] = useState("security_desk");
  const [heldAtDetails, setHeldAtDetails] = useState("");
  const [inspectionNotes, setInspectionNotes] = useState("");
  const [foundAt, setFoundAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [captchaToken, setCaptchaToken] = useState("dev-captcha-token");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiRequest<{ categories: CategoryItem[] }>("/api/v1/categories"),
      apiRequest<{ locations: CampusLocationItem[] }>("/api/v1/locations"),
    ])
      .then(([c, l]) => {
        setCategories(c.categories);
        setLocations(l.locations);
        if (l.locations.length > 0) setLocationId(l.locations[0].id);
      })
      .catch(() => {});
  }, []);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setCreatedId(null);
    if (description.trim().length < 10) {
      setError("Please provide a description of at least 10 characters.");
      return;
    }
    const loc = locations.find((l) => l.id === locationId);
    setLoading(true);
    try {
      const res = await apiRequest<{ id: string }>("/api/v1/reports/found", {
        method: "POST",
        body: JSON.stringify({
          category,
          description: description.trim(),
          brand: brand.trim() || undefined,
          color: color.trim() || undefined,
          distinguishing_marks: marks.trim() || undefined,
          found_at: new Date(foundAt).toISOString(),
          latitude: loc?.latitude ?? 12.9052,
          longitude: loc?.longitude ?? 77.5621,
          approx_area_name: loc?.name ?? "Library",
          campus_location_id: loc?.id,
          held_at_type: heldAtType,
          held_at_details: heldAtDetails.trim() || undefined,
          inspection_notes: inspectionNotes.trim() || undefined,
          captcha_token: captchaToken.trim() || "dev-captcha-token",
        }),
      });
      setCreatedId(res.id);
      setDescription("");
      setHeldAtDetails("");
      setInspectionNotes("");
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "Please sign in before submitting a found report."
          : err instanceof ApiError
            ? err.message
            : "Could not submit found report.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader
        eyebrow="Submit Report"
        title="Report a found item"
        description="Public listings show only a vague summary. Exact holding details and inspection notes stay encrypted."
      />
      <form onSubmit={onSubmit} className="card space-y-4" noValidate>
        {error ? <ErrorBanner message={error} /> : null}
        {createdId ? (
          <SuccessBanner message="Found report submitted as Submitted/Pending Review. Thank you for helping the campus community!" />
        ) : null}
        {createdId ? (
          <Link href={`/reports/found/${createdId}`} className="text-xs font-semibold text-emerald-700 hover:underline">
            View status history →
          </Link>
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="found-cat" className="label">
              Category *
            </label>
            <select
              id="found-cat"
              className="input"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              {categories.length > 0 ? (
                categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))
              ) : (
                <option value="bag">Bag &amp; Backpack</option>
              )}
            </select>
          </div>
          <div>
            <label htmlFor="found-loc" className="label">
              KSIT Campus Area *
            </label>
            <select
              id="found-loc"
              className="input"
              value={locationId}
              onChange={(e) => setLocationId(e.target.value)}
            >
              {locations.length > 0 ? (
                locations.map((loc) => (
                  <option key={loc.id} value={loc.id}>
                    {loc.name}
                  </option>
                ))
              ) : (
                <option value="ksit-library">Library</option>
              )}
            </select>
          </div>
        </div>

        <div>
          <label htmlFor="found-desc" className="label">
            Description * (min 10 characters)
          </label>
          <textarea
            id="found-desc"
            required
            rows={3}
            className="input"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Describe the item generally without revealing secret proof."
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor="found-brand" className="label">
              Brand
            </label>
            <input id="found-brand" className="input" value={brand} onChange={(e) => setBrand(e.target.value)} />
          </div>
          <div>
            <label htmlFor="found-color" className="label">
              Color
            </label>
            <input id="found-color" className="input" value={color} onChange={(e) => setColor(e.target.value)} />
          </div>
          <div>
            <label htmlFor="found-at" className="label">
              Found date &amp; time *
            </label>
            <input
              id="found-at"
              type="datetime-local"
              className="input"
              value={foundAt}
              onChange={(e) => setFoundAt(e.target.value)}
            />
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="found-held-type" className="label">
              Held at
            </label>
            <select
              id="found-held-type"
              className="input"
              value={heldAtType}
              onChange={(e) => setHeldAtType(e.target.value)}
            >
              <option value="security_desk">Campus Security Desk</option>
              <option value="finder">Finder</option>
              <option value="dropoff_partner">Drop-off Partner</option>
              <option value="police_station">Police Station</option>
            </select>
          </div>
          <div>
            <label htmlFor="found-held-details" className="label">
              Exact desk/counter (encrypted)
            </label>
            <input
              id="found-held-details"
              className="input"
              value={heldAtDetails}
              onChange={(e) => setHeldAtDetails(e.target.value)}
            />
          </div>
        </div>

        <div>
          <label htmlFor="found-notes" className="label">
            Private inspection notes (used for ownership questions only)
          </label>
          <input
            id="found-notes"
            className="input"
            value={inspectionNotes}
            onChange={(e) => setInspectionNotes(e.target.value)}
            placeholder="Secret sticker, contents, or marking inside"
          />
        </div>

        <div>
          <label htmlFor="found-marks" className="label">
            Visible distinguishing marks
          </label>
          <input id="found-marks" className="input" value={marks} onChange={(e) => setMarks(e.target.value)} />
        </div>

        <div>
          <label htmlFor="found-captcha" className="label">
            CAPTCHA token (dev mode)
          </label>
          <input
            id="found-captcha"
            className="input"
            value={captchaToken}
            onChange={(e) => setCaptchaToken(e.target.value)}
          />
        </div>

        <button type="submit" disabled={loading} className="btn-primary w-full">
          {loading ? "Submitting report..." : "Submit Found Report"}
        </button>
      </form>
    </div>
  );
}
