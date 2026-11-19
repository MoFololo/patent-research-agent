import { Database, LockKeyhole, ScanText } from "lucide-react";
export function About() {
  return (
    <section className="about panel">
      <span className="eyebrow">SYSTEM INFORMATION</span>
      <h1>
        Research assistance.
        <br />
        Human judgment.
      </h1>
      <p className="lead">
        An independent academic prototype for finding public patent candidates
        and inspecting their original source text.
      </p>
      <div className="about-grid">
        <article>
          <Database />
          <h2>Data & provenance</h2>
          <p>
            The default corpus is the 60-patent HUPD public pilot
            (CC-BY-SA-4.0). Search covers only the sections present in the
            configured local corpus, not the global patent record. Corpus
            metadata declares public data; this is not an automatic
            confidentiality check.
          </p>
          <p>
            Every report includes input SHA-256 hashes, retrieval configuration,
            section-relative Unicode offsets and source URLs. Publication dates
            are not supplied by the current report schema.
          </p>
        </article>
        <article>
          <LockKeyhole />
          <h2>Processing boundary</h2>
          <p>
            This web workflow uses offline BM25 with verification off. Queries
            and document text stay in this local server process. No embedding
            service, external model, telemetry, analytics or remote fonts are
            used.
          </p>
          <p>
            Opening a public-source link is an explicit visit to an external
            website. No query or referring page is sent by the workbench.
            Reports are downloaded only when you choose to save them.
          </p>
        </article>
        <article>
          <ScanText />
          <h2>Method & limitations</h2>
          <p>
            Titles and abstracts are ranked first (up to 20 patents). Body
            passages within those candidates are ranked next (up to five
            passages, one per patent). Similarity scores are ranking values, not
            probabilities.
          </p>
          <p>
            No novelty, validity, infringement, patentability, legal-risk or
            definitive prior-art conclusions are made. This is not a substitute
            for professional patent research or legal advice.
          </p>
        </article>
      </div>
      <div className="notice">
        <strong>Temporary research sessions</strong>
        <p>
          Runs are retained only in server memory (up to 32; oldest finished
          runs are evicted). Refreshing can reopen the current run on this tab,
          but restarting the server removes all runs. Download reports before
          restarting. There is no persistent history.
        </p>
      </div>
      <p className="muted">
        CMU-inspired visual styling. Independent academic prototype; not an
        official Carnegie Mellon University service and not endorsed by the
        university.
      </p>
    </section>
  );
}
