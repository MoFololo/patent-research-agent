import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App";
import { api } from "./api";
import type { Job, Report } from "./types";
const id = "11111111-1111-4111-8111-111111111111";
const job: Job = {
  id,
  state: "complete",
  stage: "complete",
  elapsed_seconds: 0.2,
  error: null,
  candidate_count: 0,
  passage_count: 0,
};
afterEach(() => history.replaceState(null, "", "/"));
function setup() {
  vi.spyOn(api, "health").mockResolvedValue({
    status: "ready",
    document_count: 60,
    retriever: "bm25",
    verification_mode: "off",
    processing: "local",
    persistent_sessions: false,
  });
  vi.spyOn(api, "status").mockResolvedValue(job);
  vi.spyOn(api, "report").mockResolvedValue({
    query: "public fixture",
    patent_candidates: [],
    candidate_passages: [],
    limitations: [],
    run_metadata: {},
    configuration: {},
  } as unknown as Report);
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: {
            queries: { retry: false },
            mutations: { retry: false },
          },
        })
      }
    >
      <App />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
it("submits once, loads report results, and reuses the UUID after a transport failure", async () => {
  const submit = vi
    .spyOn(api, "submit")
    .mockRejectedValueOnce(new Error("Interrupted request"))
    .mockResolvedValue(job);
  const user = setup();
  await user.click(screen.getByRole("button", { name: "Offline corpus" }));
  await user.type(screen.getByLabelText("Research query"), "public fixture");
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Start Research" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Interrupted request",
  );
  const payload = submit.mock.calls[0][0];
  await user.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No candidates returned")).toBeInTheDocument();
  expect(submit).toHaveBeenCalledTimes(2);
  expect(submit.mock.calls[1][0]).toEqual(payload);
  expect(api.report).toHaveBeenCalledWith(id);
  expect(location.hash).toBe("#" + id);
});
it("reopens a run from its UUID without resubmitting the query", async () => {
  history.replaceState(null, "", "#" + id);
  const submit = vi.spyOn(api, "submit");
  setup();
  expect(await screen.findByText("No candidates returned")).toBeInTheDocument();
  expect(submit).not.toHaveBeenCalled();
});

it("prepares an edited query without bypassing public-content acknowledgement", async () => {
  history.replaceState(null, "", "#" + id);
  const submit = vi.spyOn(api, "submit").mockResolvedValue(job);
  const user = setup();
  expect(await screen.findByText("No candidates returned")).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "About" }),
  ).toBeInTheDocument();
  expect(screen.queryByText("LOCAL WORKSPACE")).not.toBeInTheDocument();
  expect(screen.queryByText("RESEARCH PIPELINE")).not.toBeInTheDocument();
  const query = screen.getByLabelText("Current research query");
  await user.clear(query);
  await user.type(query, "new public fixture");
  await user.click(screen.getByRole("button", { name: "New search" }));
  expect(screen.getByLabelText("Research query")).toHaveValue(
    "new public fixture",
  );
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  await user.click(screen.getByRole("button", { name: "Start Research" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Confirm");
  expect(submit).not.toHaveBeenCalled();
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Start Research" }));
  expect(submit).toHaveBeenCalledOnce();
  expect(submit.mock.calls[0][0].query).toBe("new public fixture");
});

it('reopens a private run directly in the local invention workflow', async () => {
  const submit = vi.spyOn(api, 'submit');
  history.replaceState(null, '', '#private:' + id);
  vi.stubGlobal('fetch', vi.fn(async (path: string) => ({ ok: true, json: async () => path.endsWith('/status') ? job : path.endsWith('/candidates') ? { evidence: [], generation: { status: 'generated_citations_checked', message: 'Checked' } } : { runs: [], unreadable: 0 } })));
  try {
    setup();
    expect(await screen.findByRole('button', { name: 'View and download private report' })).toBeVisible();
    expect(await screen.findByText(/Report written/)).toBeVisible();
    expect(submit).not.toHaveBeenCalled();
  } finally { vi.unstubAllGlobals(); }
});

it('opens on the invention search with a readiness panel that says how to fix each service', async () => {
  history.replaceState(null, '', '/');
  vi.stubGlobal('fetch', vi.fn(async (path: string) => ({ ok: true, json: async () => path === '/api/runtime' ? {
    state: 'blocked', model: 'm', message: 'x', services: [
      { key: 'generation', name: 'Local generation model', state: 'down', detail: 'unreachable', fix: 'Run bash scripts/gpu.sh status' },
      { key: 'web_search', name: 'OpenAI web search (optional source)', state: 'missing', detail: 'no key', fix: 'Add OPENAI_API_KEY' }] }
    : { runs: [], unreadable: 0, status: 'ready', document_count: 1 } })));
  try {
    setup();
    expect(screen.getByRole('heading', { name: 'Search prior art for your invention' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Invention search' })).toHaveAttribute('aria-current', 'page');
    expect(await screen.findByText(/Fix: Run bash scripts\/gpu.sh status/)).toBeVisible();
    expect(screen.getByText(/Fix: Add OPENAI_API_KEY/)).toBeVisible();
  } finally { vi.unstubAllGlobals(); }
});
