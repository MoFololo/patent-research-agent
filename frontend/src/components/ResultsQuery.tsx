import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { Button } from "./ui/button";

export function ResultsQuery({
  query,
  onNewSearch,
}: {
  query: string;
  onNewSearch: (query: string) => void;
}) {
  const [draft, setDraft] = useState(query);
  return (
    <form
      className="results-query"
      onSubmit={(event) => {
        event.preventDefault();
        onNewSearch(draft);
      }}
    >
      <label htmlFor="current-query" className="sr-only">
        Current research query
      </label>
      <input
        id="current-query"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        maxLength={4000}
        placeholder="Research query"
        title={draft}
        aria-describedby="new-search-help"
      />
      <span id="new-search-help" className="sr-only">
        New search opens this query for review and public-content confirmation
        before submitting.
      </span>
      <Button type="submit" variant="outline">
        New search <ArrowRight size={15} aria-hidden="true" />
      </Button>
    </form>
  );
}
