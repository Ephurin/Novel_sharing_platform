import axios from 'axios';
import { normalizeRequestError } from './error-feedback';
export { ApiClientError, apiResponseError, getApiErrorMessage, isCanceledRequest } from './error-feedback';
export const apiClient = axios.create({
  baseURL:
    import.meta.env?.VITE_API_BASE_URL ||
    'http://localhost:4000/api/v1',
  withCredentials: true
});

apiClient.interceptors.request.use((config) => {
  let accessToken: string | null = null;
  try {
    accessToken = localStorage.getItem('ephurin_access_token') ?? sessionStorage.getItem('ephurin_access_token');
  } catch { /* Continue as guest if storage is blocked. */ }

  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }

  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => { throw normalizeRequestError(error); }
);

export type ApiEnvelope<TData> = {
  success: boolean;
  data: TData;
  error: {
    code: string;
    message: string;
    details?: unknown;
  } | null;
  meta: Record<string, unknown>;
};
