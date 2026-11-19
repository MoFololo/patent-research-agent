import { useState } from "react";
import { ArrowRight, LockKeyhole } from "lucide-react";
import { Button } from "./ui/button";
export function ResearchForm({
  onSubmit,
  pending,
  initialQuery = "",
}: {
  onSubmit: (query: string) => void;
  pending: boolean;
  initialQuery?: string;
}) {
  const [query, setQuery] = useState(initialQuery);
  const [publicQuery, setPublicQuery] = useState(false);
  const [error, setError] = useState("");
  return (
    <section className="panel query-panel">
      <h1>Search public patents</h1>
      <p className="muted">
        Describe a public or fictional technology to find candidate patents and
        original source passages.
      </p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (!query.trim() || query.trim().length > 4000) {
            setError("Enter a research query between 1 and 4,000 characters.");
            return;
          }
          if (!publicQuery) {
            setError(
              "Confirm that your query contains only public or fictional information.",
            );
            return;
          }
          setError("");
          onSubmit(query.trim());
        }}
      >
        <label htmlFor="research-query">Research query</label>
        <textarea
          id="research-query"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          maxLength={4000}
          rows={4}
          aria-describedby="query-help query-error"
          aria-invalid={!!error}
          placeholder="e.g. A battery cooling system that regulates cell temperature during rapid charging…"
          disabled={pending}
        />
        <div className="input-help">
          <span id="query-help">
            Describe the mechanism and intended application.
          </span>
          <span>{query.length.toLocaleString()} / 4,000</span>
        </div>
        <div className="examples">
          <span>Try a public topic</span>
          {[
            "Battery thermal management during charging",
            "Detecting and tracking objects across video image frames",
            "Secure authentication and encrypted communication between network devices",
          ].map((text, i) => (
            <button
              type="button"
              key={text}
              disabled={pending}
              onClick={() => setQuery(text)}
            >
              {
                [
                  "Battery cooling",
                  "Video object tracking",
                  "Network authentication",
                ][i]
              }{" "}
              <ArrowRight size={12} />
            </button>
          ))}
        </div>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={publicQuery}
            onChange={(e) => setPublicQuery(e.target.checked)}
            disabled={pending}
          />
          <span>
            My query contains only public or fictional information, with no
            confidential invention details.
          </span>
        </label>
        <p
          id="query-error"
          role={error ? "alert" : undefined}
          className="field-error"
        >
          {error}
        </p>
        <div className="form-bottom">
          <span>
            <LockKeyhole size={15} /> Offline BM25 · no external model
          </span>
          <Button type="submit" disabled={pending}>
            {pending ? "Submitting…" : "Start Research"}
            <ArrowRight size={16} />
          </Button>
        </div>
      </form>
    </section>
  );
}
