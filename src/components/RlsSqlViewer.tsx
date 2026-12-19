"use client";

import { useState } from "react";
import { Check, Copy, Database } from "@phosphor-icons/react";
import type { RlsSqlTrace } from "@/lib/types";

interface RlsSqlViewerProps {
  trace: RlsSqlTrace;
}

export function RlsSqlViewer({ trace }: RlsSqlViewerProps) {
  const [copied, setCopied] = useState(false);
  const isUnsafe = trace.mode === "unsafe_postfilter";

  const fullSql = [
    ...trace.set_local_statements,
    "",
    "-- Active Row-Level Security Predicate",
    trace.rls_predicate,
    "",
    "-- Execution Plan Summary",
    `-- ${trace.cte_summary}`,
  ].join("\n");

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(fullSql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <section className="rounded-lg border border-[#E2E8F0] bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <Database size={16} weight="bold" className="shrink-0 text-[#0F172A]" aria-hidden="true" />
          <h2 className="font-display text-sm font-semibold text-[#0F172A]">
            PostgreSQL RLS predicate
          </h2>
          <span
            className={`nowrap-control font-mono-num rounded border px-2 py-0.5 text-[11px] font-medium ${
              isUnsafe
                ? "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                : "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]"
            }`}
          >
            {isUnsafe ? "post-filter" : "pre-filter"}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span className="nowrap-control font-mono-num text-[11px] text-[#475569]">
            {trace.authorized_pool_count}/{trace.total_tenant_chunks} chunks visible
          </span>
          <button
            type="button"
            onClick={handleCopy}
            className="nowrap-control flex cursor-pointer items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#0F172A] transition-colors hover:bg-[#F8FAFC]"
          >
            {copied ? (
              <>
                <Check size={12} weight="bold" aria-hidden="true" />
                Copied
              </>
            ) : (
              <>
                <Copy size={12} weight="bold" aria-hidden="true" />
                Copy SQL
              </>
            )}
          </button>
        </div>
      </div>

      <div className="overflow-x-auto rounded-b-lg bg-[#0F172A] p-4">
        <pre className="font-mono-num text-xs leading-relaxed text-[#E2E8F0]">{fullSql}</pre>
      </div>
    </section>
  );
}
