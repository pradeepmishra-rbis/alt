import { Tag } from "@/components/ui";
import { day, exactMoney, words } from "@/lib/format";
import type { Journal } from "@/lib/types";

/** A journal entry the way an accountant writes it: debits first, credits indented. */
export function JournalEntry({ journal: j, children }: { journal: Journal; children?: React.ReactNode }) {
  return (
    <article className="border-t border-line px-5 py-4 first:border-0">
      <header className="mb-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="num font-semibold">Journal {j.number}</span>
        <span>{j.description}</span>
        {j.reverses && <Tag tone="warn">Reverses {j.reverses}</Tag>}
        {j.reversed_by && <Tag tone="neutral">Reversed by {j.reversed_by}</Tag>}
        <span className="ml-auto text-sm text-muted">{words(j.purpose)}, posted {day(j.posting_date)}</span>
      </header>
      <div className="overflow-x-auto">
        <table className="num w-full max-w-3xl text-sm" aria-label={`Lines of journal ${j.number}`}>
          <thead className="sr-only"><tr><th>Account</th><th>Debit</th><th>Credit</th></tr></thead>
          <tbody>
            {[...j.lines].sort((a, b) => (a.side === b.side ? 0 : a.side === "D" ? -1 : 1)).map((l, i) => (
              <tr key={i}>
                <td className={l.side === "C" ? "py-0.5 pl-8" : "py-0.5"}>
                  <span className="inline-block min-w-28 text-muted">{l.account}</span> {l.account_name}
                </td>
                <td className="w-32 py-0.5 text-right">{l.side === "D" && exactMoney(l.amount)}</td>
                <td className="w-32 py-0.5 text-right">{l.side === "C" && exactMoney(l.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {children}
    </article>
  );
}
