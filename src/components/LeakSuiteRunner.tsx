"use client";

import { useState } from "react";
import { CheckCircle, DownloadSimple, Play, ShieldWarning, SpinnerGap } from "@phosphor-icons/react";
import { runSecuritySuiteApi } from "@/lib/api";
import type { SecuritySuiteResponse } from "@/lib/types";

interface LeakSuiteRunnerProps {
  onSuiteComplete?: (result: SecuritySuiteResponse) => void;
}

export function LeakSuiteRunner({ onSuiteComplete }: LeakSuiteRunnerProps) {
  const [result, setResult] = useState<SecuritySuiteResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleRun() {
    setRunning(true);
    setError(null);
    try {
      const data = await runSecuritySuiteApi();
      setResult(data);
      onSuiteComplete?.(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run security suite.");
    } finally {
      setRunning(false);
    }
  }

  function downloadBlob(content: string, mimeType: string, filename: string) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function exportSuiteJson() {
    if (!result) return;
    downloadBlob(
      JSON.stringify(result, null, 2),
      "application/json;charset=utf-8",
      "tenantrag-leak-suite.json"
    );
  }

  function exportSuiteMarkdown() {
    if (!result) return;
    const rows = result.assertions.map(
      (a) =>
        `| ${a.id} | ${a.passed ? "PASS" : "FAIL"} | ${a.persona_id} | ${a.title.replace(/\|/g, "\\|")} | ${a.actual.replace(/\|/g, "\\|")} | ${a.latency_ms.toFixed(1)} ms |`
    );
    const md = [
      "# tenantrag 12-Assertion Leak Suite Report",
      "",
      `- Executed at: \`${result.executed_at}\``,
      `- Backend: \`${result.storage_backend}\``,
      `- Result: \`${result.passed_count}/${result.total_assertions}\` passed (${result.zero_leaks_verified ? "0 leaks" : "failures detected"})`,
      `- Total latency: \`${result.total_latency_ms.toFixed(1)} ms\``,
      "",
      "| ID | Status | Role | Assertion | Actual | Time |",
      "| --- | --- | --- | --- | --- | ---: |",
      ...rows,
      "",
    ].join("\n");
    downloadBlob(md, "text/markdown;charset=utf-8", "tenantrag-leak-suite.md");
  }

  return (
    <section className="rounded-lg border border-[#E2E8F0] bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-4 py-3.5">
        <div>
          <h2 className="font-display text-sm font-semibold text-[#0F172A]">
            Automated 12-assertion leak test
          </h2>
          <p className="mt-0.5 text-xs text-[#475569]">
            Tests fail-closed GUCs, L1 to L4 clearance, department boundaries, cross-tenant isolation, and ACL invariant errors.
          </p>
        </div>

        <button
          type="button"
          onClick={handleRun}
          disabled={running}
          className="nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md bg-[#0F172A] px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-[#1E293B] disabled:opacity-60"
        >
          {running ? (
            <>
              <SpinnerGap size={14} weight="bold" className="animate-spin" aria-hidden="true" />
              Running checks
            </>
          ) : (
            <>
              <Play size={14} weight="fill" aria-hidden="true" />
              Run leak suite
            </>
          )}
        </button>
      </div>

      {error && (
        <div role="alert" className="m-4 rounded-md border border-[#FECDD3] bg-[#FFF1F2] px-3 py-2 text-xs text-[#BE123C]">
          {error}
        </div>
      )}

      {!result && !running && !error && (
        <div className="px-4 py-8 text-center text-xs text-[#475569]">
          No suite run recorded in this view yet. Run the suite to execute live assertions against the active backend.
        </div>
      )}

      {result && (
        <div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] bg-[#FAFAFA] px-4 py-3">
            <div className="flex items-center gap-2">
              {result.zero_leaks_verified ? (
                <CheckCircle size={18} weight="fill" className="text-[#059669]" aria-hidden="true" />
              ) : (
                <ShieldWarning size={18} weight="fill" className="text-[#E11D48]" aria-hidden="true" />
              )}
              <span className="font-mono-num text-sm font-semibold text-[#0F172A]">
                {result.passed_count}/{result.total_assertions} passed
              </span>
              <span
                className={`nowrap-control font-mono-num rounded border px-2 py-0.5 text-[11px] font-medium ${
                  result.zero_leaks_verified
                    ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]"
                    : "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                }`}
              >
                {result.zero_leaks_verified ? "0 leaks" : `${result.failed_count} failed`}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono-num text-xs text-[#475569]">
                {result.storage_backend} | {result.total_latency_ms.toFixed(1)} ms
              </span>
              <button
                type="button"
                onClick={exportSuiteJson}
                className="no-print nowrap-control flex cursor-pointer items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
              >
                <DownloadSimple size={12} weight="bold" aria-hidden="true" />
                Suite JSON
              </button>
              <button
                type="button"
                onClick={exportSuiteMarkdown}
                className="no-print nowrap-control flex cursor-pointer items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
              >
                <DownloadSimple size={12} weight="bold" aria-hidden="true" />
                Suite MD
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] text-[#475569]">
                  <th className="py-2 pl-4 pr-3 font-medium">ID</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 pr-3 font-medium">Assertion</th>
                  <th className="py-2 pr-3 font-medium">Role</th>
                  <th className="py-2 pr-3 font-medium">Actual result</th>
                  <th className="py-2 pl-2 pr-4 text-right font-medium">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {result.assertions.map((a) => (
                  <tr key={a.id} className="hover:bg-[#FAFAFA]">
                    <td className="font-mono-num py-2.5 pl-4 pr-3 font-semibold text-[#0F172A]">
                      {a.id}
                    </td>
                    <td className="py-2.5 pr-3">
                      <span
                        className={`nowrap-control font-mono-num rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
                          a.passed
                            ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]"
                            : "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                        }`}
                      >
                        {a.passed ? "PASS" : "FAIL"}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 font-medium text-[#0F172A]">{a.title}</td>
                    <td className="font-mono-num py-2.5 pr-3 text-[#475569]">{a.persona_id}</td>
                    <td className="font-mono-num max-w-[280px] truncate py-2.5 pr-3 text-[#334155]" title={a.actual}>
                      {a.actual}
                    </td>
                    <td className="font-mono-num py-2.5 pl-2 pr-4 text-right text-[#475569]">
                      {a.latency_ms.toFixed(1)} ms
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
