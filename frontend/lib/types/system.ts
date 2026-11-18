/**
 * System and service health responses.
 */

export interface RootServiceResponse {
  service: string;
  message: string;
  status: string;
}

export interface HealthResponse {
  status: string;
}

export interface ReadinessResponse {
  status: string;
}
