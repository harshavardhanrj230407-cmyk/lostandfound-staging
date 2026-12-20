import Link from "next/link";
import { PageHeader } from "@/components/ui";

const FAQS = [
  {
    q: "Who can use FindIt?",
    a: "Anyone can register with a regular email address to report lost or found items in Bengaluru (and future regions). Organizations such as metro stations, malls, colleges, offices, and event organisers can register for Verified Venue status.",
  },
  {
    q: "Why isn't my report visible in public search immediately?",
    a: "Every new report starts in Submitted/Pending Review and appears in public search only after a platform moderator approves it. This keeps spam and accidental personal data out of public listings.",
  },
  {
    q: "Is my exact home address or phone number shown publicly?",
    a: "Never. Non-venue item pins are rounded (~1.1 km) to avoid exposing exact private locations. Contact details and private ownership proof remain encrypted and hidden.",
  },
  {
    q: "How do I prove an item is mine?",
    a: "When a possible match lead appears, start a claim and answer private ownership questions derived from encrypted proof. You have 3 attempts before a 24-hour lockout. After review and approval, a 6-digit one-time handover code confirms collection.",
  },
  {
    q: "How do I report a suspicious listing, user, or venue?",
    a: "Open the item or chat and submit a flag for human moderator review, or review our safe handover guidance on the Safety Tips page. FindIt never auto-bans users from an algorithm flag alone.",
  },
  {
    q: "How can I export or delete my personal data?",
    a: "Visit Profile & Privacy while signed in to download a JSON export of your data or permanently delete your account.",
  },
];

export default function HelpPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        eyebrow="Help & Support"
        title="Frequently Asked Questions"
        description="Everything you need to know about reporting items, verifying ownership, verified venues, and staying safe."
      />

      <div className="space-y-3">
        {FAQS.map((item) => (
          <article key={item.q} className="card space-y-1.5">
            <h2 className="text-sm font-bold text-slate-900">{item.q}</h2>
            <p className="text-sm leading-relaxed text-slate-700">{item.a}</p>
          </article>
        ))}
      </div>

      <div className="card space-y-2 text-sm text-slate-700">
        <h2 className="text-base font-bold text-slate-900">Contact &amp; quick links</h2>
        <p>
          For privacy requests, venue verification inquiries, or dispute appeals, use your account
          dashboard or contact the platform administrator configured for this deployment.
        </p>
        <div className="flex flex-wrap gap-4 pt-1 text-xs font-semibold text-emerald-700">
          <Link href="/safety" className="hover:underline">
            Safety Tips &amp; Meeting Points
          </Link>
          <Link href="/venues" className="hover:underline">
            Verified Venues
          </Link>
          <Link href="/privacy" className="hover:underline">
            Privacy Notice (Draft)
          </Link>
          <Link href="/terms" className="hover:underline">
            Terms of Use (Draft)
          </Link>
        </div>
      </div>
    </div>
  );
}
