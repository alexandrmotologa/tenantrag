"use client";

import { useCallback, useEffect, useState } from "react";
import { DownloadSimple, Printer, SpinnerGap } from "@phosphor-icons/react";
import { LeakSuiteRunner } from "@/components/LeakSuiteRunner";
import { fetchAuditLog } from "@/lib/api";
import type { AuditLogEntry } from "@/lib/types";

export default function AuditPage() {
  const [entries, setEntries] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAudit = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchAuditLog(60);
      setEntries(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit log.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAudit();
  }, [loadAudit]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-[#0F172A]">
            Security audit and leak suite
          </h1>
          <p className="mt-1 max-w-[70ch] text-sm text-[#475569]">
            Verify zero cross-role and cross-tenant leaks across all 4 personas, inspect workspace query traces, and export compliance reports.
          </p>
        </div>

        <div className="no-print flex flex-wrap items-center gap-2">
          <a
            href="/api/audit/export?format=csv"
            className="nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] transition-colors hover:bg-[#F8FAFC]"
          >
            <DownloadSimple size={14} weight="bold" aria-hidden="true" />
            Export CSV
          </a>
          <a
            href="/api/audit/export?format=md"
            className="nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] transition-colors hover:bg-[#F8FAFC]"
          >
            <DownloadSimple size={14} weight="bold" aria-hidden="true" />
            Export Markdown
          </a>
          <button
            type="button"
            onClick={() => window.print()}
            className="nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md bg-[#0F172A] px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-[#1E293B]"
          >
            <Printer size={14} weight="bold" aria-hidden="true" />
            Print A4
          </button>
        </div>
      </div>

      <LeakSuiteRunner onSuiteComplete={() => loadAudit()} />

      <section className="rounded-lg border border-[#E2E8F0] bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-3">
          <h2 className="font-display text-sm font-semibold text-[#0F172A]">
            Workspace audit log
          </h2>
          <span className="nowrap-control font-mono-num text-xs text-[#475569]">
            {entries.length} event{entries.length === 1 ? "" : "s"}
          </span>
        </div>

        {error && (
          <div role="alert" className="m-4 rounded-md border border-[#FECDD3] bg-[#FFF1F2] px-3 py-2 text-xs text-[#BE123C]">
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-8 text-xs text-[#475569]">
            <SpinnerGap size={16} className="animate-spin" aria-hidden="true" />
            Loading audit trail...
          </div>
        ) : entries.length === 0 ? (
          <div className="px-4 py-8 text-center text-xs text-[#475569]">
            No audit events recorded for this workspace yet. Run a query in the Arena or run the leak suite above.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#FAFAFA] text-[#475569]">
                  <th className="py-2 pl-4 pr-3 font-medium">Event</th>
                  <th className="py-2 pr-3 font-medium">Role</th>
                  <th className="py-2 pr-3 font-medium">Mode</th>
                  <th className="py-2 pr-3 text-right font-medium">Returned</th>
                  <th className="py-2 pr-3 text-right font-medium">Blocked</th>
                  <th className="py-2 pr-3 font-medium">Invariant</th>
                  <th className="py-2 pr-3 text-right font-medium">Latency</th>
                  <th className="py-2 pl-2 pr-4 font-medium">Query preview</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {entries.map((e) => (
                  <tr key={e.id} className="hover:bg-[#FAFAFA]">
                    <td className="font-mono-num whitespace-nowrap py-2.5 pl-4 pr-3 font-medium text-[#0F172A]">
                      {e.event_type}
                    </td>
                    <td className="font-mono-num whitespace-nowrap py-2.5 pr-3 text-[#334155]">
                      {e.persona_id === "all_roles"
                        ? "all roles"
                        : `${e.persona_id} (L${e.clearance_level})`}
                    </td>
                    <td className="font-mono-num whitespace-nowrap py-2.5 pr-3 text-[#475569]">
                      {e.retrieval_mode}
                    </td>
                    <td className="font-mono-num whitespace-nowrap py-2.5 pr-3 text-right text-[#0F172A]">
                      {e.returned_count}
                    </td>
                    <td className="font-mono-num whitespace-nowrap py-2.5 pr-3 text-right text-[#B45309]">
                      {e.event_type === "query"
                        ? `${e.blocked_count} ${
                            e.details?.blocked_metric_kind === "topk_dropped"
                              ? "drop"
                              : "pool"
                          }`
                        : e.blocked_count}
                    </td>
                    <td className="py-2.5 pr-3">
                      <span
                        className={`nowrap-control font-mono-num rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
                          e.invariant_ok
                            ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]"
                            : "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                        }`}
                      >
                        {e.invariant_ok ? "OK" : "FAIL"}
                      </span>
                    </td>
                    <td className="font-mono-num py-2.5 pr-3 text-right text-[#475569]">
                      {e.latency_ms.toFixed(1)} ms
                    </td>
                    <td className="max-w-[240px] truncate py-2.5 pl-2 pr-4 text-[#334155]" title={e.query_preview}>
                      {e.query_preview}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
