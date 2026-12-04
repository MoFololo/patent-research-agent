import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { OnlineResearch } from "./OnlineResearch";
function setup() { return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><OnlineResearch /></QueryClientProvider>); }
afterEach(() => vi.unstubAllGlobals());
it("requires explicit disclosure acknowledgement and resets it after edits", async () => {
  const user = userEvent.setup(); setup();
  const button = screen.getByRole("button", { name: "Start online research" });
  expect(button).toBeDisabled();
  await user.type(screen.getByLabelText("Public research question"), "insulin delivery");
  expect(button).toBeDisabled();
  await user.click(screen.getByRole("checkbox", { name: /I confirm/ })); expect(button).toBeEnabled();
  await user.type(screen.getByLabelText("Public research question"), " pump"); expect(button).toBeDisabled();
});
it("displays partial failure, saved evidence and missing generation honestly", async () => {
  const fetcher = vi.fn(async (path: string) => ({ ok: true, json: async () => path === "/api/online" ? { id: "test-run", state: "queued" } : path.endsWith("/status") ? { state: "complete", stage: "complete" } : {
    searches: [{ source: "Europe PMC PAT", status: "failed", returned: 0, error: "Source timeout" }],
    generation: { status: "not_generated", message: "Not configured" },
    documents: [{ document_id: "doc", title: "Paper fixture", kind: "paper", source: "Europe PMC MED", source_id: "1", source_url: "https://europepmc.org/abstract/MED/1", content_scope: "abstract", notes: ["Full text not obtained"], text: "Insulin evidence.", content_hash: "hash" }],
    evidence: [{ citation_id: "E1", document_id: "doc", excerpt: "Insulin evidence.", source_start: 0, source_end: 17, score: 1 }],
  } }));
  vi.stubGlobal("fetch", fetcher); const user = userEvent.setup(); setup();
  await user.type(screen.getByLabelText("Public research question"), "insulin");
  await user.click(screen.getByRole("checkbox", { name: /I confirm/ })); await user.click(screen.getByRole("button", { name: "Start online research" }));
  await waitFor(() => expect(screen.getByText(/Source timeout/)).toBeInTheDocument());
  expect(screen.getByText(/No synthesized analysis generated/)).toBeInTheDocument();
  expect(screen.getByText("Full text not obtained")).toBeInTheDocument();
  expect(screen.getByText("E1")).toBeInTheDocument();
  expect(fetcher.mock.calls.some(c => c[0] === "/api/online")).toBe(true);
});
it("invalidates approval when reviewed queries or recipients change", async () => {
  const user = userEvent.setup(); setup();
  await user.type(screen.getByLabelText("Public research question"), "battery cooling; phase change");
  expect(screen.getByLabelText("Reviewed queries")).toHaveValue("battery cooling\nphase change");
  await user.click(screen.getByRole("checkbox", { name: /I confirm/ }));
  await user.click(screen.getByRole("checkbox", { name: "Crossref" }));
  expect(screen.getByRole("button", { name: "Start online research" })).toBeDisabled();
  await user.click(screen.getByRole("checkbox", { name: /I confirm/ }));
  await user.type(screen.getByLabelText("Reviewed queries"), " material");
  expect(screen.getByRole("button", { name: "Start online research" })).toBeDisabled();
});
