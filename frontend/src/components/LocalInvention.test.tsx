import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';
import { LocalInvention } from './LocalInvention';
afterEach(() => vi.unstubAllGlobals());
it('binds approval to the reviewed queries and recipients and keeps original out of run payload', async () => {
  const calls: { path: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    calls.push({ path, body: JSON.parse(String(init?.body || '{}')) });
    return { ok: true, json: async () => path === '/api/inventions' ? { id: 'draft', features: ['Pump control'], queries: ['insulin'], model: 'local' } : path.endsWith('/review') ? { id: 'review', sha256: 'a'.repeat(64), envelope: { queries: ['insulin'] } } : { id: 'run', state: 'complete', stage: 'complete' } };
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocalInvention /></QueryClientProvider>);
  const user = userEvent.setup();
  await user.click(screen.getByText('Local invention → approved search → comparison report'));
  await user.type(screen.getByLabelText('Original invention'), 'PRIVATE_CANARY');
  await user.click(screen.getByRole('button', { name: 'Prepare with local model' }));
  await user.click(await screen.findByRole('button', { name: 'Review exact disclosure plan' }));
  await user.click(await screen.findByRole('checkbox', { name: /I approve these/ }));
  expect(screen.getByRole('button', { name: 'Approve and run' })).toBeEnabled();
  await user.type(screen.getByLabelText('Local outbound queries'), ' pump');
  expect(screen.queryByRole('button', { name: 'Approve and run' })).not.toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Review exact disclosure plan' }));
  expect(await screen.findByRole('button', { name: 'Approve and run' })).toBeDisabled();
  await user.click(screen.getByRole('checkbox', { name: /I approve these/ }));
  await user.click(screen.getByRole('checkbox', { name: 'Crossref' }));
  expect(screen.queryByRole('button', { name: 'Approve and run' })).not.toBeInTheDocument();
  expect(calls.every(c => !c.path.endsWith('/run'))).toBe(true);
  expect(JSON.stringify(calls.filter(c => c.path.endsWith('/review')))).not.toContain('PRIVATE_CANARY');
  await waitFor(() => expect(calls.filter(c => c.path.endsWith('/review'))).toHaveLength(2));
});

it('cancels a real task endpoint and regenerates saved evidence as a new version', async () => {
  const run = '11111111-1111-4111-8111-111111111111';
  const next = '22222222-2222-4222-8222-222222222222';
  history.replaceState(null, '', `#private:${run}`);
  let state = 'running';
  const calls: {path:string;body:Record<string,unknown>}[]=[];
  vi.stubGlobal('fetch', vi.fn(async (path:string, init?:RequestInit) => {
    calls.push({path, body:JSON.parse(String(init?.body || '{}'))});
    let data: unknown;
    if (path === '/api/runtime') data={state:'ready',model:'synthetic-chat',message:'Model discovery only'};
    else if (path === '/api/inventions/history') data={runs:[]};
    else if (path.endsWith('/cancel')) {state='cancelled';data={id:run,state,stage:'cancelled',checkpoint:true};}
    else if (path.endsWith('/regenerate')) data={id:next,state:'complete',stage:'complete'};
    else if (path.endsWith('/candidates')) data={evidence:[{citation_id:'E1',excerpt:'Saved pump text.',content_scope:'abstract',source_url:'https://example.org'}],searches:[{source:'Papers',kind:'paper',status:'failed',returned:0,error:'Source timeout'}],generation:{status:'not_generated',message:'Model unavailable'}};
    else data={id:run,state:path.includes(next)?'complete':state,stage:state==='running'?'generation':state,checkpoint:true,in_flight:state==='running'?'model request':null};
    return {ok:true,json:async()=>data};
  }));
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><LocalInvention /></QueryClientProvider>);
  const user=userEvent.setup();
  expect(await screen.findByText(/Model service: ready/)).toBeVisible();
  await user.click(await screen.findByRole('button',{name:'Cancel task'}));
  expect(await screen.findByText(/paper · Papers: failed/)).toBeVisible();
  const retry=await screen.findByRole('button',{name:'Regenerate from saved evidence (no search)'});
  await waitFor(()=>expect(retry).toBeEnabled());
  await user.click(retry);
  await waitFor(()=>expect(location.hash).toBe(`#private:${next}`));
  expect(calls.find(c=>c.path.endsWith('/cancel'))?.body).toEqual({});
  expect(Object.keys(calls.find(c=>c.path.endsWith('/regenerate'))!.body)).toEqual(['request_id']);
  history.replaceState(null, '', '/');
});

it('shows originals only when saved, labels abstract-only material and reports filtering failure', async () => {
  const run = '33333333-3333-4333-8333-333333333333', sha = 'b'.repeat(64);
  history.replaceState(null, '', `#private:${run}`);
  const doc = { kind: 'patent', notes: [], source_url: 'https://example.org/a', found_by: [{ source: 'OpenAI Web Search', source_url: '' }, { source: 'Europe PMC PAT', source_url: '' }] };
  vi.stubGlobal('fetch', vi.fn(async (path: string) => ({ ok: true, json: async () =>
    path === '/api/inventions/history' ? { runs: [] } : path === '/api/runtime' ? { state: 'ready' } : path.endsWith('/candidates') ? {
      evidence: [], retrieval: { status: 'failed', error: 'Embedding unavailable' }, searches: [],
      documents: [{ ...doc, document_id: '1', title: 'Saved patent', content_scope: 'pdf_text', original: { sha256: sha, size: 2048, page_count: 3, fetched_at: 'now', source_url: 'https://example.org/a.pdf' } },
        { ...doc, document_id: '2', title: 'Abstract record', content_scope: 'abstract', original: null }] }
      : { id: run, state: 'complete', stage: 'complete' } })));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LocalInvention /></QueryClientProvider>);
  expect(await screen.findByText(/Evidence filtering failed/)).toBeVisible();
  const links = screen.getAllByRole('link', { name: /Download original/ });
  expect(links).toHaveLength(1);
  expect(links[0]).toHaveAttribute('href', `/api/research/${run}/files/${sha}`);
  expect(screen.getByText(/Abstract only/)).toBeVisible();
  expect(screen.getAllByText(/OpenAI Web Search, Europe PMC PAT/)).toHaveLength(2);
  await waitFor(() => expect(screen.getByRole('button', { name: /Regenerate from saved evidence/ })).toBeEnabled());
  history.replaceState(null, '', '/');
});
