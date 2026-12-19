import type {
  AuditLogEntry,
  DocumentRecord,
  HealthResponse,
  PersonaId,
  PersonaInfo,
  QueryPayload,
  QueryResponse,
  SecuritySuiteResponse,
  SourceFormat,
} from "./types";

async function parseError(res: Response): Promise<string> {
  try {
    const data = (await res.json()) as { detail?: string; message?: string; error?: string };
    return data.detail || data.message || data.error || `Request failed (${res.status})`;
  } catch {
    return `Request failed (${res.status})`;
  }
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch("/api/health", { credentials: "include", cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchPersonas(): Promise<PersonaInfo[]> {
  const res = await fetch("/api/personas", { credentials: "include", cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function runQuery(payload: QueryPayload): Promise<QueryResponse> {
  const res = await fetch("/api/query", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchCorpus(personaId: PersonaId): Promise<DocumentRecord[]> {
  const res = await fetch(`/api/corpus?persona_id=${encodeURIComponent(personaId)}`, {
    credentials: "include",
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function ingestDocumentJson(payload: {
  doc_code: string;
  title: string;
  category: string;
  department: string;
  clearance_required: number;
  allowed_departments: string[];
  source_format: SourceFormat;
  content: string;
}): Promise<{ document_id: string; doc_code: string; chunks_inserted: number }> {
  const res = await fetch("/api/ingest", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function ingestDocumentFile(formData: FormData): Promise<{
  document_id: string;
  doc_code: string;
  chunks_inserted: number;
}> {
  const res = await fetch("/api/ingest/upload", {
    method: "POST",
    credentials: "include",
    body: formData,
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function deleteCorpusDocument(documentId: string): Promise<void> {
  const res = await fetch(`/api/corpus/${encodeURIComponent(documentId)}`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) throw new Error(await parseError(res));
}

export async function runSecuritySuiteApi(): Promise<SecuritySuiteResponse> {
  const res = await fetch("/api/security-suite", {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchAuditLog(limit = 50): Promise<AuditLogEntry[]> {
  const res = await fetch(`/api/audit?limit=${limit}`, {
    credentials: "include",
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}
