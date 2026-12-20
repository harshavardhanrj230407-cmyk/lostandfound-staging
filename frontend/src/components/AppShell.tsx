"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Menu, ShieldCheck, X } from "lucide-react";
import { apiRequest, UserSummary } from "@/lib/api";

const NAV_LINKS = [
  { href: "/search", label: "Search" },
  { href: "/venues", label: "Venues" },
  { href: "/dashboard", label: "Dashboard" },
  { href: "/report-lost", label: "Report Lost" },
  { href: "/report-found", label: "Report Found" },
  { href: "/matches", label: "Matches" },
  { href: "/notifications", label: "Alerts" },
  { href: "/verification", label: "Claim" },
  { href: "/chat", label: "Chat" },
  { href: "/handover", label: "Handover" },
  { href: "/profile", label: "Profile" },
  { href: "/admin", label: "Admin" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const [user, setUser] = useState<UserSummary | null>(null);

  useEffect(() => {
    let active = true;
    apiRequest<UserSummary>("/api/v1/auth/me")
      .then((u) => {
        if (active) setUser(u);
      })
      .catch(() => {
        if (active) setUser(null);
      });
    return () => {
      active = false;
    };
  }, [pathname]);

  async function handleLogout() {
    try {
      await apiRequest("/api/v1/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    setUser(null);
    setMenuOpen(false);
    router.push("/");
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-lg focus:bg-emerald-700 focus:px-3 focus:py-2 focus:text-sm focus:font-semibold focus:text-white"
      >
        Skip to content
      </a>

      {process.env.NEXT_PUBLIC_STAGING_BANNER === "true" ? (
        <div
          role="status"
          className="bg-amber-100 px-4 py-2 text-center text-xs font-semibold text-amber-950"
        >
          Demo / Staging environment — do not enter real personal data.
        </div>
      ) : null}

      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <Link
            href="/"
            className="flex items-center gap-2 text-lg font-extrabold tracking-tight text-slate-900"
          >
            <ShieldCheck className="h-6 w-6 text-emerald-700" aria-hidden="true" />
            <span>
              FindIt<span className="text-emerald-700">.</span>
            </span>
          </Link>

          <nav aria-label="Primary navigation" className="hidden items-center gap-1 lg:flex">
            {NAV_LINKS.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`rounded-lg px-2.5 py-1.5 text-sm font-semibold transition ${
                    active
                      ? "bg-emerald-50 text-emerald-800"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>

          <div className="hidden items-center gap-2 lg:flex">
            {user ? (
              <>
                <span className="text-xs font-medium text-slate-600">{user.full_name}</span>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Sign out
                </button>
              </>
            ) : (
              <>
                <Link
                  href="/login"
                  className="rounded-lg px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-100"
                >
                  Sign in
                </Link>
                <Link
                  href="/signup"
                  className="rounded-lg bg-emerald-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-emerald-800"
                >
                  Sign up
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            aria-label={menuOpen ? "Close menu" : "Open menu"}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((o) => !o)}
            className="inline-flex items-center justify-center rounded-lg border border-slate-200 p-2 text-slate-700 hover:bg-slate-100 lg:hidden"
          >
            {menuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {menuOpen ? (
          <nav
            aria-label="Mobile navigation"
            className="border-t border-slate-200 bg-white px-4 py-3 lg:hidden"
          >
            <div className="grid grid-cols-2 gap-1.5">
              {NAV_LINKS.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMenuOpen(false)}
                  className={`rounded-lg px-3 py-2 text-sm font-semibold ${
                    pathname === item.href
                      ? "bg-emerald-50 text-emerald-800"
                      : "text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {item.label}
                </Link>
              ))}
            </div>
            <div className="mt-3 flex gap-2 border-t border-slate-100 pt-3">
              {user ? (
                <button
                  type="button"
                  onClick={handleLogout}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700"
                >
                  Sign out ({user.full_name})
                </button>
              ) : (
                <>
                  <Link
                    href="/login"
                    onClick={() => setMenuOpen(false)}
                    className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-center text-sm font-semibold text-slate-700"
                  >
                    Sign in
                  </Link>
                  <Link
                    href="/signup"
                    onClick={() => setMenuOpen(false)}
                    className="flex-1 rounded-lg bg-emerald-700 px-3 py-2 text-center text-sm font-semibold text-white"
                  >
                    Sign up
                  </Link>
                </>
              )}
            </div>
          </nav>
        ) : null}
      </header>

      <main id="main-content" className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
        {children}
      </main>

      <footer className="border-t border-slate-200 bg-white px-4 py-5 text-center text-xs text-slate-600">
        <p>
          FindIt Lost &amp; Found · Launching in Bengaluru, Karnataka, India · Keep proof private
          and hand over items at a verified venue or safe public meeting point.
        </p>
        <p className="mt-1.5 flex items-center justify-center gap-4">
          <Link href="/help" className="font-semibold text-emerald-700 hover:underline">
            Help &amp; FAQ
          </Link>
          <Link href="/safety" className="font-semibold text-emerald-700 hover:underline">
            Safety Tips
          </Link>
          <Link href="/privacy" className="font-semibold text-emerald-700 hover:underline">
            Privacy Notice
          </Link>
          <Link href="/terms" className="font-semibold text-emerald-700 hover:underline">
            Terms of Use
          </Link>
        </p>
      </footer>
    </div>
  );
}
