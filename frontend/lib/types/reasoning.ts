/**
 * Code reasoning and citation validation types matching backend schemas.
 */

export const CITATION_STATUS = {
  VERIFIED: "verified",
  OUT_OF_BOUNDS: "out_of_bounds",
  UNRETRIEVED_FILE: "unretrieved_file",
  MALFORMED: "malformed",
} as const;

export type CitationStatus =
  (typeof CITATION_STATUS)[keyof typeof CITATION_STATUS];

export interface CodeQueryRequest {
  query: string;
  limit?: number;
}

export interface RetrievedSourceResponse {
  file_path: string;
  start_line: number;
  end_line: number;
  language: string;
  symbol_name: string;
  symbol_kind: string;
  parent_name: string | null;
  score: number;
  rrf_score: number;
  rerank_score: number | null;
  vector_rank: number | null;
  graph_rank: number | null;
  vector_distance: number | null;
  graph_depth: number | null;
  graph_direction: string | null;
}

export interface ValidatedCitationResponse {
  raw_text: string;
  file_path: string;
  start_line: number | null;
  end_line: number | null;
  status: CitationStatus;
  matched_source_path: string | null;
}

export interface CodeQueryResponse {
  answer: string;
  sources: RetrievedSourceResponse[];
  citations: ValidatedCitationResponse[];
  retrieval_mode?: "hybrid" | "unavailable";
}
