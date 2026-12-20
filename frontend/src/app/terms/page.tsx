import Link from "next/link";
import { PageHeader } from "@/components/ui";

export default function TermsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        eyebrow="Terms of Use (Draft)"
        title="Campus FindIt Terms"
        description="Draft plain-language rules prepared for college review before live campus rollout."
      />

      <div className="card space-y-5 text-sm leading-relaxed text-slate-700">
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs font-medium text-amber-900">
          Draft for institutional review: please finalize these terms with college leadership
          and legal advisors before accepting real campus data.
        </div>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">1. Honest reporting</h2>
          <p>
            Submit only genuine lost or found items. Do not upload government IDs in full, payment
            cards, or unrelated personal photos. Use private proof details for verification only.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">2. Moderation and verification</h2>
          <p>
            All new reports start as <strong>Submitted/Pending Review</strong> and appear in
            public search only after campus admin approval. Match leads are suggestions, not proof
            of ownership. Repeated failed claim attempts trigger a temporary lockout.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">3. Safe handover</h2>
          <p>
            Complete item handovers at the designated campus security desk during staffed hours.
            Never send advance payments or share sensitive personal details in chat.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">4. Prohibited use</h2>
          <p>
            Spam, abusive language, scam links, impersonation, automated scraping, or attempts to
            bypass security controls may lead to account suspension and campus disciplinary review.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">5. Privacy &amp; data control</h2>
          <p>
            See the{" "}
            <Link href="/privacy" className="font-semibold text-emerald-700 hover:underline">
              Privacy Notice
            </Link>{" "}
            for what data is collected, retention (default 90 days), and how to export or delete
            your account.
          </p>
        </section>
      </div>
    </div>
  );
}
