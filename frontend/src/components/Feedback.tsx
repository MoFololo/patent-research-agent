import { AlertCircle, Check, LoaderCircle } from "lucide-react";
import { Button } from "./ui/button";
import type { Job } from "../types";
export function ErrorBox({
  error,
  retry,
}: {
  error: Error | string;
  retry?: () => void;
}) {
  return (
    <div className="error-box" role="alert">
      <AlertCircle size={18} />
      <div>
        <strong>Unable to continue</strong>
        <p>{typeof error === "string" ? error : error.message}</p>
        {retry && (
          <Button variant="outline" size="sm" onClick={retry}>
            Retry
          </Button>
        )}
      </div>
    </div>
  );
}
export function Progress({ job }: { job?: Job }) {
  const done = job?.state === "complete";
  const stage = job?.stage ?? "queued";
  const label = done
    ? "Complete"
    : !job
      ? "Connecting…"
      : stage === "report"
        ? "Preparing report…"
        : stage === "queued"
          ? "Queued…"
          : "Two-stage retrieval & excerpt extraction…";
  return (
    <span className={`progress ${done ? "complete" : ""}`} role="status">
      {done ? (
        <Check size={14} aria-hidden="true" />
      ) : (
        <LoaderCircle size={14} className="spin" aria-hidden="true" />
      )}
      <span>{label}</span>
      {job && (
        <span className="elapsed">
          {job.elapsed_seconds < 0.1 ? "<0.1" : job.elapsed_seconds.toFixed(1)}s
          elapsed
        </span>
      )}
    </span>
  );
}
