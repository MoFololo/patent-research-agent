import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ReportViewer } from "./ReportViewer";

type Document = { document_id: string; title: string; kind: string; source: string; source_id: string; source_url: string; content_scope: string; notes: string[]; text: string; creators: string; date: string; content_hash: string };
type Evidence = { citation_id: string; document_id: string; excerpt: string; source_start: number; source_end: number; score: number };
type Report = { documents: Document[]; evidence: Evidence[]; generation: { status: string; message: string }; searches: { source: string; status: string; returned: number; error: string | null }[] };
type Status = { id: string; state: string; stage: string; error: string | null };
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) throw new Error(`Request failed (${response.status}). Retry or check the local server.`);
  return response.json() as Promise<T>;
}
export function OnlineResearch() {
  const [query, setQuery] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const [run, setRun] = useState<string | null>(null);
  const [viewReport, setViewReport] = useState(false);
  const pending = useRef<{ query: string; request_id: string } | null>(null);
  const submit = useMutation({
    mutationFn: () => {
      if (!pending.current || pending.current.query !== query.trim()) pending.current = { query: query.trim(), request_id: crypto.randomUUID() };
      return request<Status>("/api/online", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...pending.current, public_query: true }) });
    },
    onSuccess: (job) => { setRun(job.id); setViewReport(false); pending.current = null; },
    retry: false,
  });
  const status = useQuery({ queryKey: ["online-status", run], queryFn: () => request<Status>(`/api/research/${run}/status`), enabled: !!run,
    refetchInterval: (q) => q.state.error || ["complete", "failed"].includes(q.state.data?.state ?? "") ? false : 750, retry: 1 });
  const report = useQuery({ queryKey: ["online-report", run], queryFn: () => request<Report>(`/api/research/${run}/report`), enabled: status.data?.state === "complete", retry: 1 });
  const busy = submit.isPending || (!!run && !["complete", "failed"].includes(status.data?.state ?? "") && !status.error);
  return <section className="online-research panel">
    <h1>Public online research</h1>
    <p>Your question is sent to <strong>Europe PMC</strong>: MED papers and EPO/PAT biological patent abstracts. This is a limited biomedical collection, not a global patent search. Accessible open-access article XML is fetched from the same service.</p>
    <p>Questions, documents and reports are saved locally under artifacts/online. Only an explicitly configured trusted local generation service receives the question and selected evidence. Do not enter confidential inventions; no automatic redaction or privacy approval is provided.</p>
    <form onSubmit={(e) => { e.preventDefault(); if (acknowledged && query.trim() && !busy) { if (status.data?.state === "failed") pending.current = null; setRun(null); submit.mutate(); } }}>
      <label htmlFor="online-question">Public research question</label>
      <textarea id="online-question" value={query} maxLength={4000} required disabled={busy} onChange={(e) => { setQuery(e.target.value); setAcknowledged(false); }} placeholder="insulin delivery" />
      <label><input type="checkbox" checked={acknowledged} disabled={busy} onChange={(e) => setAcknowledged(e.target.checked)} /> I confirm this question is public or fictional and may be sent to Europe PMC.</label>
      <button type="submit" disabled={!acknowledged || !query.trim() || busy}>Start online research</button>
    </form>
    {submit.error && <p role="alert">{submit.error.message} Submit again to retry the same request.</p>}
    {status.error && <p role="alert">{status.error.message} <button onClick={() => void status.refetch()}>Retry status</button></p>}
    {status.data && <p role="status">{status.data.state} · {status.data.stage} {status.data.error}</p>}
    {report.error && <p role="alert">{report.error.message} <button onClick={() => void report.refetch()}>Retry report</button></p>}
    {report.data && <>
      <h2>Search outcomes</h2>
      {report.data.searches.map(s => <p key={s.source}>{s.source}: {s.status} · {s.returned} results {s.error}</p>)}
      <p role="status">{report.data.generation.status === "not_generated" ? "No synthesized analysis generated / 未生成综合分析" : "Generated analysis — citation integrity checked; meaning unverified"}. {report.data.generation.message}</p>
      <button onClick={() => setViewReport(!viewReport)}>{viewReport ? "View evidence" : "View and download report"}</button>
      {viewReport && run ? <ReportViewer id={run} /> : <>
        <p>BM25 scores are ranking values, not reliability or confirmed relevance.</p>
        {report.data.documents.map(doc => <article className="online-document" key={doc.document_id}>
          <h2>{doc.title}</h2><p>{doc.kind} · {doc.source} · {doc.content_scope}</p>
          <p>{doc.creators || "Creators not supplied"} · {doc.date || "Date not supplied"}</p>
          <a href={doc.source_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Original source ↗</a>
          {doc.notes.map((note, i) => <p key={i}>{note}</p>)}
          {report.data!.evidence.filter(e => e.document_id === doc.document_id).map(e => <blockquote key={e.citation_id}><strong>{e.citation_id}</strong><p>{e.excerpt}</p><small>Saved text [{e.source_start}, {e.source_end}) · BM25 {e.score.toFixed(3)}</small></blockquote>)}
          <details><summary>Saved text and provenance</summary><p>Source ID: {doc.source_id} · SHA-256: {doc.content_hash}</p><pre>{doc.text}</pre></details>
        </article>)}
      </>}
    </>}
  </section>;
}
