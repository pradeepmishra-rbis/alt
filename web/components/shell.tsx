"use client";

import {
  Activity, Blocks, Bot, BookOpenText, Check, ChevronsUpDown, FileText, Landmark, LayoutDashboard, LogOut, Menu,
  Moon, PieChart, PlayCircle, Scale, Sun, WalletCards, ArrowLeftRight, type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { DropdownMenu as M } from "radix-ui";
import { useEffect, useState, type ReactNode } from "react";
import { Toaster } from "sonner";
import useSWR, { SWRConfig } from "swr";
import { ActProvider } from "@/components/act";
import { useApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { homeFor, ROLE_NAMES, SCREENS } from "@/lib/domain";
import type { Me, Persona } from "@/lib/types";

const ICONS: Record<string, LucideIcon> = {
  "/": LayoutDashboard, "/portfolio": PieChart, "/transactions": ArrowLeftRight, "/products": Landmark,
  "/documents": FileText, "/ledger": BookOpenText, "/positions": WalletCards, "/reconciliation": Scale,
  "/assistant": Bot, "/scenarios": PlayCircle, "/operations": Activity, "/architecture": Blocks,
};

export function Shell({ children }: { children: ReactNode }) {
  return (
    <SWRConfig value={{ shouldRetryOnError: false }}>
      <ActProvider>
        <Frame>{children}</Frame>
        <Toaster position="bottom-right" richColors closeButton />
      </ActProvider>
    </SWRConfig>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const { data: me } = useApi<Me>("/me");
  const path = usePathname();
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === path;
  const screens = SCREENS.filter((s) => me && s.roles.some((r) => me.roles.includes(r)));
  const groups = [...new Set(screens.map((s) => s.group))];

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:bg-surface focus:p-2">Skip to content</a>
      {open && <button aria-label="Close menu" className="fixed inset-0 z-20 bg-black/50 lg:hidden" onClick={() => setOpenOn(null)} />}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-30 flex w-60 flex-col bg-rail text-rail-ink transition-transform lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0",
          !open && "-translate-x-full",
        )}
      >
        <Link href={me ? homeFor(me.roles) : "/"} className="flex items-center gap-2.5 px-5 pt-5 pb-6">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/icon.svg" alt="" className="size-8" />
          <span className="leading-tight">
            <span className="block font-display text-lg text-white">AITP</span>
            <span className="block text-xs text-rail-muted">Alternative investments</span>
          </span>
        </Link>
        <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3">
          {groups.map((group) => (
            <div key={group}>
              <p className="px-2 pb-1 text-xs text-rail-muted">{group}</p>
              {screens.filter((s) => s.group === group).map((s) => {
                const Icon = ICONS[s.href] ?? Blocks;
                const active = s.href === "/" ? path === "/" : path.startsWith(s.href);
                return (
                  <Link
                    key={s.href} href={s.href} aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex h-9 items-center gap-2.5 rounded-lg px-2 text-sm font-medium hover:bg-rail-active hover:text-white",
                      active && "bg-rail-active text-white",
                    )}
                  >
                    <Icon className={cn("size-4", active ? "text-[#4cc3b8]" : "text-rail-muted")} aria-hidden /> {s.label}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>
        <p className="border-t border-white/10 px-5 py-4 text-xs leading-relaxed text-rail-muted">
          A demonstration by Mitra OS Inc. All people, funds, cash and settlements are synthetic. Not investment advice.
        </p>
      </aside>
      <div className="min-w-0">
        <header className="sticky top-0 z-10 flex h-14 items-center gap-2 border-b border-line bg-plane/90 px-4 backdrop-blur sm:px-6">
          <button aria-label="Open menu" className="grid size-10 place-items-center rounded-lg hover:bg-raised lg:hidden" onClick={() => setOpenOn(path)}>
            <Menu className="size-5" />
          </button>
          <span className="text-sm text-muted max-sm:sr-only">Simulated environment</span>
          <div className="ml-auto flex items-center gap-1">
            <Theme />
            {me && <PersonMenu me={me} />}
          </div>
        </header>
        <main id="main" className="mx-auto max-w-[88rem] px-4 py-6 sm:px-6 sm:py-8">{children}</main>
      </div>
    </div>
  );
}

function Theme() {
  const [dark, setDark] = useState<boolean | null>(null);
  useEffect(() => {
    const saved = document.cookie.includes("aitp_theme=");
    const wanted = saved
      ? document.documentElement.dataset.theme === "dark"
      : window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = wanted ? "dark" : "light";
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the theme is known only in the browser
    setDark(wanted);
  }, []);
  function flip() {
    const next = !dark;
    setDark(next);
    document.documentElement.dataset.theme = next ? "dark" : "light";
    document.cookie = `aitp_theme=${next ? "dark" : "light"}; path=/; max-age=31536000; samesite=strict`;
  }
  return (
    <button onClick={flip} aria-label={dark ? "Use light theme" : "Use dark theme"} className="grid size-10 cursor-pointer place-items-center rounded-lg text-muted hover:bg-raised">
      {dark ? <Sun className="size-4.5" /> : <Moon className="size-4.5" />}
    </button>
  );
}

export function Initials({ name, className }: { name: string; className?: string }) {
  return (
    <span aria-hidden className={cn("grid size-8 shrink-0 place-items-center rounded-full bg-accent-wash text-xs font-semibold text-accent", className)}>
      {name.split(" ").map((w) => w[0]).slice(0, 2).join("")}
    </span>
  );
}

function PersonMenu({ me }: { me: Me }) {
  const router = useRouter();
  const { data: people } = useSWR<Persona[]>("/api/session", (url: string) => fetch(url).then((r) => r.json()));
  async function become(p: Persona) {
    await fetch("/api/session", {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ persona: p.id }),
    });
    window.location.assign(homeFor(p.roles));
  }
  async function leave() {
    await fetch("/api/session", { method: "DELETE" });
    router.push("/signin");
  }
  return (
    <M.Root>
      <M.Trigger className="flex cursor-pointer items-center gap-2.5 rounded-lg py-1 pr-2 pl-1 text-left hover:bg-raised">
        <Initials name={me.name} />
        <span className="leading-tight max-sm:sr-only">
          <span className="block text-sm font-semibold">{me.name}</span>
          <span className="block text-xs text-muted">{me.roles.map((r) => ROLE_NAMES[r]).join(", ")}</span>
        </span>
        <ChevronsUpDown className="size-4 text-faint" aria-hidden />
      </M.Trigger>
      <M.Portal>
        <M.Content align="end" sideOffset={6} className="z-50 max-h-[80dvh] w-72 overflow-y-auto rounded-xl border border-line bg-surface p-1.5 text-ink shadow-xl">
          <M.Label className="px-2.5 py-1.5 text-xs text-muted">Continue the demonstration as</M.Label>
          {Array.isArray(people) && people.map((p) => (
            <M.Item key={p.id} onSelect={() => become(p)} className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-1.5 outline-none data-[highlighted]:bg-raised">
              <Initials name={p.name} className="size-7" />
              <span className="flex-1 text-sm leading-tight">{p.name}<span className="block text-xs text-muted">{p.title}</span></span>
              {p.id === me.id && <Check className="size-4 text-accent" aria-label="Signed in" />}
            </M.Item>
          ))}
          <M.Separator className="my-1.5 h-px bg-line" />
          <M.Item onSelect={leave} className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm outline-none data-[highlighted]:bg-raised">
            <LogOut className="size-4 text-muted" aria-hidden /> Sign out
          </M.Item>
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}
