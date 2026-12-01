import { apiClient, type ApiEnvelope } from '../../shared/api/api-client';
import { userRoles, type AuthSession, type AuthUser } from './auth-types';

export type PendingRegistration = {
  registrationId: string; email: string; expiresAt: string; resendAfterSeconds: number; resendsRemaining: number;
};

export async function login(input: { identifier: string; password: string }) {
  const response = await apiClient.post<ApiEnvelope<AuthSession>>('/auth/login', input);
  return response.data.data;
}

export async function register(input: { email: string; username: string; password: string }) {
  const response = await apiClient.post<ApiEnvelope<PendingRegistration>>('/auth/register', input);
  return response.data.data;
}

export async function resendRegistrationEmail(registrationId: string) {
  const response = await apiClient.post<ApiEnvelope<PendingRegistration>>('/auth/register/resend', { registrationId });
  return response.data.data;
}

export async function getPendingRegistration() {
  const response = await apiClient.post<ApiEnvelope<PendingRegistration | null>>('/auth/register/pending');
  return response.data.data;
}

export async function cancelRegistration(registrationId: string) {
  await apiClient.post('/auth/register/cancel', { registrationId });
}

export async function recoverRegistration(input: { token: string; username: string; password: string }) {
  const response = await apiClient.post<ApiEnvelope<AuthSession>>('/auth/register/recover', input);
  return response.data.data;
}

export async function verifyRegistration(registrationId: string, code: string) {
  const response = await apiClient.post<ApiEnvelope<AuthSession>>('/auth/register/verify', { registrationId, code });
  return response.data.data;
}

export async function verifyRegistrationLink(token: string) {
  const response = await apiClient.post<ApiEnvelope<AuthSession>>('/auth/register/verify-link', { token });
  return response.data.data;
}

export async function getGoogleChallenge() {
  const response = await apiClient.post<ApiEnvelope<{ clientId: string; nonce: string } | null>>('/auth/google/challenge');
  return response.data.data;
}

export async function loginWithGoogle(credential: string, password?: string) {
  const response = await apiClient.post<ApiEnvelope<AuthSession>>('/auth/google', { credential, password });
  return response.data.data;
}

export async function getCurrentUser(signal?: AbortSignal) {
  const response = await apiClient.get<ApiEnvelope<unknown>>('/auth/me', { signal });
  const user = response.data?.data;
  if (response.data?.success !== true || !isAuthUser(user)) throw new Error('Invalid session response');
  return user;
}

function isAuthUser(value: unknown): value is AuthUser {
  if (value === null || typeof value !== 'object' || !('role' in value) || !('status' in value)) return false;
  const { role, status } = value;
  return 'userId' in value && typeof value.userId === 'string' && value.userId !== ''
    && 'email' in value && typeof value.email === 'string'
    && 'username' in value && typeof value.username === 'string'
    && userRoles.some((candidate) => candidate === role)
    && status === 'ACTIVE';
}

export async function logout() {
  const response = await apiClient.post<ApiEnvelope<{ loggedOut: boolean }>>('/auth/logout');
  return response.data.data;
}

export async function becomeAuthor() { return (await apiClient.post<ApiEnvelope<AuthSession>>('/auth/become-author')).data.data; }
