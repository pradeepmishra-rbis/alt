"use client";

import { ArrowRight } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";
import { Initials } from "@/components/shell";
import { Loading, Problem } from "@/components/ui";
import { homeFor, STATIONS } from "@/lib/domain";
import type { Persona } from "@/lib/types";

const DUTIES: Record<string, string> = {
  eleanor: "Sees only their own portfolio and subscriptions",
  ravi: "Has little cash, useful for a funding failure",
  priya: "Prepares subscriptions and investigates issues",
  marcus: "Approves, repairs exceptions, runs matching",
  helena: "Reviews large commitments and identity checks",
  tomas: "Releases simulated settlement instructions",
  grace: "Owns the ledger and approves corrections",
  owen: "Reads everything, changes nothing",
  sam: "Watches the platform, sees no investor data",
};

async function people(url: string): Promise<Persona[]> {
  const response = await fetch(url);
  const body = await response.json();
  if (!response.ok) throw new Error(body.message);
  return body;
}

export function SignIn() {
  const { data, error } = useSWR("/api/session", people, { errorRetryInterval: 3000 });
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const next = useSearchParams().get("next");

  async function enter(p: Persona) {
    setBusy(p.id);
    const response = await fetch("/api/session", {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ persona: p.id }),
    });
    if (!response.ok) {
      setBusy(null);
      setProblem(((await response.json()) as { message: string }).message);
      return;
    }
    // Only paths inside this site are followed.
    window.location.assign(next && /^\/[a-z]/.test(next) ? next : homeFor(p.roles));
  }

  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <section className="flex flex-col justify-between gap-12 bg-rail px-6 py-8 text-rail-ink sm:px-12 lg:py-12">
        <div className="flex items-center gap-2.5">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/icon.svg" alt="" className="size-9" />
          <span className="font-display text-xl text-white">AITP</span>
        </div>
        <div>
          <h1 className="max-w-[16ch] font-display text-4xl leading-[1.1] text-white sm:text-5xl">
            Every private-market subscription, from order to reconciled.
          </h1>
          <ol className="mt-10 grid max-w-md grid-cols-[auto_1fr] gap-x-4" aria-label="Stages of a subscription">
            {STATIONS.map((s, i) => (
              <li key={s.key} className="contents">
                <span className="flex flex-col items-center" aria-hidden>
                  <span className={`size-3 rounded-full border-2 ${i === STATIONS.length - 1 ? "border-[#f0b849] bg-[#f0b849]" : "border-[#4cc3b8] bg-rail"}`} />
                  {i < STATIONS.length - 1 && <span className="h-5 w-0.5 bg-[#4cc3b8]/60" />}
                </span>
                <span className="-mt-1.5 text-sm">{s.label}</span>
              </li>
            ))}
          </ol>
        </div>
        <p className="max-w-[52ch] text-sm text-rail-muted">
          A demonstration by Mitra OS Inc. It holds no real accounts, moves no real money and is not connected to any
          institution. Every person and fund here is invented. Nothing here is investment, legal or tax advice.
        </p>
      </section>
      <section className="flex items-center px-4 py-10 sm:px-12">
        <div className="w-full max-w-xl">
          <h2 className="font-display text-2xl font-medium">Choose who to sign in as</h2>
          <p className="mt-1 text-muted">Each person has a different job, so each sees different screens and actions.</p>
          {error && <div className="-mx-5"><Problem error={error} /></div>}
          {problem && <div className="-mx-5"><Problem error={new Error(problem)} /></div>}
          {!data && !error && <Loading rows={6} />}
          <ul className="mt-6 divide-y divide-line overflow-hidden rounded-xl border border-line bg-surface">
            {data?.map((p) => (
              <li key={p.id}>
                <button
                  onClick={() => enter(p)} disabled={busy !== null}
                  className="group flex w-full cursor-pointer items-center gap-3 px-4 py-3 text-left hover:bg-raised disabled:opacity-60"
                >
                  <Initials name={p.name} className="size-9" />
                  <span className="min-w-0 flex-1 leading-snug">
                    <span className="font-semibold">{p.name}</span> <span className="text-muted">{p.title}</span>
                    <span className="block text-sm text-muted">{DUTIES[p.id]}</span>
                  </span>
                  <ArrowRight className="size-4 text-faint transition-transform group-hover:translate-x-0.5" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </main>
  );
}
