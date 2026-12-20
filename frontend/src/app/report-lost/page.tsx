"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiRequest, ApiError, CampusLocationItem, CategoryItem } from "@/lib/api";
import { ErrorBanner, PageHeader, SuccessBanner } from "@/components/ui";

export default function ReportLostPage() {
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<CampusLocationItem[]>([]);
  const [category, setCategory] = useState("bag");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [brand, setBrand] = useState("");
  const [color, setColor] = useState("");
  const [marks, setMarks] = useState("");
  const [locationId, setLocationId] = useState("ksit-library");
  const [lostAt, setLostAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [bagContents, setBagContents] = useState("");
  const [serialLast4, setSerialLast4] = useState("");
  const [scratches, setScratches] = useState("");
  const [captchaToken, setCaptchaToken] = useState("dev-captcha-token");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const [createdLabel, setCreatedLabel] = useState<string | null>(null);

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
    if (!title.trim() || description.trim().length < 10) {
      setError("Please provide an item title and a description of at least 10 characters.");
      return;
    }
    const loc = locations.find((l) => l.id === locationId);
    setLoading(true);
    try {
      const res = await apiRequest<{ id: string; status_label?: string; status: string }>(
        "/api/v1/reports/lost",
        {
          method: "POST",
          body: JSON.stringify({
            category,
            title: title.trim(),
            description: description.trim(),
            brand: brand.trim() || undefined,
            color: color.trim() || undefined,
            distinguishing_marks: marks.trim() || undefined,
            lost_at: new Date(lostAt).toISOString(),
            latitude: loc?.latitude ?? 12.9052,
            longitude: loc?.longitude ?? 77.5621,
            approx_area_name: loc?.name ?? "Library",
            campus_location_id: loc?.id,
            private_proof: {
              bag_contents: bagContents.trim() || undefined,
              serial_last4: serialLast4.trim() || undefined,
              scratches: scratches.trim() || undefined,
            },
            captcha_token: captchaToken.trim() || "dev-captcha-token",
          }),
        },
      );
      setCreatedId(res.id);
      setCreatedLabel(res.status_label || res.status);
      setTitle("");
      setDescription("");
      setBagContents("");
      setSerialLast4("");
      setScratches("");
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "Please sign in before submitting a lost report."
          : err instanceof ApiError
            ? err.message
            : "Could not submit report.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader
        eyebrow="Submit Report"
        title="Report a lost item"
        description="New reports start as Submitted/Pending Review and are published after admin approval. Private proof is encrypted at rest."
      />
      <form onSubmit={onSubmit} className="card space-y-4" noValidate>
        {error ? <ErrorBanner message={error} /> : null}
        {createdId ? (
          <SuccessBanner
            message={`Report submitted! Status: ${createdLabel}. An admin will review it before public listing.`}
          />
        ) : null}
        {createdId ? (
          <div className="flex flex-wrap gap-3 text-xs">
            <Link href={`/reports/lost/${createdId}`} className="font-semibold text-emerald-700 hover:underline">
              View status history →
            </Link>
            <Link href="/dashboard" className="font-semibold text-slate-700 hover:underline">
              Go to dashboard →
            </Link>
          </div>
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="lost-cat" className="label">
              Category *
            </label>
            <select
              id="lost-cat"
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
                <>
                  <option value="bag">Bag &amp; Backpack</option>
                  <option value="phone">Phone &amp; Electronics</option>
                  <option value="wallet">Wallet &amp; Cards</option>
                  <option value="keys">Keys</option>
                  <option value="documents">Documents &amp; ID</option>
                  <option value="other">Other</option>
                </>
              )}
            </select>
          </div>

          <div>
            <label htmlFor="lost-loc" className="label">
              KSIT Campus Area *
            </label>
            <select
              id="lost-loc"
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
          <label htmlFor="lost-title" className="label">
            Item title *
          </label>
          <input
            id="lost-title"
            required
            className="input"
            placeholder="e.g. Black backpack"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </div>

        <div>
          <label htmlFor="lost-desc" className="label">
            Description * (min 10 characters)
          </label>
          <textarea
            id="lost-desc"
            required
            rows={3}
            className="input"
            placeholder="Describe where and when you last saw the item."
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor="lost-brand" className="label">
              Brand
            </label>
            <input
              id="lost-brand"
              className="input"
              value={brand}
              onChange={(e) => setBrand(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="lost-color" className="label">
              Color
            </label>
            <input
              id="lost-color"
              className="input"
              value={color}
              onChange={(e) => setColor(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="lost-at" className="label">
              Lost date &amp; time *
            </label>
            <input
              id="lost-at"
              type="datetime-local"
              className="input"
              value={lostAt}
              onChange={(e) => setLostAt(e.target.value)}
            />
          </div>
        </div>

        <div>
          <label htmlFor="lost-marks" className="label">
            Distinguishing marks
          </label>
          <input
            id="lost-marks"
            className="input"
            placeholder="e.g. Red keychain on front zipper"
            value={marks}
            onChange={(e) => setMarks(e.target.value)}
          />
        </div>

        <fieldset className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
          <legend className="px-1 text-xs font-extrabold uppercase tracking-wide text-emerald-800">
            Private Proof Details (Encrypted · Never Shown Publicly)
          </legend>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="proof-contents" className="label">
                Inside contents
              </label>
              <input
                id="proof-contents"
                className="input"
                placeholder="e.g. Blue notebook and charger"
                value={bagContents}
                onChange={(e) => setBagContents(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="proof-serial" className="label">
                Serial / ID last 4 chars
              </label>
              <input
                id="proof-serial"
                className="input"
                placeholder="e.g. 9F2K"
                value={serialLast4}
                onChange={(e) => setSerialLast4(e.target.value)}
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="proof-scratches" className="label">
                Hidden scratches / notes
              </label>
              <input
                id="proof-scratches"
                className="input"
                placeholder="Only the real owner knows this detail"
                value={scratches}
                onChange={(e) => setScratches(e.target.value)}
              />
            </div>
          </div>
        </fieldset>

        <div>
          <label htmlFor="lost-captcha" className="label">
            CAPTCHA token (dev mode)
          </label>
          <input
            id="lost-captcha"
            className="input"
            value={captchaToken}
            onChange={(e) => setCaptchaToken(e.target.value)}
          />
        </div>

        <button type="submit" disabled={loading} className="btn-primary w-full">
          {loading ? "Submitting report..." : "Submit Lost Report"}
        </button>
      </form>
    </div>
  );
}
