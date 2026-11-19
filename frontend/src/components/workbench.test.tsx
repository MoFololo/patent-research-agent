import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ResearchForm } from "./ResearchForm";
import { CandidateExplorer } from "./CandidateExplorer";
import { ErrorBox, Progress } from "./Feedback";
import { ReportViewer } from "./ReportViewer";
import { api } from "../api";
import type { Report } from "../types";
// Synthetic UI fixtures, never imported by application code or served as results.
const report: Report = {
  schema_version: 3,
  query: "fictional fixture",
  report_status: "candidate_passages",
  retrieval_method: "bm25",
  verification_mode: "off",
  disclaimer: "",
  limitations: [],
  configuration: {},
  run_metadata: {},
  patent_candidates: [
    {
      patent_id: "FIXTURE-A",
      title: "Fixture cooling system",
      source_url: "https://example.org/a",
      patent_stage_rank: 1,
      patent_stage_score: 2.5,
    },
    {
      patent_id: "FIXTURE-B",
      title: null,
      source_url: null,
      patent_stage_rank: 2,
      patent_stage_score: null,
    },
  ],
  candidate_passages: [
    {
      patent_id: "FIXTURE-A",
      title: "Fixture cooling system",
      source_url: "https://example.org/a",
      patent_stage_rank: 1,
      patent_stage_score: 2.5,
      section: "abstract",
      chunk_id: "fixture-only",
      excerpt: "Exact  spacing\n<unmodified> source.",
      source_start: 10,
      source_end: 46,
      passage_stage_rank: 1,
      passage_stage_score: 1.5,
      verification_status: "not_verified",
      match_explanation: "Fixture",
      rank: 1,
    },
  ],
};
describe("research workflow", () => {
  it("validates empty queries and requires public acknowledgement before a single submission", async () => {
    const submit = vi.fn();
    const user = userEvent.setup();
    render(<ResearchForm pending={false} onSubmit={submit} />);
    await user.click(screen.getByRole("button", { name: "Start Research" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter a research query",
    );
    await user.type(
      screen.getByLabelText("Research query"),
      "public battery cooling",
    );
    await user.click(screen.getByRole("button", { name: "Start Research" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Confirm");
    expect(submit).not.toHaveBeenCalled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Start Research" }));
    expect(submit).toHaveBeenCalledExactlyOnceWith("public battery cooling");
  });
  it("disables submission while pending", () => {
    render(<ResearchForm pending onSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Submitting…" })).toBeDisabled();
  });
  it("selects candidates, preserves original excerpt text, and explains missing evidence", async () => {
    const user = userEvent.setup();
    render(<CandidateExplorer report={report} />);
    expect(document.querySelector("mark")?.textContent).toBe(
      report.candidate_passages[0].excerpt,
    );
    expect(screen.getByText(/Source span \[10, 46\)/)).not.toBeVisible();
    await user.click(screen.getByText("Source details"));
    expect(screen.getByText(/Source span \[10, 46\)/)).toBeVisible();
    expect(screen.getByText("not_verified")).toBeVisible();
    expect(screen.getByRole("link", { name: /Public source/ })).toHaveAttribute(
      "rel",
      "noopener noreferrer",
    );
    await user.click(screen.getByRole("button", { name: /FIXTURE-B/ }));
    expect(
      screen.getByText("No selected passage for this patent"),
    ).toBeInTheDocument();
    expect(screen.getByText("Source link unavailable")).toBeInTheDocument();
    await user.click(screen.getByText(/Options/));
    await user.click(
      screen.getByRole("checkbox", { name: /With selected passages/ }),
    );
    expect(
      screen.queryByRole("button", { name: /FIXTURE-B/ }),
    ).not.toBeInTheDocument();
    expect(document.querySelector("mark")?.textContent).toBe(
      report.candidate_passages[0].excerpt,
    );
    await user.type(
      screen.getByRole("textbox", { name: "Filter candidates" }),
      "no-match",
    );
    expect(screen.getByText("No matching candidates")).toBeInTheDocument();
    expect(screen.getByText("No candidate selected")).toBeInTheDocument();
  });
  it("keeps sorting and score explanations keyboard accessible", async () => {
    const user = userEvent.setup();
    render(<CandidateExplorer report={report} />);
    const options = screen.getByText(/Options/);
    options.focus();
    await user.keyboard("{Enter}");
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Sort candidates" }),
      "title",
    );
    expect(
      screen.getAllByRole("button", { name: /FIXTURE-/ })[0],
    ).toHaveTextContent("FIXTURE-B");
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Sort candidates" }),
      "rank",
    );
    expect(
      screen.getAllByRole("button", { name: /FIXTURE-/ })[0],
    ).toHaveTextContent("FIXTURE-A");
    const info = screen.getByLabelText("About BM25 scores");
    info.focus();
    await user.keyboard("{Enter}");
    expect(
      screen.getByText(/not legal confidence or relevance probability/),
    ).toBeVisible();
  });
  it("shows only compact completion status without repeated counts", () => {
    render(
      <Progress
        job={{
          id: "fixture",
          state: "complete",
          stage: "complete",
          elapsed_seconds: 0.2,
          error: null,
          candidate_count: 20,
          passage_count: 5,
        }}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Complete");
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
    expect(screen.queryByText(/patents/)).not.toBeInTheDocument();
  });
  it("shows an honest empty corpus result", () => {
    render(
      <CandidateExplorer
        report={{ ...report, patent_candidates: [], candidate_passages: [] }}
      />,
    );
    expect(screen.getByText("No candidates returned")).toBeInTheDocument();
  });
  it("supports error recovery", async () => {
    const retry = vi.fn();
    render(<ErrorBox error="Local API unavailable" retry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Local API unavailable",
    );
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
  });
  it("does not fabricate percentage progress", () => {
    render(
      <Progress
        job={{
          id: "fixture",
          state: "running",
          stage: "retrieval",
          elapsed_seconds: 2,
          error: null,
          candidate_count: null,
          passage_count: null,
        }}
      />,
    );
    expect(screen.getByText("2.0s elapsed")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Two-stage retrieval & excerpt extraction",
    );
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });
  it("renders backend Markdown safely and offers existing download formats", async () => {
    vi.spyOn(api, "markdown").mockResolvedValue(
      "# Real backend format\n\n<script>alert(1)</script>\n\n![remote](https://example.org/tracker.png)\n\n[unsafe](javascript:alert(1))\n\n```text\nOriginal excerpt\n```",
    );
    render(
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <ReportViewer id="fixture" />
      </QueryClientProvider>,
    );
    expect(
      await screen.findByRole("heading", { name: "Real backend format" }),
    ).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByRole("link", { name: "JSON" })).toHaveAttribute(
      "href",
      "/api/research/fixture/report?format=json",
    );
    expect(screen.getByText("Original excerpt")).toBeInTheDocument();
  });
});
