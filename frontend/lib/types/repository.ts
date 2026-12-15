/**
 * Repository creation and management types matching backend schemas.
 */

export interface RepositoryCreateRequest {
  url: string;
  branch?: string | null;
}

export type EmbeddingStatus = "completed" | "partial" | "unavailable";

export interface RepositoryResponse {
  id: string;
  name: string;
  url: string;
  branch: string;
  file_count: number;
  commit_sha?: string | null;
  embedding_model?: string | null;
  embedding_status?: EmbeddingStatus;
  total_chunks?: number;
  embedded_chunks?: number;
}

export interface RepositoryFileItem {
  id: string;
  path: string;
  language?: string | null;
  size_bytes?: number;
}

export interface RepositoryFileContentResponse {
  file_id: string;
  repository_id: string;
  path: string;
  language?: string | null;
  size_bytes: number;
  content: string;
  encoding: string;
  commit_sha?: string | null;
}

