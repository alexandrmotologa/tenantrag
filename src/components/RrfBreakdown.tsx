"use client";

import { EyeSlash, ShieldCheck } from "@phosphor-icons/react";
import type { ChunkHit, DroppedCandidate } from "@/lib/types";

interface RrfBreakdownProps {
  citations: ChunkHit[];
  dropped: DroppedCandidate[];
  mode: "hardened_rls_rrf" | "unsafe_postfilter";
  rrfK: number;
}

function clearanceClass(level: number): string {
  if (level >= 4) return "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]";
  if (level === 3) return "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]";
  if (level === 2) return "border-[#CBD5E1] bg-[#F1F5F9] text-[#334155]";
  return "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]";
}

export function RrfBreakdown({ citations, dropped, mode, rrfK }: RrfBreakdownProps) {
  const maxRrf = citations.reduce((acc, c) => Math.max(acc, c.rrf_score), 0.0001);

  return (
    <section className="space-y-4">
      {mode === "unsafe_postfilter" && dropped.length > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-[#FECDD3] bg-[#FFF1F2] p-4"
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <EyeSlash size={16} weight="bold" className="shrink-0 text-[#BE123C]" aria-hidden="true" />
              <h3 className="font-display text-sm font-semibold text-[#881337]">
                Post-filter discarded {dropped.length} vector slot{dropped.length === 1 ? "" : "s"}
              </h3>
            </div>
            <span className="nowrap-control font-mono-num rounded border border-[#FECDD3] bg-white px-2 py-0.5 text-[11px] font-medium text-[#BE123C]">
              body redacted (demo metadata)
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[540px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#FECDD3] text-[#881337]">
                  <th className="py-1.5 pr-3 font-medium">Vec rank</th>
                  <th className="py-1.5 pr-3 font-medium">Document</th>
                  <th className="py-1.5 pr-3 font-medium">Required tier</th>
                  <th className="py-1.5 pr-3 font-medium">Cosine</th>
                  <th className="py-1.5 font-medium">Redacted status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#FECDD3]/60">
                {dropped.map((d) => (
                  <tr key={d.chunk_id}>
                    <td className="font-mono-num py-2 pr-3 font-semibold text-[#881337]">
                      #{d.vec_rank}
                    </td>
                    <td className="font-mono-num whitespace-nowrap py-2 pr-3 font-medium text-[#0F172A]">
                      {d.doc_code}
                      {d.chunk_label ? (
                        <span className="ml-1 text-[10px] font-normal text-[#64748B]">
                          #{d.chunk_label}
                        </span>
                      ) : null}
                    </td>
                    <td className="py-2 pr-3">
                      <span
                        className={`nowrap-control font-mono-num rounded border px-1.5 py-0.5 text-[10px] font-semibold ${clearanceClass(d.clearance_required)}`}
                      >
                        L{d.clearance_required} {d.allowed_departments.join("/")}
                      </span>
                    </td>
                    <td className="font-mono-num py-2 pr-3 text-[#475569]">
                      {d.cosine_similarity.toFixed(4)}
                    </td>
                    <td className="py-2 text-[#881337]">{d.redacted_preview}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-3">
          <div className="flex items-center gap-2">
            <ShieldCheck size={16} weight="bold" className="shrink-0 text-[#047857]" aria-hidden="true" />
            <h2 className="font-display text-sm font-semibold text-[#0F172A]">
              {mode === "unsafe_postfilter"
                ? "Global vector top-K survivors (no lexical branch)"
                : "Vector rank, lexical rank, RRF fusion"}
            </h2>
          </div>
          <span className="nowrap-control font-mono-num text-[11px] text-[#475569]">
            {mode === "unsafe_postfilter"
              ? `naive vector-only | ${citations.length} survived`
              : `k=${rrfK} | ${citations.length} authorized`}
          </span>
        </div>

        {citations.length === 0 ? (
          <div className="px-4 py-8 text-center">
            <p className="text-sm font-medium text-[#0F172A]">
              Zero authorized chunks survived retrieval.
            </p>
            <p className="mt-1 text-xs text-[#475569]">
              Switch to Hardened RLS RRF or select a higher clearance role to inspect eligible policy excerpts.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-[#E2E8F0]">
            {citations.map((hit, idx) => {
              const barWidth = Math.max(6, Math.round((hit.rrf_score / maxRrf) * 100));
              return (
                <article key={hit.id} className="p-4 transition-colors hover:bg-[#FAFAFA]">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="nowrap-control font-mono-num rounded border border-[#E2E8F0] bg-[#F8FAFC] px-1.5 py-0.5 text-[11px] font-semibold text-[#0F172A]">
                          #{idx + 1}
                        </span>
                        <span className="nowrap-control font-mono-num text-xs font-semibold text-[#0F172A]">
                          {hit.doc_code}
                          {hit.chunk_label ? (
                            <span className="ml-1 text-[10px] font-normal text-[#64748B]">
                              #{hit.chunk_label}
                            </span>
                          ) : null}
                        </span>
                        <span
                          className={`nowrap-control font-mono-num rounded border px-1.5 py-0.5 text-[10px] font-semibold ${clearanceClass(hit.clearance_required)}`}
                        >
                          L{hit.clearance_required}
                        </span>
                        <span className="nowrap-control font-mono-num rounded border border-[#E2E8F0] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#475569]">
                          {hit.allowed_departments.join(", ")}
                        </span>
                        <span className="text-xs font-medium text-[#475569]">
                          {hit.section_title}
                        </span>
                      </div>
                      <p className="max-w-[75ch] text-sm leading-relaxed text-[#334155]">
                        {hit.content}
                      </p>
                      {hit.rrf_formula && (
                        <p className="font-mono-num text-[11px] text-[#475569]">
                          score math: {hit.rrf_formula} = {hit.rrf_score.toFixed(5)}
                        </p>
                      )}
                    </div>

                    <div className="grid shrink-0 grid-cols-3 gap-1.5 rounded-md border border-[#E2E8F0] bg-[#FAFAFA] p-2 sm:gap-2 sm:p-2.5 lg:w-[290px]">
                      <div className="min-w-0">
                        <div className="whitespace-nowrap text-[10px] font-medium text-[#475569]">Vector rank</div>
                        <div className="font-mono-num whitespace-nowrap text-xs font-semibold text-[#0F172A]">
                          {hit.vec_rank !== null ? `#${hit.vec_rank}` : "none"}
                        </div>
                        <div className="font-mono-num whitespace-nowrap text-[10px] text-[#475569]">
                          cos {hit.cosine_similarity.toFixed(3)}
                        </div>
                      </div>
                      <div className="min-w-0 border-x border-[#E2E8F0] px-1.5 sm:px-2">
                        <div className="whitespace-nowrap text-[10px] font-medium text-[#475569]">Lexical rank</div>
                        <div
                          className="font-mono-num whitespace-nowrap text-xs font-semibold text-[#0F172A]"
                          title={
                            hit.fts_rank === null
                              ? "No matching query terms in tsvector; vector rank contributes alone."
                              : undefined
                          }
                        >
                          {hit.fts_rank !== null ? `#${hit.fts_rank}` : "none"}
                        </div>
                        <div className="font-mono-num whitespace-nowrap text-[10px] text-[#475569]">
                          ts {hit.ts_rank.toFixed(3)}
                        </div>
                      </div>
                      <div className="min-w-0 pl-0.5 sm:pl-1">
                        <div className="whitespace-nowrap text-[10px] font-medium text-[#047857]">
                          {mode === "unsafe_postfilter" ? "Vec baseline" : "RRF score"}
                        </div>
                        <div className="font-mono-num whitespace-nowrap text-xs font-semibold text-[#047857]">
                          {hit.rrf_score.toFixed(5)}
                        </div>
                        <div className="mt-1 h-1 w-full rounded-full bg-[#E2E8F0]">
                          <div
                            className="h-1 rounded-full bg-[#059669]"
                            style={{ width: `${barWidth}%` }}
                          />
                        </div>
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
