import { BookOpen, FilePlus2, GitCompareArrows, ShieldAlert, UserCheck } from 'lucide-react'

export function HelpView({ onNewAnalysis }: { onNewAnalysis: () => void }) {
  return (
    <main className="mx-auto w-full max-w-5xl space-y-6 px-4 pt-8 pb-16 sm:px-6">
      <header>
        <span className="td-tag-yellow">Guide</span>
        <h1 className="display-title mt-3">Help &amp; Support</h1>
        <p className="mt-1.5 text-sm font-medium text-slate-700">
          How TenderDelta analyzes tenders, tracks corrigenda, and keeps humans in control of compliance sign-off.
        </p>
      </header>

      <section className="grid gap-4 md:grid-cols-2">
        {[
          {
            step: '01',
            title: 'Upload Original & Corrigendum',
            body: 'Drop any digital PDF tender and corrigendum. Multi-column layouts, tables, and cross-page clauses are extracted with page metadata.',
            Icon: FilePlus2,
          },
          {
            step: '02',
            title: 'Review Semantic Changes & Risk',
            body: 'Inspect Bid Risk scores (0–100), side-by-side diffs, numerical/deadline shifts, and cross-clause indirect impacts in the Dependency Graph.',
            Icon: GitCompareArrows,
          },
          {
            step: '03',
            title: 'Track Multiple Corrigenda',
            body: 'Click + Add Corrigendum inside any tender workspace to compare sequentially, detect duplicates (HTTP 409), and inspect the latest effective view.',
            Icon: BookOpen,
          },
          {
            step: '04',
            title: 'Human Verification & Export',
            body: 'Every AI checklist item starts PENDING. Only named human reviewers can mark items VERIFIED. Export updated PDF reports or CSV checklists anytime.',
            Icon: UserCheck,
          },
        ].map(({ step, title, body, Icon }) => (
          <article key={step} className="td-card p-5">
            <div className="flex items-center justify-between">
              <span className="border-2 border-black bg-[#ff5ca8] px-2 py-0.5 font-mono text-xs font-bold text-black">
                STEP {step}
              </span>
              <Icon className="size-5 text-black" aria-hidden />
            </div>
            <h2 className="mt-3 font-heading text-base font-bold text-black uppercase">{title}</h2>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-700">{body}</p>
          </article>
        ))}
      </section>

      <section className="td-card bg-[#fff8cc] p-6 text-xs text-black">
        <p className="inline-flex items-center gap-2 font-display text-sm uppercase">
          <ShieldAlert className="size-4" aria-hidden /> Responsible AI Guardrails
        </p>
        <ul className="mt-3 list-disc space-y-1.5 pl-5 font-medium">
          <li>TenderDelta never makes final legal or bidder eligibility determinations.</li>
          <li>Missing or unverified source evidence is never treated as proof of compliance.</li>
          <li>Synthetic benchmark scores shown in AI Evaluation are explicitly flagged and are not real-world accuracy.</li>
          <li>Interactive Swagger API docs are available locally at <code>http://127.0.0.1:8000/docs</code>.</li>
        </ul>
        <button
          type="button"
          onClick={onNewAnalysis}
          className="td-btn-primary mt-5 inline-flex items-center gap-2 px-4 py-2 text-xs uppercase"
        >
          <FilePlus2 className="size-4" aria-hidden />
          Start New Analysis
        </button>
      </section>
    </main>
  )
}
