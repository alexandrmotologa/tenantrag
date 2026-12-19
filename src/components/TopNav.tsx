"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ShieldCheck } from "@phosphor-icons/react";

const NAV_ITEMS = [
  { href: "/", label: "Arena" },
  { href: "/corpus", label: "Corpus" },
  { href: "/audit", label: "Audit" },
];

export function TopNav() {
  const pathname = usePathname();

  return (
    <header className="sticky top-0 z-40 border-b border-[#E2E8F0] bg-[#FFFFFF]/95 backdrop-blur-sm">
      <div className="mx-auto flex h-14 w-full max-w-[1320px] items-center justify-between gap-2 px-3 sm:gap-3 sm:px-6 lg:px-8">
        <Link
          href="/"
          className="nowrap-control flex items-center gap-1.5 text-[#0F172A] transition-opacity hover:opacity-80 sm:gap-2"
        >
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-[#CBD5E1] bg-[#0F172A] text-white">
            <ShieldCheck size={16} weight="bold" aria-hidden="true" />
          </span>
          <span className="font-display text-sm font-semibold tracking-tight">tenantrag</span>
        </Link>

        <nav aria-label="Primary navigation" className="flex items-center gap-1">
          {NAV_ITEMS.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`nowrap-control cursor-pointer rounded-md px-2 py-1.5 text-xs font-medium transition-colors sm:px-3 sm:text-sm ${
                  active
                    ? "bg-[#0F172A] text-white"
                    : "text-[#334155] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="hidden items-center gap-2 md:flex">
          <span className="nowrap-control font-mono-num rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-1 text-[11px] font-medium text-[#475569]">
            pgvector + tsvector RRF
          </span>
        </div>
      </div>
    </header>
  );
}
