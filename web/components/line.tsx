import Link from "next/link";
import { cn } from "@/lib/cn";
import { progress, STATIONS } from "@/lib/domain";
import { count, moment } from "@/lib/format";
import type { Change } from "@/lib/types";

/** The whole desk as one line: how many subscriptions are standing at each station right now. */
export function DeskLine({ states }: { states: { state: string; count: number }[] }) {
  const at = (names: readonly string[]) => states.filter((s) => names.includes(s.state)).reduce((n, s) => n + s.count, 0);
  const link = (names: readonly string[]) => `/transactions?${names.map((n) => `state=${n}`).join("&")}`;
  const off = [
    { label: "Exception", states: ["EXCEPTION"], tone: "text-bad", note: "Needs repair" },
    { label: "Not eligible", states: ["ELIGIBILITY_REJECTED"], tone: "text-warn", note: "Needs a decision" },
    { label: "Ended early", states: ["REJECTED", "CANCELLED", "FAILED"], tone: "text-muted", note: "Rejected, cancelled or failed" },
  ];
  return (
    <div>
      <div className="overflow-x-auto px-5 pt-3 pb-5">
        <ol className="flex min-w-[46rem]">
          {STATIONS.map((s, i) => {
            const n = at(s.states);
            const last = i === STATIONS.length - 1;
            return (
              <li key={s.key} className="relative flex-1">
                {!last && <span aria-hidden className="absolute top-[3.4rem] left-1/2 h-0.5 w-full bg-accent/35" />}
                <Link href={link(s.states)} className="group flex flex-col items-center rounded-lg pb-1 text-center">
                  <span className={cn("num h-10 text-[1.75rem] leading-10 font-semibold", n === 0 && "text-faint/60")}>{count(n)}</span>
                  <span
                    aria-hidden
                    className={cn(
                      "relative z-[1] my-1.5 size-4 rounded-full border-2 border-accent bg-surface",
                      n > 0 && (last ? "bg-accent" : "station-live bg-accent"),
                      n === 0 && "border-line-strong",
                    )}
                  />
                  <span className="text-sm text-muted group-hover:text-ink group-hover:underline">{s.label}</span>
                </Link>
              </li>
            );
          })}
        </ol>
      </div>
      <ul className="grid border-t border-line sm:grid-cols-3 sm:divide-x sm:divide-line">
        {off.map((o) => (
          <li key={o.label}>
            <Link href={link(o.states)} className="flex items-baseline gap-2.5 px-5 py-3 hover:bg-raised">
              <span className={cn("num text-xl font-semibold", o.tone)}>{count(at(o.states))}</span>
              <span className="text-sm"><span className="font-medium">{o.label}</span> <span className="text-muted">{o.note}</span></span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One subscription's place on the same line, with the time it reached each station. */
export function TransactionLine({ state, origin, timeline }: { state: string; origin: string | null; timeline: Change[] }) {
  const here = progress(state, origin, timeline.map((c) => c.to_state));
  const stopped = ["EXCEPTION", "FAILED", "REJECTED", "CANCELLED", "ELIGIBILITY_REJECTED"].includes(state);
  const done = state === "RECONCILED";
  return (
    <div className="overflow-x-auto px-5 py-5">
      <ol className="flex min-w-[46rem]">
        {STATIONS.map((s, i) => {
          const reached = i <= here;
          const current = i === here && !done;
          const time = timeline.findLast((c) => (s.states as readonly string[]).includes(c.to_state))?.at;
          return (
            <li key={s.key} className="relative flex-1 text-center" aria-current={current ? "step" : undefined}>
              {i < STATIONS.length - 1 && (
                <span aria-hidden className={cn("absolute top-[7px] left-1/2 h-0.5 w-full", i < here ? "bg-accent" : "bg-line-strong/60")} />
              )}
              <span
                aria-hidden
                className={cn(
                  "relative z-[1] mx-auto mb-2 block size-4 rounded-full border-2 bg-surface",
                  reached ? "border-accent bg-accent" : "border-line-strong",
                  current && stopped && "border-bad bg-bad",
                  current && !stopped && "station-live",
                )}
              />
              <span className={cn("block text-sm", current ? "font-semibold" : reached ? "" : "text-faint")}>{s.label}</span>
              {reached && time && <span className="num block text-xs text-muted">{moment(time)}</span>}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
