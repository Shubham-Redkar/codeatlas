/**
 * File dependency relationships matching backend dependency graph schema.
 */

export interface FileDependencyResponse {
  file_id: string;
  path: string;
  dependencies: string[];
  transitive_dependencies: string[];
  dependents: string[];
  transitive_dependents: string[];
}
