/** Wire contracts for schema-3 reports and the loopback web adapter. */
export interface Health {
  status: "ready";
  document_count: number;
  retriever: "bm25";
  verification_mode: "off";
  processing: "local";
  persistent_sessions: boolean;
}
export interface Job {
  id: string;
  state: "queued" | "running" | "complete" | "failed";
  stage: "queued" | "retrieval" | "report" | "complete" | "failed";
  elapsed_seconds: number;
  error: string | null;
  candidate_count: number | null;
  passage_count: number | null;
}
export interface Candidate {
  patent_id: string;
  title: string | null;
  source_url: string | null;
  patent_stage_rank: number;
  patent_stage_score: number | null;
}
export interface Passage extends Candidate {
  section: string;
  chunk_id: string;
  excerpt: string;
  source_start: number;
  source_end: number;
  passage_stage_rank: number;
  passage_stage_score: number;
  verification_status: string;
  match_explanation: string;
  rank: number;
}
export interface Report {
  schema_version: number;
  query: string;
  report_status: string;
  retrieval_method: string;
  verification_mode: string;
  disclaimer: string;
  limitations: string[];
  patent_candidates: Candidate[];
  candidate_passages: Passage[];
  configuration: Record<string, unknown>;
  run_metadata: Record<string, unknown>;
}
export interface Submission {
  query: string;
  public_query: true;
  request_id: string;
}
