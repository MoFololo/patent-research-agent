import { useQuery } from "@tanstack/react-query";
import Markdown from "react-markdown";
import { Download } from "lucide-react";
import { api } from "../api";
import { safeSource } from "../lib";
import { Button } from "./ui/button";
import { ErrorBox } from "./Feedback";
/** Same-origin link to an original saved by the task. */
const savedFile = (href?: string) => !!href && /^\/api\/research\/[0-9a-f-]{36}\/files\/[0-9a-f]{64}\?inline=1(#page=\d+)?$/.test(href);
export function ReportViewer({ id }: { id: string }) {
  const markdown = useQuery({
    queryKey: ["markdown", id],
    queryFn: () => api.markdown(id),
    staleTime: Infinity,
  });
  return (
    <section>
      <div className="report-actions">
        <div className="download-actions">
          {(["markdown", "json"] as const).map((format) => (
            <Button key={format} variant="outline" asChild>
              <a href={`/api/research/${id}/report?format=${format}`} download>
                <Download size={15} />
                {format === "json" ? "JSON" : "Markdown"}
              </a>
            </Button>
          ))}
        </div>
      </div>
      {markdown.isPending && <p role="status">Loading report…</p>}
      {markdown.error && (
        <ErrorBox
          error={markdown.error}
          retry={() => {
            void markdown.refetch();
          }}
        />
      )}{" "}
      {markdown.data && (
        <article className="report panel">
          <Markdown
            components={{
              h3: ({ children }) => {
                const match = /^Evidence (E\d+) ·/.exec(String(children));
                return <h3 id={match ? `evidence-${match[1].toLowerCase()}` : undefined} tabIndex={match ? -1 : undefined}>{children}</h3>;
              },
              a: ({ href, children }) =>
                href && /^#evidence-e\d+$/.test(href) ? <a href={href} onClick={event => {
                  event.preventDefault();
                  const target = document.getElementById(href.slice(1));
                  target?.scrollIntoView({ block: 'start' });
                  target?.focus({ preventScroll: true });
                }}>{children}</a> : safeSource(href) || savedFile(href) ? (
                  <a
                    href={href}
                    target="_blank"
                    rel="noopener noreferrer"
                    referrerPolicy="no-referrer"
                  >
                    {children} ↗
                  </a>
                ) : (
                  <span>{children}</span>
                ),
              img: ({ alt }) => <span>{alt}</span>,
            }}
          >
            {markdown.data}
          </Markdown>
        </article>
      )}
    </section>
  );
}
