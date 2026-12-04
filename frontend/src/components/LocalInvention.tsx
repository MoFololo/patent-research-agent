import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { request } from '../api';
import { ReportViewer } from './ReportViewer';

type Draft = { id: string; features: string[]; queries: string[]; model: string };
type Review = { id: string; sha256: string; envelope: unknown };
type Status = { id: string; state: string; stage: string; error: string | null; in_flight?: string | null; checkpoint?: boolean; created_at?: string; parent_run_id?: string; generation?: string };
type Evidence = { citation_id: string; excerpt: string; content_scope: string; source_url: string };
const terminal = (state?: string) => ['complete', 'failed', 'cancelled', 'interrupted'].includes(state || '');
const post = <T,>(path: string, value: unknown) => request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) }, 120000);

export function LocalInvention() {
  const [invention, setInvention] = useState('');
  const [draft, setDraft] = useState<Draft | null>(null);
  const [queries, setQueries] = useState('');
  const [sources, setSources] = useState(['europe_pmc', 'europe_pat']);
  const [review, setReview] = useState<Review | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [run, setRun] = useState<string | null>(() => /^#private:[0-9a-f-]{36}$/i.test(location.hash) ? location.hash.slice(9) : null);
  const [view, setView] = useState(false);
  const pending = useRef<string | null>(null);
  const retryId = useRef<{parent: string; id: string} | null>(null);
  const runtime = useQuery({ queryKey: ['runtime'], queryFn: () => request<{state: string; model: string; message: string; action?: string}>('/api/runtime'), refetchInterval: 30000, retry: false });
  const saved = useQuery({ queryKey: ['private-history'], queryFn: () => request<{runs: (Status & {updated_at?: string})[]; unreadable?: number}>('/api/inventions/history'), retry: false });
  function openRun(id: string) { setRun(id); setView(false); history.replaceState(null, '', `#private:${id}`); }

  const status = useQuery({ queryKey: ['private-status', run], queryFn: () => request<Status>(`/api/research/${run}/status`), enabled: !!run,
    refetchInterval: q => q.state.error || terminal(q.state.data?.state) ? false : 1000 });
  const evidence = useQuery({ queryKey: ['private-evidence', run], queryFn: () => request<{ evidence: Evidence[]; documents?: {document_id: string; title: string; kind: string; content_scope: string; notes: string[]}[]; searches?: { source: string; kind: string; status: string; returned: number; error?: string }[]; features?: string[]; generation?: { status: string; message: string } }>(`/api/research/${run}/candidates`), enabled: terminal(status.data?.state) && (status.data?.state === 'complete' || !!status.data?.checkpoint) });
  const running = busy || (!!run && !status.error && !terminal(status.data?.state));
  useEffect(() => { if (terminal(status.data?.state)) void saved.refetch(); }, [run, status.data?.state]);
  function invalidate() { setReview(null); setApproved(false); pending.current = null; }
  async function action(fn: () => Promise<void>) { setBusy(true); setError(''); try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : 'Local request failed'); } finally { setBusy(false); } }
  return <details open={run || draft ? true : undefined}><summary>Local invention → approved search → comparison report</summary>
    <p>The original invention stays on this Mac and the approved SSH model server. Enable the trusted storage/server settings before entering private text. Queries may disclose the invention: rewriting is not reliable anonymization. Reports and drafts stay in artifacts/private; downloads contain private content.</p>
    <p role="status">Model service: {runtime.data?.state || (runtime.error ? 'unavailable' : 'checking')} · {runtime.data?.model} {runtime.data?.message} {runtime.data?.action}</p>
    <button onClick={() => void runtime.refetch()}>Check model service</button>
    <details><summary>Private research history</summary><button onClick={() => void saved.refetch()}>Refresh private history</button>
      {saved.error && <p role="alert">Private history unavailable. Retry refresh.</p>}
      {!!saved.data?.unreadable && <p role="alert">{saved.data.unreadable} unreadable saved records were excluded; original files are preserved.</p>}
      {(saved.data?.runs ?? []).map(item => <p key={item.id}><button onClick={() => openRun(item.id)} disabled={busy}>Open {item.id.slice(0, 8)} · {item.state} {item.generation ? `· ${item.generation}` : ''} · {item.created_at || 'legacy time'} {item.parent_run_id ? '· regenerated version' : ''}</button></p>)}
    </details>
    <label>Original invention (local)<textarea aria-label="Original invention" maxLength={4000} value={invention} disabled={running} onChange={e => { setInvention(e.target.value); setDraft(null); invalidate(); }} /></label>
    <button disabled={running || !invention.trim()} onClick={() => void action(async () => { const d = await post<Draft>('/api/inventions', { invention }); setDraft(d); setQueries(d.queries.join('\n')); invalidate(); setRun(null); history.replaceState(null, '', location.pathname + location.search); })}>Prepare with local model</button>
    {draft && <><p>Model: {draft.model}</p><ul>{draft.features.map((f, i) => <li key={i}>{f}</li>)}</ul>
      <label>Proposed outbound queries (edit before review)<textarea aria-label="Local outbound queries" value={queries} disabled={running} onChange={e => { setQueries(e.target.value); invalidate(); }} /></label>
      <fieldset disabled={running}>{[['europe_pmc', 'Europe PMC papers'], ['europe_pat', 'Europe PMC patents'], ['crossref', 'Crossref'], ['epo', 'EPO OPS (credentials required)']].map(([key, name]) => <label key={key}><input type="checkbox" checked={sources.includes(key)} onChange={e => { setSources(e.target.checked ? [...sources, key] : sources.filter(s => s !== key)); invalidate(); }} />{name}</label>)}</fieldset>
      <p>BM25 · one page · three results per query/source · no date filter. Fetch available article body or patent sections from selected providers. Abstract-only results are labeled.</p>
      <button disabled={running || !sources.length} onClick={() => void action(async () => { setReview(await post<Review>(`/api/inventions/${draft.id}/review`, { queries: queries.split('\n').map(q => q.trim()).filter(Boolean), sources })); setApproved(false); })}>Review exact disclosure plan</button>
      {review && <><pre>{JSON.stringify(review.envelope, null, 2)}</pre><label><input type="checkbox" checked={approved} disabled={running} onChange={e => setApproved(e.target.checked)} />I approve these queries, recipients, parameters and public-document fetches.</label>
        <button disabled={running || !approved} onClick={() => void action(async () => { const id = pending.current || crypto.randomUUID(); pending.current = id; openRun(id); const s = await post<Status>(`/api/inventions/${draft.id}/run`, { review_id: review.id, sha256: review.sha256, approved, request_id: id }); setRun(s.id); pending.current = null; setApproved(false); })}>Approve and run</button></>}
    </>}
    {error && <p role="alert">{error}</p>}
    {status.error && <p role="alert">{status.error.message}<button onClick={() => void status.refetch()}>Refresh task status</button></p>}
    {status.data && <p role="status">{status.data.state} · {status.data.stage} {status.data.error}</p>}
    {run && status.data && !terminal(status.data.state) && <><p>{status.data.in_flight || 'No request currently in flight.'} Cancellation stops subsequent stages; a request already issued may continue until its socket timeout. The remote server may finish a submitted model call.</p><button disabled={status.data.state === 'cancelling'} onClick={() => void action(async () => { await post(`/api/research/${run}/cancel`, {}); await status.refetch(); })}>Cancel task</button></>}
    {run && terminal(status.data?.state) && <><p>Search failures are retained separately. Retry generation uses only saved evidence and creates a new version. To search again, prepare a new draft and approve its exact disclosure plan.</p><button disabled={busy || (!evidence.data?.evidence.length && !evidence.data?.documents?.some(doc => doc.content_scope !== 'metadata'))} onClick={() => void action(async () => {
      if (!retryId.current || retryId.current.parent !== run) retryId.current = {parent: run, id: crypto.randomUUID()};
      const result = await post<Status>(`/api/research/${run}/regenerate`, {request_id: retryId.current.id});
      retryId.current = null; openRun(result.id);
    })}>Regenerate from saved evidence (no search)</button></>}
    {terminal(status.data?.state) && run && evidence.data && <>{evidence.data?.generation && <p role="status">{evidence.data.generation.status === 'generated_citations_checked' ? 'Local analysis generated; quotes checked, meaning requires review.' : 'Analysis not generated; evidence only.'} {evidence.data.generation.message}</p>}{evidence.data.searches?.map((source, i) => <p key={i}>{source.kind} · {source.source}: {source.status} · {source.returned} results {source.error}</p>)}{evidence.data.documents?.filter(doc => doc.notes.some(note => /timeout|failed|unavailable|HTTP [45]/i.test(note))).map(doc => <p key={doc.document_id}>{doc.kind} · {doc.title} · retained {doc.content_scope}: {doc.notes.join(' ')}</p>)}<button onClick={() => setView(!view)}>{view ? 'View evidence' : 'View and download private report'}</button>{view ? <ReportViewer id={run} /> : evidence.data?.evidence.map(e => <blockquote key={e.citation_id}><strong>{e.citation_id} · {e.content_scope}</strong><p>{e.excerpt}</p><a href={e.source_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Source</a></blockquote>)}</>}
  </details>;
}
