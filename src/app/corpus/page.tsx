"use client";

import { useCallback, useEffect, useState } from "react";
import { FilePlus, LockKey, ShieldCheck, SpinnerGap, Trash } from "@phosphor-icons/react";
import {
  deleteCorpusDocument,
  fetchCorpus,
  ingestDocumentFile,
  ingestDocumentJson,
} from "@/lib/api";
import type { DocumentRecord, PersonaId, SourceFormat } from "@/lib/types";

const ROLE_OPTIONS: { id: PersonaId; label: string }[] = [
  { id: "intern", label: "Intern L1" },
  { id: "sales", label: "Sales L2" },
  { id: "hr", label: "HR L3" },
  { id: "cfo", label: "CFO L4" },
];

const DEPT_OPTIONS = ["ALL", "PUBLIC", "SALES", "HR", "FINANCE", "EXEC"];

const DEFAULT_ALLOWED_BY_OWNER: Record<string, string[]> = {
  PUBLIC: ["ALL"],
  SALES: ["SALES", "FINANCE", "EXEC"],
  HR: ["HR", "EXEC"],
  FINANCE: ["FINANCE", "EXEC"],
  EXEC: ["EXEC"],
};

function defaultAllowedForOwner(ownerDept: string): string[] {
  return DEFAULT_ALLOWED_BY_OWNER[ownerDept] ?? ["ALL"];
}

function deriveCodeFromFilename(filename: string): string {
  const stem = filename.replace(/\.[^.]+$/, "");
  const cleaned = stem
    .toUpperCase()
    .replace(/[^A-Z0-9_-]+/g, "-")
    .replace(/^[^A-Z0-9]+/, "")
    .replace(/-+/g, "-")
    .replace(/[-_]+$/, "");
  return cleaned.slice(0, 32);
}

function deriveTitleFromFilename(filename: string): string {
  const stem = filename.replace(/\.[^.]+$/, "");
  const cleaned = stem.replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
  return cleaned.slice(0, 140);
}

export default function CorpusPage() {
  const [personaId, setPersonaId] = useState<PersonaId>("intern");
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [docCode, setDocCode] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("Internal Policy");
  const [department, setDepartment] = useState("HR");
  const [clearance, setClearance] = useState(3);
  const [allowedDepts, setAllowedDepts] = useState<string[]>(["HR", "EXEC"]);
  const [sourceFormat, setSourceFormat] = useState<SourceFormat>("md");
  const [content, setContent] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const loadDocs = useCallback(async (role: PersonaId) => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchCorpus(role);
      setDocs(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load document corpus.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDocs(personaId);
  }, [personaId, loadDocs]);

  function handleOwnerDeptChange(nextDept: string) {
    setDepartment(nextDept);
    setAllowedDepts(defaultAllowedForOwner(nextDept));
  }

  function handleFileChange(file: File | null) {
    setSelectedFile(file);
    if (!file) return;
    const ext = file.name.split(".").pop()?.toLowerCase();
    if (ext === "md" || ext === "txt" || ext === "json") {
      setSourceFormat(ext);
    }
    if (!docCode.trim()) {
      const derivedCode = deriveCodeFromFilename(file.name);
      if (derivedCode) setDocCode(derivedCode);
    }
    if (!title.trim()) {
      const derivedTitle = deriveTitleFromFilename(file.name);
      if (derivedTitle.length >= 3) setTitle(derivedTitle);
    }
  }

  function toggleAllowedDept(dept: string) {
    setAllowedDepts((prev) => {
      if (dept === "ALL") return ["ALL"];
      const withoutAll = prev.filter((d) => d !== "ALL");
      if (withoutAll.includes(dept)) {
        const next = withoutAll.filter((d) => d !== dept);
        return next.length > 0 ? next : ["ALL"];
      }
      return [...withoutAll, dept];
    });
  }

  async function handleIngest(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      if (selectedFile) {
        const fd = new FormData();
        fd.append("file", selectedFile);
        fd.append("doc_code", docCode.trim());
        fd.append("title", title.trim());
        fd.append("category", category.trim());
        fd.append("department", department);
        fd.append("clearance_required", String(clearance));
        fd.append("allowed_departments", allowedDepts.join(","));
        const res = await ingestDocumentFile(fd);
        setNotice(`Indexed ${res.doc_code} (${res.chunks_inserted} chunk(s)) into your workspace.`);
      } else {
        const res = await ingestDocumentJson({
          doc_code: docCode.trim(),
          title: title.trim(),
          category: category.trim(),
          department,
          clearance_required: clearance,
          allowed_departments: allowedDepts,
          source_format: sourceFormat,
          content,
        });
        setNotice(`Indexed ${res.doc_code} (${res.chunks_inserted} chunk(s)) into your workspace.`);
      }
      setDocCode("");
      setTitle("");
      setContent("");
      setSelectedFile(null);
      await loadDocs(personaId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Document ingestion failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(docId: string, code: string) {
    setError(null);
    setNotice(null);
    try {
      await deleteCorpusDocument(docId);
      setNotice(`Removed custom document ${code} from your workspace.`);
      await loadDocs(personaId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete document.");
    }
  }

  const authorizedCount = docs.filter((d) => d.authorized_for_persona).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-[#0F172A]">
            Document clearance matrix
          </h1>
          <p className="mt-1 max-w-[70ch] text-sm text-[#475569]">
            Inspect which tenant documents are accessible under each clearance tier and upload workspace-scoped .md, .txt, or .json policies.
          </p>
        </div>

        <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar" role="radiogroup" aria-label="Preview access for role">
          {ROLE_OPTIONS.map((r) => {
            const active = personaId === r.id;
            return (
              <button
                key={r.id}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => setPersonaId(r.id)}
                className={`nowrap-control cursor-pointer rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? "border-[#0F172A] bg-[#0F172A] text-white"
                    : "border-[#CBD5E1] bg-white text-[#334155] hover:bg-[#F8FAFC]"
                }`}
              >
                {r.label}
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-sm text-[#BE123C]">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] px-4 py-3 text-sm text-[#047857]">
          {notice}
        </div>
      )}

      <section className="rounded-lg border border-[#E2E8F0] bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] px-4 py-3">
          <h2 className="font-display text-sm font-semibold text-[#0F172A]">
            Seeded and workspace corpus
          </h2>
          <span className="nowrap-control font-mono-num text-xs text-[#475569]">
            {authorizedCount}/{docs.length} authorized for {personaId}
          </span>
        </div>

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-xs text-[#475569]">
            <SpinnerGap size={16} className="animate-spin" aria-hidden="true" />
            Loading matrix...
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[740px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#FAFAFA] text-[#475569]">
                  <th className="py-2 pl-4 pr-3 font-medium">Access</th>
                  <th className="py-2 pr-3 font-medium">Code</th>
                  <th className="py-2 pr-3 font-medium">Title</th>
                  <th className="py-2 pr-3 font-medium">Tier</th>
                  <th className="py-2 pr-3 font-medium">Allowed depts</th>
                  <th className="py-2 pr-3 text-right font-medium">Chunks</th>
                  <th className="py-2 pl-2 pr-4 text-right font-medium">Scope</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {docs.map((doc) => (
                  <tr key={doc.id} className="hover:bg-[#FAFAFA]">
                    <td className="py-2.5 pl-4 pr-3">
                      {doc.authorized_for_persona ? (
                        <span className="nowrap-control inline-flex items-center gap-1 rounded border border-[#A7F3D0] bg-[#ECFDF5] px-2 py-0.5 text-[10px] font-semibold text-[#047857]">
                          <ShieldCheck size={12} weight="bold" aria-hidden="true" />
                          Allowed
                        </span>
                      ) : (
                        <span className="nowrap-control inline-flex items-center gap-1 rounded border border-[#FDE68A] bg-[#FFFBEB] px-2 py-0.5 text-[10px] font-semibold text-[#B45309]">
                          <LockKey size={12} weight="bold" aria-hidden="true" />
                          Locked
                        </span>
                      )}
                    </td>
                    <td className="font-mono-num whitespace-nowrap py-2.5 pr-3 font-semibold text-[#0F172A]">
                      {doc.doc_code}
                    </td>
                    <td className="py-2.5 pr-3 text-[#0F172A]">{doc.title}</td>
                    <td className="font-mono-num py-2.5 pr-3 text-[#334155]">
                      L{doc.clearance_required}
                    </td>
                    <td className="font-mono-num py-2.5 pr-3 text-[#475569]">
                      {doc.allowed_departments.join(", ")}
                    </td>
                    <td className="font-mono-num py-2.5 pr-3 text-right text-[#334155]">
                      {doc.chunk_count}
                    </td>
                    <td className="py-2.5 pl-2 pr-4 text-right">
                      {doc.is_seeded ? (
                        <span className="nowrap-control font-mono-num text-[11px] text-[#64748B]">
                          seeded
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleDelete(doc.id, doc.doc_code)}
                          className="nowrap-control inline-flex cursor-pointer items-center gap-1 rounded border border-[#FECDD3] bg-white px-2 py-1 text-[11px] font-medium text-[#BE123C] hover:bg-[#FFF1F2]"
                        >
                          <Trash size={12} weight="bold" aria-hidden="true" />
                          Delete
                          <span className="sr-only"> {doc.doc_code}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-lg border border-[#E2E8F0] bg-white p-4 sm:p-5">
        <div className="mb-4 flex items-center gap-2">
          <FilePlus size={18} weight="bold" className="text-[#0F172A]" aria-hidden="true" />
          <h2 className="font-display text-sm font-semibold text-[#0F172A]">
            Ingest policy document
          </h2>
        </div>

        <form onSubmit={handleIngest} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="doc-code" className="mb-1 block text-xs font-medium text-[#334155]">
                Document code
              </label>
              <input
                id="doc-code"
                required
                pattern="^[A-Za-z0-9][A-Za-z0-9_-]*$"
                maxLength={32}
                value={docCode}
                onChange={(e) => setDocCode(e.target.value)}
                placeholder="HR-RELOC-2026"
                className="h-9 w-full rounded-md border border-[#64748B] bg-white px-3 font-mono-num text-xs text-[#0F172A]"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="doc-title" className="mb-1 block text-xs font-medium text-[#334155]">
                Title
              </label>
              <input
                id="doc-title"
                required
                minLength={3}
                maxLength={140}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Relocation Stipend Addendum"
                className="h-9 w-full rounded-md border border-[#64748B] bg-white px-3 text-xs text-[#0F172A]"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label htmlFor="doc-category" className="mb-1 block text-xs font-medium text-[#334155]">
                Category
              </label>
              <input
                id="doc-category"
                required
                maxLength={64}
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="h-9 w-full rounded-md border border-[#64748B] bg-white px-3 text-xs text-[#0F172A]"
              />
            </div>
            <div>
              <label htmlFor="doc-dept" className="mb-1 block text-xs font-medium text-[#334155]">
                Owner department
              </label>
              <select
                id="doc-dept"
                value={department}
                onChange={(e) => handleOwnerDeptChange(e.target.value)}
                className="h-9 w-full rounded-md border border-[#64748B] bg-white px-2.5 text-xs text-[#0F172A]"
              >
                {["PUBLIC", "SALES", "HR", "FINANCE", "EXEC"].map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="doc-clearance" className="mb-1 block text-xs font-medium text-[#334155]">
                Clearance required
              </label>
              <select
                id="doc-clearance"
                value={clearance}
                onChange={(e) => setClearance(Number(e.target.value))}
                className="h-9 w-full rounded-md border border-[#64748B] bg-white px-2.5 font-mono-num text-xs text-[#0F172A]"
              >
                <option value={1}>L1 Public</option>
                <option value={2}>L2 Sales</option>
                <option value={3}>L3 HR</option>
                <option value={4}>L4 Executive</option>
              </select>
            </div>
            <div>
              <label htmlFor="doc-format" className="mb-1 block text-xs font-medium text-[#334155]">
                {selectedFile ? "Format (from file)" : "Format"}
              </label>
              <select
                id="doc-format"
                disabled={Boolean(selectedFile)}
                value={sourceFormat}
                onChange={(e) => setSourceFormat(e.target.value as SourceFormat)}
                className="h-9 w-full rounded-md border border-[#64748B] bg-white px-2.5 font-mono-num text-xs text-[#0F172A] disabled:bg-[#F8FAFC] disabled:text-[#64748B]"
              >
                <option value="md">Markdown (.md)</option>
                <option value="txt">Plain text (.txt)</option>
                <option value="json">JSON (.json)</option>
              </select>
            </div>
          </div>

          <fieldset>
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
              <legend className="text-xs font-medium text-[#334155]">
                Allowed departments
              </legend>
              <button
                type="button"
                onClick={() => setAllowedDepts(defaultAllowedForOwner(department))}
                className="nowrap-control cursor-pointer rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[11px] font-medium text-[#334155] transition-colors hover:bg-[#F8FAFC]"
              >
                Match owner
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {DEPT_OPTIONS.map((dept) => {
                const checked = allowedDepts.includes(dept);
                return (
                  <button
                    key={dept}
                    type="button"
                    aria-pressed={checked}
                    onClick={() => toggleAllowedDept(dept)}
                    className={`nowrap-control font-mono-num cursor-pointer rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                      checked
                        ? "border-[#059669] bg-[#ECFDF5] text-[#047857]"
                        : "border-[#CBD5E1] bg-white text-[#475569] hover:bg-[#F8FAFC]"
                    }`}
                  >
                    {dept}
                  </button>
                );
              })}
            </div>
          </fieldset>

          <div>
            <label htmlFor="doc-file" className="mb-1 block text-xs font-medium text-[#334155]">
              Upload file (optional, max 4 MB / 20,000 chars)
            </label>
            <input
              id="doc-file"
              type="file"
              accept=".md,.txt,.json"
              onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
              className="block w-full text-xs text-[#334155] file:mr-3 file:cursor-pointer file:rounded-md file:border file:border-[#CBD5E1] file:bg-[#F8FAFC] file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-[#0F172A]"
            />
          </div>

          {!selectedFile && (
            <div>
              <label htmlFor="doc-content" className="mb-1 block text-xs font-medium text-[#334155]">
                Document text (20 to 20,000 characters)
              </label>
              <textarea
                id="doc-content"
                required={!selectedFile}
                minLength={20}
                maxLength={20000}
                rows={5}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="# Policy section&#10;Enter policy rules that will be chunked and indexed with your selected clearance level."
                className="w-full rounded-md border border-[#64748B] bg-white p-3 text-xs leading-relaxed text-[#0F172A]"
              />
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="nowrap-control flex cursor-pointer items-center gap-1.5 rounded-md bg-[#0F172A] px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-[#1E293B] disabled:opacity-60"
            >
              {submitting ? (
                <>
                  <SpinnerGap size={14} weight="bold" className="animate-spin" aria-hidden="true" />
                  Indexing
                </>
              ) : (
                "Index document"
              )}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
