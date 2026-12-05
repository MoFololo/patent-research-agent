import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ReportViewer } from "./ReportViewer";

type Document = { document_id: string; title: string; kind: string; source: string; source_id: string; source_url: string; content_scope: string; notes: string[]; text: string; creators: string; date: string; content_hash: string; origin?: string; fetched_at?: string };
type Evidence = { citation_id: string; document_id: string; excerpt: string; source_start: number; source_end: number; score: number };
type Report = { retrieval?: { method: string; status: string; error: string | null }; query_plan?: { query_id: string; search_text: string }[]; documents: Document[]; evidence: Evidence[]; generation: { status: string; message: string }; searches: { source: string; status: string; returned: number; error: string | null }[] };
type Status = { id: string; state: string; stage: string; error: string | null };
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) throw new Error(`Request failed (${response.status}). Retry or check the local server.`);
  return response.json() as Promise<T>;
}
export function OnlineResearch() {
  const terminal = (state?: string) => ['complete', 'failed', 'cancelled', 'interrupted'].includes(state || '');
  const [operationError, setOperationError] = useState('');
  const retryId = useRef<{parent: string; id: string} | null>(null);
  const [query, setQuery] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const [run, setRun] = useState<string | null>(() => /^#online:[0-9a-f-]{36}$/i.test(location.hash) ? location.hash.slice(8) : null);
  const [queries, setQueries] = useState("");
  const [sources, setSources] = useState(["europe_pmc", "europe_pat", "crossref", "epo"]);
  const [pages, setPages] = useState(1);
  const [pageSize, setPageSize] = useState(5);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [oa, setOa] = useState(false);
  const [retriever, setRetriever] = useState("bm25");
  const [mode, setMode] = useState("online");
  const options = { sources, queries: queries.split("\n").map(q => q.trim()).filter(Boolean), pages, page_size: pageSize, date_from: dateFrom, date_to: dateTo, open_access_only: oa, retriever, mode };
  const fingerprint = JSON.stringify({ query: query.trim(), ...options });
  const saved = useQuery({ queryKey: ["online-history"], queryFn: () => request<{ runs: { id: string; query: string; created_at: string; mode: string; generation: string; state?: string }[]; unreadable: number }>("/api/online/history") });
  function openRun(id: string) { setRun(id); setViewReport(false); history.replaceState(null, "", `#online:${id}`); }

  const [viewReport, setViewReport] = useState(false);
  const pending = useRef<{ query: string; request_id: string; fingerprint: string } | null>(null);
  const submit = useMutation({
    mutationFn: () => {
      if (!pending.current || pending.current.fingerprint !== fingerprint) pending.current = { query: query.trim(), request_id: crypto.randomUUID(), fingerprint };
      return request<Status>("/api/online", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: pending.current.query, request_id: pending.current.request_id, public_query: true, ...options }) });
    },
    onSuccess: (job) => { openRun(job.id); pending.current = null; void saved.refetch(); },
    retry: false,
  });
  const status = useQuery({ queryKey: ["online-status", run], queryFn: () => request<Status>(`/api/research/${run}/status`), enabled: !!run,
    refetchInterval: (q) => q.state.error || terminal(q.state.data?.state) ? false : 750, retry: 1 });
  const report = useQuery({ queryKey: ["online-report", run], queryFn: () => request<Report>(`/api/research/${run}/report`), enabled: terminal(status.data?.state), retry: 1 });
  useEffect(() => {
    if (terminal(status.data?.state)) void saved.refetch();
  }, [status.data?.state, run]);
  const busy = submit.isPending || (!!run && !terminal(status.data?.state) && !status.error);
  return <section className="online-research panel">
    <h1>Public online research</h1>
    <p className="notice">For public or fictional questions only. To search for your own unpublished invention, use <strong>Invention search</strong>, which keeps the description private and asks you to approve every outbound query.</p>
    <p>Online mode sends the reviewed queries below to selected services: Europe PMC (biomedical papers and patent abstracts), Crossref (cross-disciplinary paper metadata), and EPO OPS (broader patents; credentials required). No filters are silently relaxed. Local library mode reuses saved materials without external search.</p>
    <details><summary>Saved research history</summary><button onClick={() => void saved.refetch()}>Refresh history</button>
      {saved.error && <p role="alert">History unavailable. Retry refresh.</p>}
      {!!saved.data?.unreadable && <p role="alert">{saved.data.unreadable} unreadable saved reports were excluded.</p>}
      {(saved.data?.runs ?? []).map(r => <p key={r.id}><button onClick={() => openRun(r.id)} disabled={busy}>{r.query} · {r.mode} · {r.state || "complete"} · {r.created_at || "legacy run"} · {r.generation}</button></p>)}
    </details>
    <p>For the public form below: questions, documents and reports are saved locally under artifacts/online. Only an explicitly configured trusted local generation service receives the question and selected evidence. Do not enter confidential inventions; no automatic redaction or privacy approval is provided.</p>
    <form onSubmit={(e) => { e.preventDefault(); if (acknowledged && query.trim() && !busy) { if (status.data?.state === "failed") pending.current = null; setRun(null); submit.mutate(); } }}>
      <label htmlFor="online-question">Public research question</label>
      <textarea id="online-question" value={query} maxLength={4000} required disabled={busy} onChange={(e) => { setQuery(e.target.value); setQueries(e.target.value.split(/[;\n]+/).map(q => q.trim()).filter(Boolean).join("\n")); setAcknowledged(false); }} placeholder="insulin delivery" />
      <fieldset disabled={busy} onChange={() => setAcknowledged(false)}>
        <label>Research mode <select aria-label="Research mode" value={mode} onChange={e => setMode(e.target.value)}><option value="online">This run: online sources</option><option value="library">Historical local library (no search requests)</option></select></label>
        <label>Reviewed queries (one per line, up to 3)<textarea aria-label="Reviewed queries" value={queries} onChange={e => setQueries(e.target.value)} /></label>
        <p>The original question is retained. Semicolon/newline clauses suggest separate queries; edit before approval. This is not confidential-data redaction.</p>
        {[["europe_pmc", "Europe PMC papers"], ["europe_pat", "Europe PMC patents"], ["crossref", "Crossref"], ["epo", "EPO OPS"]].map(([key, label]) => <label key={key}><input type="checkbox" checked={sources.includes(key)} onChange={e => setSources(e.target.checked ? [...sources, key] : sources.filter(s => s !== key))} />{label}</label>)}
        <label>Pages per query/source <input aria-label="Pages" type="number" min={1} max={3} value={pages} onChange={e => setPages(Number(e.target.value))} /></label>
        <label>Results per page <input aria-label="Results per page" type="number" min={1} max={10} value={pageSize} onChange={e => setPageSize(Number(e.target.value))} /></label>
        <label>From date <input aria-label="From date" type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} /></label>
        <label>Through date <input aria-label="Through date" type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} /></label>
        <label><input type="checkbox" checked={oa} onChange={e => setOa(e.target.checked)} />Europe PMC papers: open access only (other sources unchanged)</label>
        <label>Retriever <select aria-label="Retriever" value={retriever} onChange={e => setRetriever(e.target.value)}><option value="bm25">BM25 (no model dependency)</option><option value="embedding">Configured local embedding (no automatic fallback)</option></select></label>
      </fieldset>
      <label><input type="checkbox" checked={acknowledged} disabled={busy} onChange={(e) => setAcknowledged(e.target.checked)} /> I confirm this question and reviewed queries are public or fictional, and approve the selected services and settings (local library mode sends no search requests).</label>
      <button type="submit" disabled={!acknowledged || !query.trim() || !sources.length || options.queries.length > 3 || busy}>Start online research</button>
    </form>
    {submit.error && <p role="alert">{submit.error.message} Submit again to retry the same request.</p>}
    {status.error && <p role="alert">{status.error.message} <button onClick={() => void status.refetch()}>Retry status</button></p>}
    {status.data && <p role="status">{status.data.state} · {status.data.stage} {status.data.error}</p>}
    {operationError && <p role="alert">{operationError}</p>}
    {run && status.data && !terminal(status.data.state) && <><p>Cancellation blocks subsequent stages. Already issued HTTP/model requests may still execute until their socket timeout.</p><button disabled={status.data.state === 'cancelling'} onClick={() => { void request(`/api/research/${run}/cancel`, {method:'POST', headers:{'Content-Type':'application/json'},body:'{}'}).then(() => status.refetch()).catch(e => setOperationError(String(e))); }}>Cancel online task</button></>}
    {run && terminal(status.data?.state) && <button disabled={!report.data?.evidence.length} onClick={() => {
      if (!retryId.current || retryId.current.parent !== run) retryId.current = {parent: run, id: crypto.randomUUID()};
      void request<Status>(`/api/research/${run}/regenerate`, {method:'POST',headers:{'Content-Type':'application/json'}, body:JSON.stringify({request_id:retryId.current.id})}).then(job => {retryId.current=null;openRun(job.id);}).catch(e => setOperationError(String(e)));
    }}>Regenerate saved online evidence (no search)</button>}
    {report.error && <p role="alert">{report.error.message} <button onClick={() => void report.refetch()}>Retry report</button></p>}
    {report.data && <>
      <h2>Search outcomes</h2>
      <p>{report.data.documents.length} materials scanned · {report.data.evidence.length} selected passages. Inclusion does not establish relevance.</p>
      <button onClick={() => void saved.refetch()}>Update saved history</button>
      {report.data.retrieval && <p role="status">Retrieval: {report.data.retrieval.method} · {report.data.retrieval.status} {report.data.retrieval.error}</p>}
      {report.data.query_plan?.map(q => <p key={q.query_id}>{q.query_id}: {q.search_text}</p>)}
      {report.data.searches.map((s, i) => <p key={s.source + i}>{s.source}: {s.status} · {s.returned} results {s.error}</p>)}
      <p role="status">{report.data.generation.status === "not_generated" ? "No synthesized analysis generated" : "Generated analysis — citation integrity checked; meaning unverified"}. {report.data.generation.message}</p>
      <button onClick={() => setViewReport(!viewReport)}>{viewReport ? "View evidence" : "View and download report"}</button>
      {viewReport && run ? <ReportViewer id={run} /> : <>
        <p>Retrieval scores are ranking values, not reliability or confirmed relevance.</p>
        {report.data.documents.map(doc => <article className="online-document" key={doc.document_id}>
          <h2>{doc.title}</h2><p>{doc.kind} · {doc.source} · {doc.content_scope}</p>
          <p>{doc.origin || "current_search"} · fetched {doc.fetched_at || "see saved report"}</p><p>{doc.creators || "Creators not supplied"} · {doc.date || "Date not supplied"}</p>
          <a href={doc.source_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Original source ↗</a>
          {doc.notes.map((note, i) => <p key={i}>{note}</p>)}
          {report.data!.evidence.filter(e => e.document_id === doc.document_id).map(e => <blockquote key={e.citation_id}><strong>{e.citation_id}</strong><p>{e.excerpt}</p><small>Saved text [{e.source_start}, {e.source_end}) · ranking score {e.score.toFixed(3)}</small></blockquote>)}
          <details><summary>Saved text and provenance</summary><p>Source ID: {doc.source_id} · SHA-256: {doc.content_hash}</p><pre>{doc.text}</pre></details>
        </article>)}
      </>}
    </>}
  </section>;
}
