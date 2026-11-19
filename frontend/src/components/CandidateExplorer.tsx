import { useId, useMemo, useState } from "react";
import { ExternalLink, FileSearch, Search, Info } from "lucide-react";
import type { Candidate, Passage, Report } from "../types";
import { safeSource, score } from "../lib";
function ScoreHelp() {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <span
      className="score-help"
      onKeyDown={(event) => {
        if (event.key === "Escape") setOpen(false);
      }}
    >
      <button
        type="button"
        aria-label="About BM25 scores"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        onBlur={() => setOpen(false)}
      >
        <Info size={14} aria-hidden="true" />
      </button>
      <span id={id} hidden={!open} role="note">
        BM25 is a retrieval ranking score, not legal confidence or relevance
        probability. All candidates are unverified.
      </span>
    </span>
  );
}
export function SourceLink({ url }: { url?: string | null }) {
  const href = safeSource(url);
  return href ? (
    <a
      className="source-link"
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      referrerPolicy="no-referrer"
    >
      Public source <ExternalLink size={13} />
      <span className="sr-only"> (opens external website)</span>
    </a>
  ) : (
    <span className="muted">Source link unavailable</span>
  );
}
export function Evidence({
  candidate,
  passages,
}: {
  candidate?: Candidate;
  passages: Passage[];
}) {
  if (!candidate)
    return (
      <div className="empty">
        <FileSearch />
        <h3>No candidate selected</h3>
        <p>Select a patent to inspect its source passages.</p>
      </div>
    );
  return (
    <>
      <div className="evidence-header">
        <span className="mono red">{candidate.patent_id}</span>
        <h2>{candidate.title || "Untitled patent"}</h2>
        <SourceLink url={candidate.source_url} />
      </div>
      {passages.length ? (
        passages.map((p) => (
          <article className="passage" key={p.chunk_id}>
            <div className="section-heading">
              <h3>{p.section}</h3>
              <span className="mono">Passage rank {p.passage_stage_rank}</span>
            </div>
            <blockquote>
              <mark>{p.excerpt}</mark>
            </blockquote>
            <details>
              <summary>Source details</summary>
              <p className="locator">
                Source span [{p.source_start}, {p.source_end}) · Unicode code
                points within this section
              </p>
              <dl>
                <dt>Patent</dt>
                <dd>{p.patent_id}</dd>
                <dt>Section</dt>
                <dd>{p.section}</dd>
                <dt>Patent rank / score</dt>
                <dd>
                  {p.patent_stage_rank} / {score(p.patent_stage_score)}
                </dd>
                <dt>Chunk ID</dt>
                <dd className="mono break-all">{p.chunk_id}</dd>
                <dt>Passage BM25 score</dt>
                <dd>{score(p.passage_stage_score)}</dd>
                <dt>Verification</dt>
                <dd>{p.verification_status}</dd>
              </dl>
              <p className="muted">{p.match_explanation}</p>
            </details>
          </article>
        ))
      ) : (
        <div className="empty">
          <FileSearch />
          <h3>No selected passage for this patent</h3>
          <p>
            This patent is a first-stage candidate. The report selects at most
            five passages across all candidates, with one per patent.
          </p>
        </div>
      )}
    </>
  );
}
export function CandidateExplorer({ report }: { report: Report }) {
  const [selected, setSelected] = useState(
    report.patent_candidates[0]?.patent_id,
  );
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState("rank");
  const [withEvidence, setWithEvidence] = useState(false);
  const visible = useMemo(
    () =>
      report.patent_candidates
        .filter(
          (c) =>
            `${c.patent_id} ${c.title ?? ""}`
              .toLowerCase()
              .includes(filter.toLowerCase()) &&
            (!withEvidence ||
              report.candidate_passages.some(
                (p) => p.patent_id === c.patent_id,
              )),
        )
        .sort((a, b) =>
          sort === "title"
            ? (a.title ?? "").localeCompare(b.title ?? "")
            : a.patent_stage_rank - b.patent_stage_rank,
        ),
    [report, filter, sort, withEvidence],
  );
  const candidate = visible.find((c) => c.patent_id === selected) ?? visible[0];
  return (
    <section aria-label="Candidate explorer">
      <div className="explorer">
        <div className="candidate-panel">
          <div className="candidate-tools">
            <label className="search-field">
              <Search size={16} />
              <input
                aria-label="Filter candidates"
                placeholder="Filter by title or patent ID"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
            </label>
            <details className="filter-options">
              <summary>
                Options{sort !== "rank" || withEvidence ? " •" : ""}
                <span className="sr-only">: sort and filter candidates</span>
              </summary>
              <div className="options-panel">
                <label>
                  Sort{" "}
                  <select
                    aria-label="Sort candidates"
                    value={sort}
                    onChange={(e) => setSort(e.target.value)}
                  >
                    <option value="rank">Retrieval rank</option>
                    <option value="title">Patent title</option>
                  </select>
                </label>
                <label className="checkbox compact">
                  <input
                    type="checkbox"
                    checked={withEvidence}
                    onChange={(e) => setWithEvidence(e.target.checked)}
                  />
                  With selected passages only
                </label>
              </div>
            </details>
          </div>
          <div className="list-caption">
            <h2>Candidates</h2>
            <span className="score-label">
              BM25 <ScoreHelp />
            </span>
          </div>
          <div className="candidate-list" aria-label="Candidate patents">
            {visible.map((c) => (
              <button
                key={c.patent_id}
                className={`candidate ${candidate?.patent_id === c.patent_id ? "selected" : ""}`}
                aria-pressed={candidate?.patent_id === c.patent_id}
                onClick={() => setSelected(c.patent_id)}
              >
                <span className="rank">
                  {String(c.patent_stage_rank).padStart(2, "0")}
                </span>
                <span className="candidate-content">
                  <span className="mono patent-id">{c.patent_id}</span>
                  <strong title={c.title ?? undefined}>
                    {c.title || "Untitled patent"}
                  </strong>
                  <span className="candidate-meta">
                    BM25 {score(c.patent_stage_score)}
                  </span>
                </span>
              </button>
            ))}
            {!visible.length && (
              <div className="empty">
                <h3>
                  {report.patent_candidates.length
                    ? "No matching candidates"
                    : "No candidates returned"}
                </h3>
                <p>
                  {report.patent_candidates.length
                    ? "Clear your filters to see all retrieved patents."
                    : "Try a different public technical description."}
                </p>
              </div>
            )}
          </div>
        </div>
        <div className="evidence-panel">
          <Evidence
            candidate={candidate}
            passages={report.candidate_passages.filter(
              (p) => p.patent_id === candidate?.patent_id,
            )}
          />
        </div>
      </div>
    </section>
  );
}
