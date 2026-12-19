"use client";

import { LockKey, ShieldCheck, WarningCircle } from "@phosphor-icons/react";
import type { PersonaId, PersonaInfo, RetrievalMode } from "@/lib/types";

interface PersonaBarProps {
  personas: PersonaInfo[];
  activePersona: PersonaId;
  onSelectPersona: (id: PersonaId) => void;
  mode: RetrievalMode;
  onSelectMode: (mode: RetrievalMode) => void;
  disabled?: boolean;
}

const FALLBACK_LABELS: { id: PersonaId; label: string; level: string; dept: string }[] = [
  { id: "intern", label: "Intern", level: "L1", dept: "PUBLIC" },
  { id: "sales", label: "Sales Lead", level: "L2", dept: "SALES" },
  { id: "hr", label: "HR Manager", level: "L3", dept: "HR" },
  { id: "cfo", label: "CFO", level: "L4", dept: "EXEC" },
];

export function PersonaBar({
  personas,
  activePersona,
  onSelectPersona,
  mode,
  onSelectMode,
  disabled = false,
}: PersonaBarProps) {
  const items =
    personas.length > 0
      ? personas.map((p) => ({
          id: p.id,
          label: p.short_label.replace(/\s+L\d$/, ""),
          level: `L${p.clearance_level}`,
          dept: p.department,
        }))
      : FALLBACK_LABELS;

  return (
    <section
      aria-label="Active role clearance and retrieval mode"
      className="sticky top-14 z-30 border-b border-[#E2E8F0] bg-[#FAFAFA]/95 py-2.5 backdrop-blur-sm"
    >
      <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div
          role="radiogroup"
          aria-label="Employee clearance persona"
          className="flex items-center gap-1.5 overflow-x-auto no-scrollbar pb-0.5 lg:pb-0"
        >
          <span className="nowrap-control mr-1 flex items-center gap-1 text-xs font-medium text-[#475569]">
            <LockKey size={14} weight="bold" aria-hidden="true" />
            Role
          </span>
          {items.map((item) => {
            const active = activePersona === item.id;
            return (
              <button
                key={item.id}
                type="button"
                role="radio"
                aria-checked={active}
                disabled={disabled}
                onClick={() => onSelectPersona(item.id)}
                className={`nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-60 ${
                  active
                    ? "border-[#0F172A] bg-[#0F172A] text-white"
                    : "border-[#CBD5E1] bg-white text-[#0F172A] hover:border-[#94A3B8] hover:bg-[#F8FAFC]"
                }`}
              >
                <span>{item.label}</span>
                <span
                  className={`font-mono-num rounded px-1 py-0.5 text-[10px] font-semibold ${
                    active ? "bg-white/15 text-emerald-200" : "bg-[#F1F5F9] text-[#334155]"
                  }`}
                >
                  {item.level}
                </span>
              </button>
            );
          })}
        </div>

        <div
          role="radiogroup"
          aria-label="Retrieval execution mode"
          className="flex items-center gap-1.5 overflow-x-auto no-scrollbar"
        >
          <button
            type="button"
            role="radio"
            aria-checked={mode === "hardened_rls_rrf"}
            disabled={disabled}
            onClick={() => onSelectMode("hardened_rls_rrf")}
            className={`nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-60 ${
              mode === "hardened_rls_rrf"
                ? "border-[#059669] bg-[#ECFDF5] text-[#047857]"
                : "border-[#CBD5E1] bg-white text-[#334155] hover:bg-[#F8FAFC]"
            }`}
          >
            <ShieldCheck size={14} weight="bold" aria-hidden="true" />
            <span>Hardened RLS RRF</span>
          </button>
          <button
            type="button"
            role="radio"
            aria-checked={mode === "unsafe_postfilter"}
            disabled={disabled}
            onClick={() => onSelectMode("unsafe_postfilter")}
            className={`nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-60 ${
              mode === "unsafe_postfilter"
                ? "border-[#E11D48] bg-[#FFF1F2] text-[#BE123C]"
                : "border-[#CBD5E1] bg-white text-[#334155] hover:bg-[#F8FAFC]"
            }`}
          >
            <WarningCircle size={14} weight="bold" aria-hidden="true" />
            <span>Unsafe Post-Filter</span>
          </button>
        </div>
      </div>
    </section>
  );
}
