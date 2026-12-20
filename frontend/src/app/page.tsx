import Link from "next/link";
import { ArrowRight, CheckCircle2, Lock, Search, ShieldCheck } from "lucide-react";

const steps = [
  {
    step: "01",
    title: "Report with Private Proof",
    body: "Submit lost or found details with Bengaluru localities and landmarks. Ownership proof is AES-256-GCM encrypted and never shown publicly.",
  },
  {
    step: "02",
    title: "Admin Review & Smart Matching",
    body: "Every new report starts as Submitted/Pending Review. Once approved, weighted semantic, geo, and time matching suggests leads only.",
  },
  {
    step: "03",
    title: "Verify & Safe Handover",
    body: "Automated ownership questions plus human review prevent false claims. Handovers use a one-time 6-digit code at a verified venue or safe public meeting point.",
  },
];

export default function LandingPage() {
  return (
    <div className="space-y-8">
      <section className="rounded-2xl border border-emerald-200/70 bg-gradient-to-br from-emerald-50 via-white to-slate-50 p-6 sm:p-10">
        <p className="mb-2 text-xs font-extrabold uppercase tracking-widest text-emerald-700">
          Public Lost &amp; Found · Launching in Bengaluru
        </p>
        <h1 className="max-w-3xl text-3xl font-extrabold tracking-tight text-slate-900 sm:text-5xl">
          Find lost items across your city{" "}
          <span className="text-emerald-700">safely and privately.</span>
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-relaxed text-slate-600 sm:text-base">
          FindIt connects the public, finders, and verified venues (stations, malls, colleges,
          offices, and events) with encrypted ownership proof, explainable match leads, and
          one-time handover codes.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link href="/search" className="btn-primary gap-2">
            <Search className="h-4 w-4" aria-hidden="true" />
            Search items
          </Link>
          <Link href="/report-lost" className="btn-secondary gap-2">
            Report lost item
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
          <Link href="/report-found" className="btn-secondary">
            Report found item
          </Link>
          <Link href="/venues" className="btn-secondary">
            Verified Venues
          </Link>
        </div>
      </section>

      <section aria-labelledby="how-it-works" className="grid gap-4 md:grid-cols-3">
        <h2 id="how-it-works" className="sr-only">
          How FindIt works
        </h2>
        {steps.map((item) => (
          <article key={item.step} className="card">
            <span className="text-xs font-extrabold tracking-wider text-emerald-700">
              STEP {item.step}
            </span>
            <h3 className="mt-2 text-lg font-bold text-slate-900">{item.title}</h3>
            <p className="mt-2 text-sm leading-relaxed text-slate-600">{item.body}</p>
          </article>
        ))}
      </section>

      <section className="card grid gap-4 sm:grid-cols-3">
        <div className="flex items-start gap-3">
          <Lock className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-bold text-slate-900">No tokens in localStorage</h3>
            <p className="text-xs text-slate-600">
              HttpOnly SameSite=Strict session cookies with CSRF header checks.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-bold text-slate-900">Admin-moderated listings</h3>
            <p className="text-xs text-slate-600">
              Spam and duplicates are filtered before appearing in public search.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-bold text-slate-900">Full status history</h3>
            <p className="text-xs text-slate-600">
              Every status transition records date, actor role, and reason.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
