import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { request } from '../api';
import { safeSource } from '../lib';
import { ReportViewer } from './ReportViewer';

type Draft = { id: string; features: string[]; questions?: string[]; queries: string[]; model: string };
type Envelope = { options?: { queries?: string[]; sources?: string[]; pages?: number; page_size?: number };
  recipients?: Record<string, string>; fallback_lookups?: Record<string, string>; web_search?: { model: string; fixed_instructions: string; note: string }; document_downloads?: string };
type Review = { id: string; sha256: string; envelope: Envelope };
type Status = { id: string; state: string; stage: string; error: string | null; in_flight?: string | null; checkpoint?: boolean; created_at?: string;
  parent_run_id?: string; generation?: string; elapsed_seconds?: number; external_requests?: number; model_requests?: number };
type Evidence = { citation_id: string; excerpt: string; content_scope: string; source_url: string; page?: number | null; file_sha256?: string | null };
type Doc = { document_id: string; title: string; kind: string; content_scope: string; notes: string[]; source?: string; source_url?: string;
  found_by?: { source: string; source_url: string }[]; original?: { sha256: string; size: number; page_count: number; fetched_at: string; source_url: string } | null };
type Search = { source: string; kind: string; status: string; returned: number; error?: string | null; search_text?: string; total_hits?: number };
type Service = { key: string; name: string; state: 'ready' | 'missing' | 'down'; detail: string; fix: string };
type Runtime = { state: string; model: string; message: string; action?: string; web_search?: string; embedding?: string; services?: Service[] };

const scopes: Record<string, string> = {
  metadata: 'Title and metadata only', abstract: 'Abstract only', web_page: 'Web page text',
  body_text: 'Article body text', patent_sections: 'Patent sections', pdf_text: 'Text of the saved PDF' };
const SOURCES: [string, string, string][] = [
  ['openai_web', 'OpenAI Web Search', 'Searches the whole web; needs OPENAI_API_KEY.'],
  ['europe_pat', 'Europe PMC patents', 'Patent abstracts, mostly biomedical. Every word must match.'],
  ['crossref', 'Crossref', 'Paper metadata from all fields.'],
  ['europe_pmc', 'Europe PMC papers', 'Biomedical papers, open-access full text when available.'],
  ['epo', 'EPO OPS (credentials required)', 'Worldwide patents; needs EPO_CONSUMER_KEY and EPO_CONSUMER_SECRET.'],
];
const SOURCE_NAME: Record<string, string> = Object.fromEntries(SOURCES.map(([key, name]) => [key, name]));
const STAGES: [string, string][] = [['search', 'Searching the web and databases'], ['fetch', 'Downloading original documents'],
  ['retrieval', 'Selecting evidence passages'], ['generation', 'Writing the report with the local model'], ['report', 'Saving the report']];
const STATE_LABEL: Record<string, string> = { queued: 'Waiting to start', running: 'Running', cancelling: 'Cancelling', complete: 'Finished',
  failed: 'Stopped with an error', cancelled: 'Cancelled', interrupted: 'Interrupted (app restarted)' };

const when = (iso?: string) => { if (!iso) return 'earlier version'; const d = new Date(iso); return isNaN(d.getTime()) ? iso : d.toLocaleString(); };
const minutes = (s?: number) => s === undefined ? '' : s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;

function Readiness({ runtime, refresh }: { runtime?: Runtime; refresh: () => void }) {
  const services = runtime?.services ?? [];
  const blocking = services.filter(s => s.state !== 'ready' && s.key !== 'web_search');
  return <aside className="panel readiness" aria-label="Service readiness">
    <h2>Before you start</h2>
    <p role="status" className={runtime?.state === 'ready' ? 'ok' : 'warn'}>Model service: {runtime?.state || 'checking'}{runtime?.model ? ` · ${runtime.model}` : ''}</p>
    <ul>{services.map(s => <li key={s.key} className={s.state === 'ready' ? 'ok' : s.key === 'web_search' ? 'warn' : 'bad'}>
      <span aria-hidden>{s.state === 'ready' ? '✓' : s.key === 'web_search' ? '!' : '✗'}</span>
      <div><strong>{s.name}</strong><small>{s.detail}</small>{s.fix && <small className="fix">Fix: {s.fix}</small>}</div></li>)}</ul>
    {!services.length && runtime?.message && <p className="muted">{runtime.message} {runtime.action}</p>}
    {blocking.length > 0 && <p className="muted">After fixing, restart the app if you edited .env.local.</p>}
    <button className="secondary" onClick={refresh}>Check again</button>
  </aside>;
}

function Plan({ review }: { review: Review }) {
  const e = review.envelope;
  return <div className="plan">
    <dl>
      <dt>Queries sent</dt><dd><ul>{(e.options?.queries ?? []).map(q => <li key={q}><code>{q}</code></li>)}</ul></dd>
      <dt>Sent to</dt><dd><ul>{Object.entries(e.recipients ?? {}).map(([k, url]) => <li key={k}>{SOURCE_NAME[k] || k} <small className="muted">{url}</small></li>)}</ul></dd>
      <dt>Per query and source</dt><dd>{e.options?.pages ?? 1} page · {e.options?.page_size ?? 5} results</dd>
      {e.web_search && <><dt>Web search</dt><dd>Model {e.web_search.model}. {e.web_search.note}</dd></>}
      {e.document_downloads && <><dt>Downloads</dt><dd>{e.document_downloads}</dd></>}
      {e.fallback_lookups && <><dt>If a download is refused</dt><dd><ul>{Object.entries(e.fallback_lookups).map(([k, v]) => <li key={k}>{v}</li>)}</ul></dd></>}
      <dt>Never sent</dt><dd>Your invention text, the features and the research questions.</dd>
    </dl>
    <details><summary>Exact approval record (JSON)</summary><pre>{JSON.stringify(e, null, 2)}</pre><p className="muted">SHA-256 {review.sha256}</p></details>
  </div>;
}

function Progress({ status }: { status: Status }) {
  const done = ['complete'].includes(status.state);
  const at = STAGES.findIndex(([key]) => key === status.stage);
  return <ol className="stages">{STAGES.map(([key, label], i) => {
    const state = done || (at > i) ? 'done' : at === i && !['failed', 'cancelled', 'interrupted'].includes(status.state) ? 'now' : 'todo';
    return <li key={key} className={state}>{state === 'done' ? '✓' : state === 'now' ? '…' : '○'} {label}</li>;
  })}</ol>;
}

function Materials({ run, docs }: { run: string; docs: Doc[] }) {
  return <section aria-label="Original materials"><h3>Original materials ({docs.length}, {docs.filter(d => d.original).length} PDFs saved)</h3>
    {docs.map(doc => <article key={doc.document_id} className="material"><p><strong>{doc.title}</strong> · {doc.kind}</p>
      <p className="muted">{scopes[doc.content_scope] || doc.content_scope} · Found by: {[...new Set((doc.found_by || []).map(f => f.source))].join(', ') || doc.source}</p>
      <p>{safeSource(doc.source_url) && <a href={doc.source_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Source page ↗</a>}
        {doc.original && <> · <a href={`/api/research/${run}/files/${doc.original.sha256}`} download>Download original (PDF, {Math.ceil(doc.original.size / 1024)} KB)</a></>}</p>
      <details><summary>Retrieval notes</summary>{doc.original && <p>Saved {doc.original.fetched_at} from {doc.original.source_url} · SHA-256 {doc.original.sha256}</p>}<p>{doc.notes.join(' ')}</p></details>
    </article>)}</section>;
}

function Channels({ searches }: { searches: Search[] }) {
  if (!searches.length) return null;
  return <table className="channels"><caption>What each source returned</caption>
    <thead><tr><th>Source</th><th>Query</th><th>Result</th></tr></thead>
    <tbody>{searches.map((s, i) => <tr key={i} className={s.status === 'ok' ? '' : 'bad'}>
      <td>{s.source} <small className="muted">{s.kind}</small></td><td>{s.search_text ? `“${s.search_text}”` : ''}</td>
      <td>{s.status === 'ok' ? `${s.returned} results${s.total_hits === undefined ? '' : ` of ${s.total_hits} hits`}` : `${s.status}: ${s.error || 'no detail'}`}</td></tr>)}</tbody>
  </table>;
}

const terminal = (state?: string) => ['complete', 'failed', 'cancelled', 'interrupted'].includes(state || '');
const post = <T,>(path: string, value: unknown) => request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) }, 120000);

export function LocalInvention() {
  const [invention, setInvention] = useState('');
  const [draft, setDraft] = useState<Draft | null>(null);
  const [queries, setQueries] = useState('');
  const [sources, setSources] = useState(['openai_web', 'europe_pat', 'crossref']);
  const [review, setReview] = useState<Review | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState<string>('');
  const [error, setError] = useState('');
  const [run, setRun] = useState<string | null>(() => /^#private:[0-9a-f-]{36}$/i.test(location.hash) ? location.hash.slice(9) : null);
  const [view, setView] = useState(false);
  const pending = useRef<string | null>(null);
  const retryId = useRef<{parent: string; id: string} | null>(null);
  const runtime = useQuery({ queryKey: ['runtime'], queryFn: () => request<Runtime>('/api/runtime'), refetchInterval: 30000, retry: false });
  const saved = useQuery({ queryKey: ['private-history'], queryFn: () => request<{runs: (Status & {updated_at?: string; label?: string})[]; unreadable?: number}>('/api/inventions/history'), retry: false });
  function openRun(id: string) { setRun(id); setView(false); history.replaceState(null, '', `#private:${id}`); }

  const status = useQuery({ queryKey: ['private-status', run], queryFn: () => request<Status>(`/api/research/${run}/status`), enabled: !!run,
    refetchInterval: q => q.state.error || terminal(q.state.data?.state) ? false : 1000 });
  const evidence = useQuery({ queryKey: ['private-evidence', run], queryFn: () => request<{ evidence: Evidence[]; documents?: Doc[]; searches?: Search[]; retrieval?: { status?: string; error?: string | null }; features?: string[]; generation?: { status: string; message: string }; support_check?: { status?: string; message?: string; counts?: Record<string, number> } }>(`/api/research/${run}/candidates`), enabled: terminal(status.data?.state) && (status.data?.state === 'complete' || !!status.data?.checkpoint) });
  const running = !!busy || (!!run && !status.error && !terminal(status.data?.state));
  useEffect(() => { if (terminal(status.data?.state)) void saved.refetch(); }, [run, status.data?.state]);
  function invalidate() { setReview(null); setApproved(false); pending.current = null; }
  async function action(label: string, fn: () => Promise<void>) { setBusy(label); setError(''); try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : 'Local request failed'); } finally { setBusy(''); } }
  function newSearch() { setRun(null); setDraft(null); invalidate(); setView(false); history.replaceState(null, '', location.pathname + location.search); }
  const result = evidence.data;
  const generated = result?.generation?.status === 'generated_citations_checked';

  return <div className="invention-page">
    <header className="invention-intro">
      <h1>Search prior art for your invention</h1>
      <p>Describe the idea, check the search queries the local model suggests, approve exactly what is sent, and get the
        original documents with a report whose every statement cites a passage. Your description stays on this computer and
        the approved GPU model server; search services only receive the queries you approve.</p>
    </header>
    <div className="invention-grid">
      <ol className="steps">
        <li className="panel step">
          <h2><span className="step-no">1</span> Describe your invention</h2>
          <label htmlFor="invention-text">Original invention</label>
          <textarea id="invention-text" aria-label="Original invention" maxLength={4000} value={invention} disabled={running}
            placeholder="What it is, how it works, and what is new. Plain language is fine; up to 4,000 characters."
            onChange={e => { setInvention(e.target.value); setDraft(null); invalidate(); }} />
          <div className="form-bottom"><span>{invention.length} / 4,000 · sent only to your local model</span>
            <button disabled={running || !invention.trim()} onClick={() => void action('prepare', async () => { const d = await post<Draft>('/api/inventions', { invention }); setDraft(d); setQueries(d.queries.join('\n')); invalidate(); setRun(null); history.replaceState(null, '', location.pathname + location.search); })}>Prepare with local model</button></div>
          {busy === 'prepare' && <p role="status">The local model is reading the idea (about 10–40 seconds)…</p>}
        </li>

        {draft && <li className="panel step">
          <h2><span className="step-no">2</span> Check the features and search queries</h2>
          <p className="muted">Proposed by {draft.model}. The features guide evidence selection and the report; they are never sent out.</p>
          <h3>Technical features</h3><ol className="features">{draft.features.map((f, i) => <li key={i}>{f}</li>)}</ol>
          {!!draft.questions?.length && <><h3>Research questions</h3><ul>{draft.questions.map((q, i) => <li key={i}>{q}</li>)}</ul></>}
          <label htmlFor="outbound">Search queries (one per line, at most 3; these are sent out)</label>
          <textarea id="outbound" aria-label="Local outbound queries" value={queries} disabled={running} onChange={e => { setQueries(e.target.value); invalidate(); }} />
          <p className="input-help">Short keyword queries work best (2–4 words). Remove anything you would not want to disclose.</p>
          <fieldset disabled={running} className="sources"><legend>Where to search</legend>
            {SOURCES.map(([key, name, help]) => <div key={key}><label><input type="checkbox" checked={sources.includes(key)} onChange={e => { setSources(e.target.checked ? [...sources, key] : sources.filter(s => s !== key)); invalidate(); }} />{name}</label><small className="muted">{help}</small></div>)}
          </fieldset>
          <button disabled={running || !sources.length || !queries.trim()} onClick={() => void action('review', async () => { setReview(await post<Review>(`/api/inventions/${draft.id}/review`, { queries: queries.split('\n').map(q => q.trim()).filter(Boolean), sources })); setApproved(false); })}>Review exact disclosure plan</button>
        </li>}

        {draft && review && <li className="panel step">
          <h2><span className="step-no">3</span> Approve what will be sent</h2>
          <Plan review={review} />
          <label className="checkbox"><input type="checkbox" checked={approved} disabled={running} onChange={e => setApproved(e.target.checked)} />I approve these queries, recipients, parameters and public-document fetches.</label>
          <p className="input-help">Nothing is searched before you approve. Changing a query or source above discards this approval.</p>
          <button disabled={running || !approved} onClick={() => void action('run', async () => { const id = pending.current || crypto.randomUUID(); pending.current = id; openRun(id); const s = await post<Status>(`/api/inventions/${draft.id}/run`, { review_id: review.id, sha256: review.sha256, approved, request_id: id }); setRun(s.id); pending.current = null; setApproved(false); })}>Approve and run</button>
        </li>}

        {error && <li className="panel step"><p role="alert">{error}</p></li>}

        {run && <li className="panel step" aria-label="Task">
          <h2><span className="step-no">4</span> Search, download and report</h2>
          {status.error && <p role="alert">{status.error.message}<button onClick={() => void status.refetch()}>Refresh task status</button></p>}
          {status.data && <>
            <p role="status"><strong>{STATE_LABEL[status.data.state] || status.data.state}</strong>{status.data.elapsed_seconds !== undefined && ` · ${minutes(status.data.elapsed_seconds)}`}
              {status.data.parent_run_id && ' · regenerated version'}{status.data.error && ` · ${status.data.error}`}</p>
            <Progress status={status.data} />
          </>}
          {status.data && !terminal(status.data.state) && <><p className="muted">A run usually takes 2–6 minutes. {status.data.in_flight ? `Now: ${status.data.in_flight}.` : ''} Cancelling stops the next steps; a request already sent may still finish.</p>
            <button className="secondary" disabled={status.data.state === 'cancelling'} onClick={() => void action('cancel', async () => { await post(`/api/research/${run}/cancel`, {}); await status.refetch(); })}>Cancel task</button></>}

          {terminal(status.data?.state) && result && <>
            {result.generation && <p role="status" className={generated ? 'ok' : 'warn'}>{generated ? 'Report written. Every quote was checked against the saved text; whether it supports the statement is for you to judge.' : 'No report text was generated; the evidence is listed below.'} <span className="muted">{result.generation.message}</span></p>}
            {result.support_check?.counts && <p className={result.support_check.counts.not_supported ? 'warn' : 'ok'}>Support check (a second model reading of every citation): {result.support_check.counts.supported} supported, {result.support_check.counts.partly_supported} partly supported, {result.support_check.counts.not_supported} not supported. The report marks each one; read the quotes marked not supported first.</p>}
            {result.retrieval?.status === 'failed' && <p role="alert">Evidence filtering failed. {result.retrieval.error} Saved files stay available below; restore the embedding service (bash scripts/gpu.sh status), then regenerate from saved evidence.</p>}
            <div className="result-actions">
              <button onClick={() => setView(!view)}>{view ? 'View evidence' : 'View and download private report'}</button>
              <button className="secondary" disabled={busy !== '' || (!result.evidence.length && !result.documents?.some(doc => doc.content_scope !== 'metadata'))} onClick={() => void action('regenerate', async () => {
                if (!retryId.current || retryId.current.parent !== run) retryId.current = {parent: run, id: crypto.randomUUID()};
                const next = await post<Status>(`/api/research/${run}/regenerate`, {request_id: retryId.current.id});
                retryId.current = null; openRun(next.id);
              })}>Regenerate from saved evidence (no search)</button>
              <button className="secondary" onClick={newSearch}>New invention search</button>
            </div>
            <p className="input-help">Regenerating reuses the saved files and creates a new version without searching again. To search with other queries, start a new invention search.</p>
            {view ? <ReportViewer id={run} /> : <>
              <Channels searches={result.searches ?? []} />
              {!!result.documents?.length && <Materials run={run} docs={result.documents} />}
              {!!result.evidence.length && <section aria-label="Evidence passages"><h3>Evidence passages ({result.evidence.length})</h3>
                {result.evidence.map(e => <blockquote key={e.citation_id}><strong>{e.citation_id} · {scopes[e.content_scope] || e.content_scope}</strong><p>{e.excerpt}</p><a href={e.source_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Source</a>{e.file_sha256 && <> · <a href={`/api/research/${run}/files/${e.file_sha256}?inline=1${e.page ? `#page=${e.page}` : ''}`} target="_blank" rel="noopener noreferrer">Saved original{e.page ? `, page ${e.page}` : ''}</a></>}</blockquote>)}
              </section>}
            </>}
          </>}
        </li>}
      </ol>

      <div className="invention-side">
        <Readiness runtime={runtime.data} refresh={() => void runtime.refetch()} />
        <section className="panel history" aria-label="Private research history">
          <h2>Earlier runs</h2>
          {saved.error && <p role="alert">Private history unavailable. <button onClick={() => void saved.refetch()}>Retry</button></p>}
          {!!saved.data?.unreadable && <p role="alert">{saved.data.unreadable} unreadable saved records were excluded; original files are preserved.</p>}
          {saved.data && !(saved.data.runs ?? []).length && <p className="muted">No runs yet.</p>}
          <ul>{(saved.data?.runs ?? []).slice(0, 30).map(item => <li key={item.id}><button className={'link' + (item.id === run ? ' current' : '')} onClick={() => openRun(item.id)} disabled={running}>
            {item.label && item.label !== 'Private invention' && <span className="run-label">{item.label}</span>}{when(item.created_at)} · {STATE_LABEL[item.state] || item.state}{item.generation === 'generated_citations_checked' ? ' · report' : ''}{item.parent_run_id ? ' · regenerated' : ''}</button></li>)}</ul>
          <p className="muted">Stored only on this computer in artifacts/private. Downloads contain your invention.</p>
        </section>
      </div>
    </div>
  </div>;
}
