import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { request } from '../api';
import { ReportViewer } from './ReportViewer';

type Draft = { id: string; features: string[]; queries: string[]; model: string };
type Review = { id: string; sha256: string; envelope: unknown };
type Status = { id: string; state: string; stage: string; error: string | null };
type Evidence = { citation_id: string; excerpt: string; content_scope: string; source_url: string };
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
  const status = useQuery({ queryKey: ['private-status', run], queryFn: () => request<Status>(`/api/research/${run}/status`), enabled: !!run,
    refetchInterval: q => q.state.error || ['complete', 'failed'].includes(q.state.data?.state ?? '') ? false : 1000 });
  const evidence = useQuery({ queryKey: ['private-evidence', run], queryFn: () => request<{ evidence: Evidence[]; generation?: { status: string; message: string } }>(`/api/research/${run}/candidates`), enabled: status.data?.state === 'complete' });
  const running = busy || (!!run && !status.error && !['complete', 'failed'].includes(status.data?.state ?? ''));
  function invalidate() { setReview(null); setApproved(false); }
  async function action(fn: () => Promise<void>) { setBusy(true); setError(''); try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : 'Local request failed'); } finally { setBusy(false); } }
  return <details open={run ? true : undefined}><summary>Local invention → approved search → comparison report</summary>
    <p>The original invention stays on this Mac and the approved SSH model server. Enable the trusted storage/server settings before entering private text. Queries may disclose the invention: rewriting is not reliable anonymization. Reports and drafts stay in artifacts/private; downloads contain private content.</p>
    <label>Original invention (local)<textarea aria-label="Original invention" maxLength={4000} value={invention} disabled={running} onChange={e => { setInvention(e.target.value); setDraft(null); invalidate(); }} /></label>
    <button disabled={running || !invention.trim()} onClick={() => void action(async () => { const d = await post<Draft>('/api/inventions', { invention }); setDraft(d); setQueries(d.queries.join('\n')); invalidate(); setRun(null); })}>Prepare with local model</button>
    {draft && <><p>Model: {draft.model}</p><ul>{draft.features.map((f, i) => <li key={i}>{f}</li>)}</ul>
      <label>Proposed outbound queries (edit before review)<textarea aria-label="Local outbound queries" value={queries} disabled={running} onChange={e => { setQueries(e.target.value); invalidate(); }} /></label>
      <fieldset disabled={running}>{[['europe_pmc', 'Europe PMC papers'], ['europe_pat', 'Europe PMC patents'], ['crossref', 'Crossref'], ['epo', 'EPO OPS (credentials required)']].map(([key, name]) => <label key={key}><input type="checkbox" checked={sources.includes(key)} onChange={e => { setSources(e.target.checked ? [...sources, key] : sources.filter(s => s !== key)); invalidate(); }} />{name}</label>)}</fieldset>
      <p>BM25 · one page · three results per query/source · no date filter. Fetch available article body or patent sections from selected providers. Abstract-only results are labeled.</p>
      <button disabled={running || !sources.length} onClick={() => void action(async () => { setReview(await post<Review>(`/api/inventions/${draft.id}/review`, { queries: queries.split('\n').map(q => q.trim()).filter(Boolean), sources })); setApproved(false); })}>Review exact disclosure plan</button>
      {review && <><pre>{JSON.stringify(review.envelope, null, 2)}</pre><label><input type="checkbox" checked={approved} disabled={running} onChange={e => setApproved(e.target.checked)} />I approve these queries, recipients, parameters and public-document fetches.</label>
        <button disabled={running || !approved} onClick={() => void action(async () => { const id = crypto.randomUUID(); setRun(id); history.replaceState(null, '', `#private:${id}`); const s = await post<Status>(`/api/inventions/${draft.id}/run`, { review_id: review.id, sha256: review.sha256, approved, request_id: id }); setRun(s.id); setApproved(false); })}>Approve and run</button></>}
    </>}
    {error && <p role="alert">{error}</p>}
    {status.error && <p role="alert">{status.error.message}</p>}
    {status.data && <p role="status">{status.data.state} · {status.data.stage} {status.data.error}</p>}
    {status.data?.state === 'complete' && run && <>{evidence.data?.generation && <p role="status">{evidence.data.generation.status === 'generated_citations_checked' ? 'Local analysis generated; quotes checked, meaning requires review.' : 'Analysis not generated; evidence only.'} {evidence.data.generation.message}</p>}<button onClick={() => setView(!view)}>{view ? 'View evidence' : 'View and download private report'}</button>{view ? <ReportViewer id={run} /> : evidence.data?.evidence.map(e => <blockquote key={e.citation_id}><strong>{e.citation_id} · {e.content_scope}</strong><p>{e.excerpt}</p><a href={e.source_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Source</a></blockquote>)}</>}
  </details>;
}
