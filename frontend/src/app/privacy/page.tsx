import Link from "next/link";
import { PageHeader } from "@/components/ui";

export default function PrivacyPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        eyebrow="Privacy Notice (Draft)"
        title="How FindIt handles your data"
        description="Draft plain-language notice prepared for college review, aligned with India's Digital Personal Data Protection (DPDP) Act principles."
      />

      <div className="card space-y-5 text-sm leading-relaxed text-slate-700">
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs font-medium text-amber-900">
          Draft for institutional review: this notice must be reviewed and approved by the college
          administration before FindIt is used for real personal data.
        </div>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">1. What we collect</h2>
          <ul className="list-disc space-y-1 pl-5">
            <li>Account details: your name, email address, optional phone number, and password hash (Argon2id).</li>
            <li>Lost and found reports: item category, description, campus area, date/time, and optional photos (EXIF metadata is stripped automatically).</li>
            <li>Private proof details: identifying marks, serial last-4 digits, or contents encrypted with AES-256-GCM at rest.</li>
            <li>Verification, chat, and handover records: claim attempts, encrypted chat messages, and admin decision reasons.</li>
            <li>Consent timestamp: when you accepted this notice during account registration.</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">2. Why we collect it</h2>
          <p>
            To match lost items with found reports, prevent fraudulent claims, notify matched
            users without leaking identities, coordinate safe handover at a campus security desk,
            and keep an append-only audit trail for moderation.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">3. Who can see your data</h2>
          <ul className="list-disc space-y-1 pl-5">
            <li><strong>Public search:</strong> only admin-approved summaries (category, rough campus area, coarse time window). Never names, emails, phone numbers, or private proof.</li>
            <li><strong>Match leads:</strong> shown only as anonymous leads until ownership verification and admin approval are complete.</li>
            <li><strong>Campus moderators / admins:</strong> review pending reports, decide claims, and record handovers. Admin accounts require MFA.</li>
            <li><strong>External AI / LLMs:</strong> disabled (`FINDIT_LLM_PROVIDER=none`). Private claim text is not sent to third-party AI services.</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">4. Retention</h2>
          <p>
            Closed or expired reports and associated temporary records are scheduled for purge
            after the configured retention window (default: <strong>90 days</strong>). Append-only
            audit records omit IP addresses, user agents, and free-form personal text.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-base font-bold text-slate-900">5. Your rights (export &amp; erasure)</h2>
          <p>
            Signed-in users can export a copy of their data or permanently delete their account
            directly from the{" "}
            <Link href="/profile" className="font-semibold text-emerald-700 hover:underline">
              Profile &amp; Privacy
            </Link>{" "}
            page. For institutional privacy requests, contact your campus administrator.
          </p>
        </section>
      </div>
    </div>
  );
}
