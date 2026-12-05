import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Job, Submission } from "./types";
import { ResultsQuery } from "./components/ResultsQuery";
import { ResearchHome } from "./components/ResearchHome";
import { ErrorBox, Progress } from "./components/Feedback";
import { CandidateExplorer } from "./components/CandidateExplorer";
import { ReportViewer } from "./components/ReportViewer";
import { OnlineResearch } from "./components/OnlineResearch";
import { About } from "./components/About";
import { LocalInvention } from "./components/LocalInvention";
function initialRun() {
  const id = location.hash.slice(1);
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
    id,
  )
    ? id
    : null;
}
export default function App() {
  type Page = "invention" | "research" | "about" | "online";
  const [page, setPage] = useState<Page>(() =>
    location.hash.startsWith("#online:") ? "online" : initialRun() ? "research" : "invention");
  const [runId, setRunId] = useState<string | null>(initialRun);
  const [tab, setTab] = useState<"candidates" | "report">("candidates");
  const [initialQuery, setInitialQuery] = useState("");
  const pendingRequest = useRef<Submission | null>(null);
  const health = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    staleTime: 30000,
  });
  const submit = useMutation({
    mutationFn: api.submit,
    retry: false,
    onSuccess: (job) => {
      setRunId(job.id);
      history.replaceState(null, "", `#${job.id}`);
      setTab("candidates");
    },
  });
  const status = useQuery({
    queryKey: ["status", runId],
    queryFn: () => api.status(runId!),
    enabled: !!runId,
    refetchInterval: (query) => {
      const job = query.state.data as Job | undefined;
      return query.state.error ||
        job?.state === "complete" ||
        job?.state === "failed"
        ? false
        : 750;
    },
    retry: 1,
  });
  const report = useQuery({
    queryKey: ["report", runId],
    queryFn: () => api.report(runId!),
    enabled: status.data?.state === "complete",
    staleTime: Infinity,
  });
  function start(query: string) {
    if (submit.isPending) return;
    if (!pendingRequest.current || pendingRequest.current.query !== query)
      pendingRequest.current = {
        query,
        public_query: true,
        request_id: crypto.randomUUID(),
      };
    submit.mutate(pendingRequest.current);
  }
  function reset(query = "") {
    setInitialQuery(query);
    setRunId(null);
    history.replaceState(null, "", location.pathname + location.search);
    pendingRequest.current = null;
    submit.reset();
    setPage("research");
  }
  return (
    <>
      <a
        className="skip-link"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        Skip to main content
      </a>
      <header className="masthead">
        <div className="header-inner">
          <a
            href="#"
            className="brand"
            onClick={(e) => {
              e.preventDefault();
              setPage("invention");
            }}
          >
            <strong>PATENT RESEARCH</strong>
          </a>
          <nav aria-label="Main navigation">
            {([
              ["invention", "Invention search"],
              ["online", "Public online search"],
              ["research", "Offline corpus"],
              ["about", "About"],
            ] as [Page, string][]).map(([key, label]) => (
              <button
                key={key}
                className={page === key ? "current" : ""}
                aria-current={page === key ? "page" : undefined}
                onClick={() => setPage(key)}
              >
                {label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        {page === "invention" ? <LocalInvention /> : page === "online" ? <OnlineResearch /> : page === "about" ? (
          <About />
        ) : !runId ? (
          <ResearchHome
            initialQuery={initialQuery}
            health={health}
            error={submit.error}
            pending={submit.isPending}
            onSubmit={start}
            retry={() => {
              if (pendingRequest.current && !submit.isPending)
                submit.mutate(pendingRequest.current);
            }}
            onAbout={() => setPage("about")}
          />
        ) : (
          <>
            <ResultsQuery
              key={runId + (report.data ? "-loaded" : "")}
              query={report.data?.query ?? pendingRequest.current?.query ?? ""}
              onNewSearch={reset}
            />
            <div className="results-toolbar">
              {report.data && (
                <span className="result-count">
                  {report.data.patent_candidates.length} patents ·{" "}
                  {report.data.candidate_passages.length} selected passages
                </span>
              )}
              {!status.error && status.data?.state !== "failed" && (
                <Progress job={status.data} />
              )}
              {report.data && (
                <nav className="view-tabs" aria-label="Research views">
                  <button
                    aria-current={tab === "candidates" ? "page" : undefined}
                    onClick={() => setTab("candidates")}
                  >
                    Candidates
                  </button>
                  <button
                    aria-current={tab === "report" ? "page" : undefined}
                    onClick={() => setTab("report")}
                  >
                    Report
                  </button>
                </nav>
              )}
            </div>
            {status.error ? (
              <ErrorBox
                error={status.error}
                retry={() => {
                  void status.refetch();
                }}
              />
            ) : status.data?.state === "failed" ? (
              <ErrorBox
                error={status.data.error ?? "Research failed."}
                retry={() => {
                  const query = pendingRequest.current?.query;
                  reset();
                  if (query) {
                    pendingRequest.current = {
                      query,
                      public_query: true,
                      request_id: crypto.randomUUID(),
                    };
                    submit.mutate(pendingRequest.current);
                  }
                }}
              />
            ) : null}{" "}
            {report.error && (
              <ErrorBox
                error={report.error}
                retry={() => {
                  void report.refetch();
                }}
              />
            )}{" "}
            {status.data?.state === "complete" && report.isPending && (
              <p role="status">Loading candidates…</p>
            )}{" "}
            {report.data && (
              <>
                {tab === "candidates" ? (
                  <CandidateExplorer key={runId} report={report.data} />
                ) : (
                  <ReportViewer id={runId} />
                )}
              </>
            )}
          </>
        )}
      </main>
      <footer>
        Independent academic prototype · Retrieval assistance only · Not legal
        advice
      </footer>
    </>
  );
}
