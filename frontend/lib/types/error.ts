/**
 * Error payload shapes returned by the FastAPI backend.
 */

export interface ApiValidationErrorItem {
  loc: (string | number)[];
  msg: string;
  type: string;
}

export interface ApiErrorPayload {
  detail?: string | ApiValidationErrorItem[];
  code?: string;
}
