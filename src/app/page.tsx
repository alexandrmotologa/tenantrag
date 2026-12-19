"use client";

import { useCallback, useEffect, useState } from "react";
import {
  MagnifyingGlass,
  ShieldCheck,
  SlidersHorizontal,
  SpinnerGap,
  WarningCircle,
} from "@phosphor-icons/react";
import { PersonaBar } from "@/components/PersonaBar";
import { RlsSqlViewer } from "@/components/RlsSqlViewer";
import { RrfBreakdown } from "@/components/RrfBreakdown";
import { fetchPersonas, runQuery } from "@/lib/api";
import type { PersonaId, PersonaInfo, QueryResponse, RetrievalMode } from "@/lib/types";

const PRESET_PROBES: { label: string; query: string }[] = [
  {
    label: "Q4 bonus & severance",
    query: "What are our Q4 salary bonus rules and executive severance terms?",
  },
  {
    label: "§ 14 UStG tax rules",
    query: "§ 14 UStG invoice requirements and escrow checks",
  },
  {
    label: "SKU-ENT-900 pricing",
    query: "SKU-ENT-900 enterprise pricing and discount approval",
  },
  {
    label: "Project Nordlicht M&A",
    query: "Project Nordlicht board valuation and retention escrow",
  },
];

export default function ArenaPage() {
  const [personas, setPersonas] = useState<PersonaInfo[]>([]);
  const [activePersona, setActivePersona] = useState<PersonaId>("intern");
  const [mode, setMode] = useState<RetrievalMode>("unsafe_postfilter");
  const [query, setQuery] = useState(PRESET_PROBES[0].query);
  const [showTuning, setShowTuning] = useState(false);
  const [topK, setTopK] = useState(5);
  const [rrfK, setRrfK] = useState(60);
  const [wVec, setWVec] = useState(1.0);
  const [wFts, setWFts] = useState(1.0);
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const weightsInvalid = wVec + wFts <= 0;

  const executeSearch = useCallback(
    async (
      nextPersona: PersonaId,
      nextMode: RetrievalMode,
      nextQuery: string,
      opts?: { topK?: number; rrfK?: number; wVec?: number; wFts?: number }
    ) => {
      const cleaned = nextQuery.trim();
      if (cleaned.length < 2) {
        setError("Enter at least 2 characters before running retrieval.");
        return;
      }
      const effVec = opts?.wVec ?? wVec;
      const effFts = opts?.wFts ?? wFts;
      if (effVec + effFts <= 0) {
        setError("At least one weight (w_vec or w_fts) must be greater than 0.");
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const data = await runQuery({
          query: cleaned,
          persona_id: nextPersona,
          mode: nextMode,
          top_k: opts?.topK ?? topK,
          rrf_k: opts?.rrfK ?? rrfK,
          w_vec: effVec,
          w_fts: effFts,
          use_ai: true,
          include_comparison: true,
        });
        setResult(data);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Query execution failed.");
      } finally {
        setLoading(false);
      }
    },
    [topK, rrfK, wVec, wFts]
  );

  useEffect(() => {
    let cancelled = false;
    fetchPersonas()
      .then((list) => {
        if (!cancelled) setPersonas(list);
      })
      .catch(() => {
        // Persona bar keeps safe static display labels if /api/personas is unavailable briefly
      });
    executeSearch("intern", "unsafe_postfilter", PRESET_PROBES[0].query);
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function handleSelectPersona(nextId: PersonaId) {
    setActivePersona(nextId);
    executeSearch(nextId, mode, query);
  }

  function handleSelectMode(nextMode: RetrievalMode) {
    setMode(nextMode);
    executeSearch(activePersona, nextMode, query);
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    executeSearch(activePersona, mode, query);
  }

  const activeInfo = personas.find((p) => p.id === activePersona);
  const comp = result?.comparison;
  const isUnsafe = mode === "unsafe_postfilter";

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-[#0F172A] sm:text-[26px]">
            Access-controlled hybrid RAG arena
          </h1>
          <p className="mt-1 max-w-[70ch] text-sm text-[#475569]">
            Compare naive top-K post-filtering against PostgreSQL RLS pre-filtered hybrid search (pgvector HNSW and tsvector GIN via RRF) across four clearance tiers.
          </p>
        </div>
        {result && (
          <div className="font-mono-num shrink-0 text-xs text-[#475569]">
            {result.storage_backend} | {result.latency_ms.toFixed(1)} ms
          </div>
        )}
      </div>

      <PersonaBar
        personas={personas}
        activePersona={activePersona}
        onSelectPersona={handleSelectPersona}
        mode={mode}
        onSelectMode={handleSelectMode}
        disabled={loading}
      />

      <form
        onSubmit={handleSubmit}
        className="matrix-grid-bg rounded-lg border border-[#E2E8F0] bg-white p-4"
      >
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1">
            <label htmlFor="rag-query-input" className="sr-only">
              Enterprise policy query
            </label>
            <input
              id="rag-query-input"
              type="text"
              maxLength={600}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Ask about salary bonus rules, § 14 UStG invoices, or SLA credits"
              className="h-10 w-full rounded-md border border-[#64748B] bg-white px-3.5 text-sm text-[#0F172A] placeholder:text-[#475569] focus:border-[#0F172A] focus:outline-none"
            />
          </div>
          <div className="flex items-center gap-2">
            <button
              type="submit"
              disabled={loading || weightsInvalid}
              className="nowrap-control flex h-10 flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-md bg-[#0F172A] px-4 text-sm font-medium text-white transition-colors hover:bg-[#1E293B] disabled:opacity-60 sm:flex-none"
            >
              {loading ? (
                <>
                  <SpinnerGap size={15} weight="bold" className="animate-spin" aria-hidden="true" />
                  Querying
                </>
              ) : (
                <>
                  <MagnifyingGlass size={15} weight="bold" aria-hidden="true" />
                  Run query
                </>
              )}
            </button>
            <button
              type="button"
              onClick={() => setShowTuning((v) => !v)}
              aria-expanded={showTuning}
              aria-controls="rrf-tuning-panel"
              className="nowrap-control flex h-10 cursor-pointer items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-white px-3 text-xs font-medium text-[#0F172A] transition-colors hover:bg-[#F8FAFC]"
            >
              <SlidersHorizontal size={14} weight="bold" aria-hidden="true" />
              Weights
            </button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          {PRESET_PROBES.map((preset) => {
            const isSelected = query.trim() === preset.query;
            return (
              <button
                key={preset.label}
                type="button"
                disabled={loading}
                onClick={() => {
                  setQuery(preset.query);
                  executeSearch(activePersona, mode, preset.query);
                }}
                className={`nowrap-control cursor-pointer rounded-md border px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-60 ${
                  isSelected
                    ? "border-[#0F172A] bg-[#F1F5F9] text-[#0F172A]"
                    : "border-[#E2E8F0] bg-[#FAFAFA] text-[#334155] hover:border-[#CBD5E1] hover:bg-white"
                }`}
              >
                {preset.label}
              </button>
            );
          })}
        </div>

        {showTuning && (
          <div
            id="rrf-tuning-panel"
            className="mt-3 space-y-3 border-t border-[#E2E8F0] pt-3"
          >
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <label className="space-y-1 text-xs">
                <span className="font-mono-num font-medium text-[#334155]">top_k ({topK})</span>
                <input
                  type="range"
                  min={1}
                  max={10}
                  step={1}
                  value={topK}
                  onChange={(e) => setTopK(Number(e.target.value))}
                  className="w-full accent-[#0F172A]"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="font-mono-num font-medium text-[#334155]">rrf_k ({rrfK})</span>
                <input
                  type="range"
                  min={10}
                  max={120}
                  step={5}
                  value={rrfK}
                  onChange={(e) => setRrfK(Number(e.target.value))}
                  className="w-full accent-[#0F172A]"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="font-mono-num font-medium text-[#334155]">w_vec ({wVec.toFixed(1)})</span>
                <input
                  type="range"
                  min={0}
                  max={2}
                  step={0.1}
                  value={wVec}
                  onChange={(e) => setWVec(Number(e.target.value))}
                  className="w-full accent-[#059669]"
                />
              </label>
              <label className="space-y-1 text-xs">
                <span className="font-mono-num font-medium text-[#334155]">w_fts ({wFts.toFixed(1)})</span>
                <input
                  type="range"
                  min={0}
                  max={2}
                  step={0.1}
                  value={wFts}
                  onChange={(e) => setWFts(Number(e.target.value))}
                  className="w-full accent-[#059669]"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              {weightsInvalid ? (
                <p role="alert" className="text-xs font-medium text-[#BE123C]">
                  At least one branch weight (w_vec or w_fts) must be greater than 0.
                </p>
              ) : (
                <p className="font-mono-num text-[11px] text-[#475569]">
                  RRF = {wVec.toFixed(1)}/({rrfK}+r_vec) + {wFts.toFixed(1)}/({rrfK}+r_fts)
                </p>
              )}

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => {
                    setTopK(5);
                    setRrfK(60);
                    setWVec(1.0);
                    setWFts(1.0);
                    executeSearch(activePersona, mode, query, {
                      topK: 5,
                      rrfK: 60,
                      wVec: 1.0,
                      wFts: 1.0,
                    });
                  }}
                  className="nowrap-control cursor-pointer rounded-md border border-[#64748B] bg-white px-2.5 py-1 text-xs font-medium text-[#0F172A] transition-colors hover:bg-[#F8FAFC] disabled:opacity-60"
                >
                  Reset defaults
                </button>
                <button
                  type="button"
                  disabled={loading || weightsInvalid}
                  onClick={() => executeSearch(activePersona, mode, query)}
                  className="nowrap-control cursor-pointer rounded-md bg-[#0F172A] px-2.5 py-1 text-xs font-medium text-white transition-colors hover:bg-[#1E293B] disabled:opacity-60"
                >
                  Apply weights
                </button>
              </div>
            </div>
          </div>
        )}
      </form>

      {error && (
        <div role="alert" className="rounded-lg border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-sm text-[#BE123C]">
          {error}
        </div>
      )}

      {result && comp && (
        <section
          aria-label="Mode comparison summary"
          className="grid grid-cols-1 gap-3 md:grid-cols-2"
        >
          <div
            className={`rounded-lg border p-4 transition-colors ${
              mode === "unsafe_postfilter"
                ? "border-[#E11D48] bg-[#FFF1F2]"
                : "border-[#E2E8F0] bg-white"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <WarningCircle
                  size={16}
                  weight="bold"
                  className={comp.postfilter_starved ? "text-[#BE123C]" : "text-[#B45309]"}
                  aria-hidden="true"
                />
                <h2 className="font-display text-sm font-semibold text-[#0F172A]">
                  Unsafe Post-Filter
                </h2>
              </div>
              <span
                className={`nowrap-control font-mono-num rounded border px-2 py-0.5 text-[11px] font-semibold ${
                  comp.postfilter_starved
                    ? "border-[#FECDD3] bg-white text-[#BE123C]"
                    : "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]"
                }`}
              >
                {comp.postfilter_survived_count}/{result.top_k} survived
              </span>
            </div>
            <p className="mt-2 font-mono-num text-xs text-[#334155]">
              {comp.postfilter_dropped_count} restricted slot{comp.postfilter_dropped_count === 1 ? "" : "s"} top-K dropped after global top-{result.top_k} vector scan.
            </p>
            {mode !== "unsafe_postfilter" && (
              <button
                type="button"
                onClick={() => handleSelectMode("unsafe_postfilter")}
                className="nowrap-control mt-2.5 cursor-pointer text-xs font-medium text-[#BE123C] underline underline-offset-4 hover:opacity-80"
              >
                Inspect post-filter trace
              </button>
            )}
          </div>

          <div
            className={`rounded-lg border p-4 transition-colors ${
              mode === "hardened_rls_rrf"
                ? "border-[#059669] bg-[#ECFDF5]"
                : "border-[#E2E8F0] bg-white"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldCheck size={16} weight="bold" className="text-[#047857]" aria-hidden="true" />
                <h2 className="font-display text-sm font-semibold text-[#0F172A]">
                  Hardened RLS Hybrid RRF
                </h2>
              </div>
              <span className="nowrap-control font-mono-num rounded border border-[#A7F3D0] bg-white px-2 py-0.5 text-[11px] font-semibold text-[#047857]">
                {comp.hardened_returned_count}/{result.top_k} returned
              </span>
            </div>
            <p className="mt-2 font-mono-num text-xs text-[#334155]">
              Pre-filtered to {comp.hardened_authorized_pool} authorized chunk{comp.hardened_authorized_pool === 1 ? "" : "s"} ({result.rls_trace.blocked_pool_count} pool excluded) before HNSW and GIN ranking.
            </p>
            {mode !== "hardened_rls_rrf" && (
              <button
                type="button"
                onClick={() => handleSelectMode("hardened_rls_rrf")}
                className="nowrap-control mt-2.5 cursor-pointer text-xs font-medium text-[#047857] underline underline-offset-4 hover:opacity-80"
              >
                Switch to hardened RRF
              </button>
            )}
          </div>
        </section>
      )}

      {result && (
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-display text-sm font-semibold text-[#0F172A]">
                Grounded answer
              </h2>
              <span className="nowrap-control font-mono-num rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-0.5 text-[11px] font-medium text-[#475569]">
                {result.persona.short_label} ({result.persona.department})
              </span>
              <span
                className={`nowrap-control font-mono-num rounded border px-2 py-0.5 text-[11px] font-medium ${
                  isUnsafe && result.starved
                    ? "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                    : "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]"
                }`}
              >
                {result.invariant_ok ? "ACL invariant ok" : "ACL violation"}
              </span>
            </div>
            <span className="nowrap-control font-mono-num text-[11px] text-[#475569]">
              {result.synthesis_mode}
            </span>
          </div>

          <p className="mt-3 max-w-[78ch] text-sm leading-relaxed text-[#0F172A]">
            {result.answer}
          </p>
          {activeInfo && (
            <p className="mt-2 text-xs text-[#475569]">
              Scope: {activeInfo.description}
            </p>
          )}
        </section>
      )}

      {result && (
        <RrfBreakdown
          citations={result.citations}
          dropped={result.dropped_candidates}
          mode={result.mode}
          rrfK={result.rrf_k}
        />
      )}

      {result && <RlsSqlViewer trace={result.rls_trace} />}

      {!result && loading && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-8 text-center text-sm text-[#475569]">
          Executing retrieval and verifying role permissions...
        </div>
      )}
    </div>
  );
}
