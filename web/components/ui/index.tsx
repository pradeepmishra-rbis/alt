"use client";

import { cva, type VariantProps } from "class-variance-authority";
import { ChevronDown, X } from "lucide-react";
import { Dialog as D, Slot, Tabs as T } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/cn";
import { toneOf, type Tone } from "@/lib/domain";
import { words } from "@/lib/format";

const button = cva(
  "inline-flex items-center justify-center gap-2 rounded-lg font-semibold whitespace-nowrap transition-colors disabled:opacity-50 disabled:pointer-events-none cursor-pointer",
  {
    variants: {
      look: {
        primary: "bg-accent text-accent-ink hover:opacity-90",
        quiet: "border border-line-strong bg-surface text-ink hover:bg-raised",
        ghost: "text-muted hover:bg-raised hover:text-ink",
        danger: "border border-bad/40 bg-surface text-bad hover:bg-bad-wash",
      },
      size: { md: "h-10 px-4 text-sm", sm: "h-8 px-3 text-[0.8125rem]", icon: "size-10" },
    },
    defaultVariants: { look: "primary", size: "md" },
  },
);

export function Button({
  className, look, size, asChild, ...rest
}: ComponentProps<"button"> & VariantProps<typeof button> & { asChild?: boolean }) {
  const Tag = asChild ? Slot.Root : "button";
  return <Tag type={asChild ? undefined : "button"} className={cn(button({ look, size }), className)} {...rest} />;
}

export function Card({ className, ...rest }: ComponentProps<"section">) {
  return <section className={cn("rounded-xl border border-line bg-surface shadow-card", className)} {...rest} />;
}

export function CardHead({ title, note, children }: { title: string; note?: ReactNode; children?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-5 pt-4 pb-3">
      <div className="min-w-0">
        <h2 className="text-base font-semibold">{title}</h2>
        {note && <p className="text-sm text-muted">{note}</p>}
      </div>
      {children}
    </header>
  );
}

const TONES: Record<Tone, string> = {
  good: "bg-good-wash text-good", warn: "bg-warn-wash text-warn", bad: "bg-bad-wash text-bad",
  info: "bg-info-wash text-info", neutral: "bg-raised text-muted",
};

export function Tag({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[0.8125rem] font-medium whitespace-nowrap", TONES[tone], className)}>
      <span className="size-1.5 rounded-full bg-current" aria-hidden />
      {children}
    </span>
  );
}

export function StateTag({ state, tone }: { state: string; tone?: Tone }) {
  return <Tag tone={tone ?? toneOf(state)}>{words(state)}</Tag>;
}

export function PageHead({ title, note, children }: { title: string; note?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="font-display text-[2rem] leading-tight font-medium tracking-tight">{title}</h1>
        {note && <p className="mt-1 max-w-[70ch] text-muted">{note}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-5" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton h-5" style={{ width: `${92 - i * 9}%` }} />)}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-6 py-12 text-center">
      <p className="font-semibold">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-[52ch] text-muted">{children}</div>}
    </div>
  );
}

export function Problem({ error }: { error: Error }) {
  return (
    <div role="alert" className="m-5 rounded-lg bg-bad-wash px-4 py-3 text-bad">
      {error.message}
    </div>
  );
}

export function Dialog({
  open, onOpenChange, title, description, children, wide,
}: {
  open: boolean; onOpenChange: (open: boolean) => void; title: string; description?: ReactNode; children: ReactNode;
  wide?: boolean;
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-black/50" />
        <D.Content
          aria-describedby={description ? undefined : ""}
          className={cn(
            "fixed top-1/2 left-1/2 z-50 max-h-[90dvh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl border border-line bg-surface p-6 text-ink shadow-2xl",
            wide ? "max-w-2xl" : "max-w-md",
          )}
        >
          <div className="mb-4 flex items-start justify-between gap-4">
            <div>
              <D.Title className="font-display text-xl font-medium">{title}</D.Title>
              {description && <D.Description className="mt-1 text-sm text-muted">{description}</D.Description>}
            </div>
            <D.Close className="-mt-1 -mr-1 grid size-9 shrink-0 cursor-pointer place-items-center rounded-lg text-muted hover:bg-raised" aria-label="Close">
              <X className="size-4" />
            </D.Close>
          </div>
          {children}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

const field = "h-10 w-full rounded-lg border border-line-strong bg-surface px-3 text-ink placeholder:text-faint";

export function Field({ label, hint, error, children }: { label: string; hint?: ReactNode; error?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[0.8125rem] text-muted">{hint}</span>}
      {error && <span className="mt-1 block text-[0.8125rem] text-bad">{error}</span>}
    </label>
  );
}

export const Input = ({ className, ...rest }: ComponentProps<"input">) => <input className={cn(field, className)} {...rest} />;
export const Textarea = ({ className, ...rest }: ComponentProps<"textarea">) => (
  <textarea className={cn(field, "h-auto min-h-24 py-2", className)} {...rest} />
);
export function Select({ className, children, ...rest }: ComponentProps<"select">) {
  return (
    <span className={cn("relative block", className)}>
      <select className={cn(field, "cursor-pointer appearance-none pr-9")} {...rest}>{children}</select>
      <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
    </span>
  );
}

export const Tabs = T.Root;
export const TabPanel = T.Content;
export function TabList({ tabs }: { tabs: { value: string; label: string; count?: number }[] }) {
  return (
    <T.List className="flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((t) => (
        <T.Trigger
          key={t.value} value={t.value}
          className="-mb-px cursor-pointer border-b-2 border-transparent px-3 py-2.5 text-sm font-medium whitespace-nowrap text-muted hover:text-ink data-[state=active]:border-accent data-[state=active]:text-ink"
        >
          {t.label}
          {t.count !== undefined && <span className="num ml-1.5 text-faint">{t.count}</span>}
        </T.Trigger>
      ))}
    </T.List>
  );
}

export function Table({ head, children, label }: { head: (string | { label: string; right?: boolean })[]; children: ReactNode; label: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm" aria-label={label}>
        <thead>
          <tr className="border-b border-line text-muted">
            {head.map((h, i) => {
              const c = typeof h === "string" ? { label: h, right: false } : h;
              return <th key={i} scope="col" className={cn("px-3 py-2.5 font-medium whitespace-nowrap first:pl-5 last:pr-5", c.right && "text-right")}>{c.label}</th>;
            })}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const Row = ({ className, ...rest }: ComponentProps<"tr">) => (
  <tr className={cn("border-b border-line last:border-0 hover:bg-raised", className)} {...rest} />
);
export const Cell = ({ className, right, ...rest }: ComponentProps<"td"> & { right?: boolean }) => (
  <td className={cn("px-3 py-2.5 align-top first:pl-5 last:pr-5 [&>.num]:whitespace-nowrap", right && "num text-right whitespace-nowrap", className)} {...rest} />
);

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[repeat(auto-fit,minmax(9.5rem,1fr))] gap-x-6 gap-y-4 px-5 pb-5">
      {items.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-sm text-muted">{k}</dt>
          <dd className="num font-medium break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
