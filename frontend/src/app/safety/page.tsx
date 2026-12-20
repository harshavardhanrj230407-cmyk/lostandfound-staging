import { ShieldCheck } from "lucide-react";
import { PageHeader } from "@/components/ui";

const MEETING_POINTS = [
  {
    name: "KSR Bengaluru Railway Police Help Desk",
    locality: "Majestic",
    hours: "24/7 staffed",
    tip: "Meet inside the well-lit concourse near the help desk.",
  },
  {
    name: "Jayanagar Metro Station Customer Care Counter",
    locality: "Jayanagar",
    hours: "05:30 - 23:00",
    tip: "Use the ticketed concourse counter under CCTV coverage.",
  },
  {
    name: "Indiranagar Metro Station Security Desk",
    locality: "Indiranagar",
    hours: "05:30 - 23:00",
    tip: "Verify the 6-digit handover code before handing over the item.",
  },
  {
    name: "MG Road / Church Street Public Concierge Desk",
    locality: "MG Road",
    hours: "10:00 - 21:00",
    tip: "Never send advance payments or share home addresses.",
  },
];

export default function SafetyPage() {
  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <PageHeader
        eyebrow="Trust & Safety"
        title="Safe Handover Tips & Meeting Points"
        description="Complete item handovers at a verified venue counter or a staffed public location in Bengaluru."
      />

      <div className="card space-y-3 text-sm text-slate-700">
        <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
          <ShieldCheck className="h-5 w-5 text-emerald-700" aria-hidden="true" />
          Golden safety rules
        </h2>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>Keep all communication inside FindIt&apos;s encrypted chat until verified.</li>
          <li>Never share your phone number, home address, or private proof publicly.</li>
          <li>Never send advance payments, courier fees, or deposits to retrieve an item.</li>
          <li>Always confirm the 6-digit one-time handover code before releasing the item.</li>
          <li>If anything feels suspicious, report it immediately for human moderator review.</li>
        </ul>
      </div>

      <section className="space-y-3">
        <h2 className="text-base font-bold text-slate-900">
          Suggested public meeting points (Bengaluru)
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {MEETING_POINTS.map((p) => (
            <article key={p.name} className="card space-y-1 text-sm">
              <p className="text-xs font-bold uppercase text-emerald-700">{p.locality}</p>
              <h3 className="font-bold text-slate-900">{p.name}</h3>
              <p className="text-xs text-slate-500">Hours: {p.hours}</p>
              <p className="text-xs text-slate-600">{p.tip}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
