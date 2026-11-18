/**
 * Repository creation and management types matching backend schemas.
 */

export interface RepositoryCreateRequest {
  url: string;
  branch?: string | null;
}

export interface RepositoryResponse {
  id: string;
  name: string;
  url: string;
  branch: string;
  file_count: number;
}
