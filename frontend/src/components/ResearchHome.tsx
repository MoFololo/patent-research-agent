import type { UseQueryResult } from "@tanstack/react-query";
import type { Health } from "../types";
import { ResearchForm } from "./ResearchForm";
import { ErrorBox } from "./Feedback";
export function ResearchHome({
  initialQuery,
  health,
  error,
  pending,
  onSubmit,
  retry,
  onAbout,
}: {
  initialQuery?: string;
  health: UseQueryResult<Health, Error>;
  error: Error | null;
  pending: boolean;
  onSubmit: (query: string) => void;
  retry: () => void;
  onAbout: () => void;
}) {
  return (
    <>
      {error && <ErrorBox error={error} retry={retry} />}
      <div className="home-grid">
        <ResearchForm
          initialQuery={initialQuery}
          onSubmit={onSubmit}
          pending={pending}
        />
        <aside className="research-sidebar">
          <section className="panel corpus-card">
            <h2>Local public corpus</h2>
            {health.data ? (
              <p className="corpus-count">
                {health.data.document_count}
                <span>patent documents available</span>
              </p>
            ) : health.error ? (
              <ErrorBox
                error={health.error}
                retry={() => {
                  void health.refetch();
                }}
              />
            ) : (
              <p role="status">Checking corpus…</p>
            )}
            <dl>
              <dt>Retrieval</dt>
              <dd>Two-stage BM25</dd>
              <dt>Verification</dt>
              <dd>Off · human review</dd>
              <dt>Output</dt>
              <dd>Markdown + JSON</dd>
            </dl>
          </section>
          <section className="privacy-card">
            <h3>Keep research public.</h3>
            <p>
              Use public or fictional descriptions only. This workflow processes
              text locally, without external model calls.
            </p>
            <button onClick={() => onAbout()}>
              Privacy and system details
            </button>
          </section>
        </aside>
      </div>
    </>
  );
}
