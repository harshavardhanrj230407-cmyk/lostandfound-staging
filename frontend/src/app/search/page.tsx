"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { apiRequest, CampusLocationItem, CategoryItem } from "@/lib/api";
import { EmptyState, ErrorBanner, LoadingState, PageHeader, StatusBadge } from "@/components/ui";

interface PublicItem {
  id: string;
  category: string;
  public_summary: string;
  color: string | null;
  approx_area_name: string;
  time_window: string;
  status: string;
  status_label?: string;
  held_at_type?: string;
}

export default function SearchPage() {
  const [kind, setKind] = useState<"lost" | "found">("found");
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [area, setArea] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [locations, setLocations] = useState<CampusLocationItem[]>([]);
  const [items, setItems] = useState<PublicItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiRequest<{ categories: CategoryItem[] }>("/api/v1/categories"),
      apiRequest<{ locations: CampusLocationItem[] }>("/api/v1/locations"),
    ])
      .then(([c, l]) => {
        setCategories(c.categories);
        setLocations(l.locations);
      })
      .catch(() => {
        // fallback gracefully
      });
  }, []);

  const runSearch = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (q.trim()) params.set("q", q.trim());
      if (category) params.set("category", category);
      if (area) params.set("area", area);
      if (dateFrom) params.set("date_from", dateFrom);
      if (dateTo) params.set("date_to", dateTo);
      const qs = params.toString();
      const res = await apiRequest<{ items: PublicItem[] }>(
        `/api/v1/reports/${kind}/public${qs ? `?${qs}` : ""}`,
      );
      setItems(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load listings.");
    } finally {
      setLoading(false);
    }
  }, [kind, q, category, area, dateFrom, dateTo]);

  useEffect(() => {
    const t = setTimeout(() => {
      void runSearch();
    }, 0);
    return () => clearTimeout(t);
  }, [runSearch]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Public Catalog"
        title="Search campus items"
        description="Only admin-approved listings appear here with limited privacy-preserving details. Never reveals reporter identities or private proof."
      />

      <form
        onSubmit={(e) => {
          e.preventDefault();
          runSearch();
        }}
        className="card space-y-4"
      >
        <div className="flex flex-wrap gap-2" role="group" aria-label="Report type">
          <button
            type="button"
            onClick={() => setKind("found")}
            className={kind === "found" ? "btn-primary" : "btn-secondary"}
          >
            Found items
          </button>
          <button
            type="button"
            onClick={() => setKind("lost")}
            className={kind === "lost" ? "btn-primary" : "btn-secondary"}
          >
            Lost items
          </button>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="lg:col-span-2">
            <label htmlFor="search-q" className="label">
              Keyword
            </label>
            <input
              id="search-q"
              className="input"
              placeholder="e.g. backpack, keys, ID card..."
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>

          <div>
            <label htmlFor="search-cat" className="label">
              Category
            </label>
            <select
              id="search-cat"
              className="input"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">All categories</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="search-area" className="label">
              Campus area
            </label>
            <select
              id="search-area"
              className="input"
              value={area}
              onChange={(e) => setArea(e.target.value)}
            >
              <option value="">All KSIT areas</option>
              {locations.map((loc) => (
                <option key={loc.id} value={loc.name}>
                  {loc.name}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-end">
            <button type="submit" className="btn-primary w-full gap-1.5">
              <Search className="h-4 w-4" aria-hidden="true" />
              Filter
            </button>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="search-from" className="label">
              From date
            </label>
            <input
              id="search-from"
              type="date"
              className="input"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="search-to" className="label">
              To date
            </label>
            <input
              id="search-to"
              type="date"
              className="input"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
            />
          </div>
        </div>
      </form>

      {error ? <ErrorBanner message={error} /> : null}

      {loading ? (
        <LoadingState message="Searching approved listings..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No matching items found"
          description="Try clearing a filter or submit your own lost/found report for automatic matching."
          action={
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setQ("");
                setCategory("");
                setArea("");
                setDateFrom("");
                setDateTo("");
              }}
            >
              Clear filters
            </button>
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((item) => (
            <article key={item.id} className="card flex flex-col justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                    {item.category}
                  </span>
                  <StatusBadge status={item.status} label={item.status_label} />
                </div>
                <h2 className="mt-2 text-base font-bold text-slate-900">{item.public_summary}</h2>
                <p className="mt-1 text-xs text-slate-600">
                  Campus area: {item.approx_area_name}
                  {item.color ? ` · Color: ${item.color}` : ""}
                </p>
                <p className="mt-1 text-xs text-slate-500">Window: {item.time_window}</p>
              </div>
              <Link
                href={`/reports/${kind}/${item.id}`}
                className="text-xs font-semibold text-emerald-700 hover:underline"
              >
                Status history →
              </Link>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
