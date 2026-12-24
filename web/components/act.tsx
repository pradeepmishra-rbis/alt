"use client";

import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { mutate } from "swr";
import { Button, Dialog, Field, Input } from "@/components/ui";
import { ApiError, post, useApi, type Send } from "@/lib/api";
import type { Me } from "@/lib/types";

type Act = <T = unknown>(path: string, options?: Send & { done?: string }) => Promise<T | null>;
const Context = createContext<Act>(async () => null);
export const useAct = () => useContext(Context);

/**
 * Sends a change to the platform. When the API asks for a one-time code, it collects one and repeats the
 * same request under the same idempotency key, so nothing can happen twice.
 */
export function ActProvider({ children }: { children: ReactNode }) {
  const { data: me } = useApi<Me>("/me");
  const [asking, setAsking] = useState(false);
  const waiting = useRef<((ok: boolean) => void) | null>(null);

  const finish = (ok: boolean) => {
    setAsking(false);
    waiting.current?.(ok);
    waiting.current = null;
  };

  const act = useCallback<Act>(async (path, { done, ...send } = {}) => {
    const options = { ...send, key: send.key ?? crypto.randomUUID() };
    const attempt = async () => {
      const result = await post<never>(path, options);
      if (done) toast.success(done);
      await mutate(() => true, undefined, { revalidate: true });
      return result;
    };
    try {
      return await attempt();
    } catch (error) {
      if (error instanceof ApiError && error.code === "step_up_required") {
        const confirmed = await new Promise<boolean>((resolve) => {
          waiting.current = resolve;
          setAsking(true);
        });
        if (!confirmed) return null;
        try {
          return await attempt();
        } catch (second) {
          toast.error((second as Error).message);
          return null;
        }
      }
      const detail = error instanceof ApiError && error.fields?.length
        ? error.fields.map((f) => `${f.field}: ${f.problem}`).join(". ") : undefined;
      toast.error((error as Error).message, { description: detail });
      return null;
    }
  }, []);

  return (
    <Context.Provider value={act}>
      {children}
      {me && asking && <StepUp me={me} onDone={finish} />}
    </Context.Provider>
  );
}

function StepUp({ me, onDone }: { me: Me; onDone: (ok: boolean) => void }) {
  const [code, setCode] = useState("");
  const [shown, setShown] = useState<string | null>(null);
  const [problem, setProblem] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function reveal() {
    const response = await fetch(`/api/authenticator/${me.id}`);
    if (response.ok) setShown(((await response.json()) as { code: string }).code);
  }

  async function confirm(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    const response = await fetch("/api/session", {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ persona: me.id, code }),
    });
    setBusy(false);
    if (response.ok) onDone(true);
    else setProblem(((await response.json()) as { message: string }).message);
  }

  return (
    <Dialog
      open onOpenChange={() => onDone(false)} title="Confirm with a one-time code"
      description="Approvals and settlement steps need a code from your authenticator. It stays valid for five minutes."
    >
      <form onSubmit={confirm} className="space-y-4">
        <Field label="Six-digit code" error={problem}>
          <Input
            autoFocus inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required
            value={code} onChange={(e) => setCode(e.target.value)} className="num text-center text-xl tracking-[0.4em]"
          />
        </Field>
        <div className="rounded-lg border border-dashed border-line-strong p-3 text-sm">
          <p className="font-medium">Simulated authenticator</p>
          <p className="text-muted">In real use this code appears only on {me.name}&rsquo;s own device.</p>
          {shown ? (
            <button type="button" onClick={() => setCode(shown)} className="num mt-2 cursor-pointer text-lg font-semibold text-accent">
              {shown} <span className="text-sm font-normal underline">Use this code</span>
            </button>
          ) : (
            <Button look="quiet" size="sm" className="mt-2" onClick={reveal}>Show the code</Button>
          )}
        </div>
        <Button className="w-full" disabled={busy || code.length !== 6} type="submit">Confirm</Button>
      </form>
    </Dialog>
  );
}
