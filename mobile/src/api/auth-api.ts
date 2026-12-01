import { apiClient, type ApiEnvelope } from './api-client';
import type { CurrentUser } from './types';

export type AuthSession = {
  accessToken: string;
  refreshToken?: string;
  user: CurrentUser;
};

type RegistrationStatus = {
  registrationId: string; email: string; expiresAt: string; resendAfterSeconds: number; resendsRemaining: number;
};
export type RegistrationContext = { registrationId: string; resendToken: string };
export type PendingRegistration = RegistrationStatus & RegistrationContext;

export async function login(input: { identifier: string; password: string }) {
  const response = await apiClient.post<ApiEnvelope<AuthSession>>('/auth/login', input);
  return response.data.data;
}

export async function register(input: { email: string; username: string; password: string }) {
  const response = await apiClient.post<ApiEnvelope<PendingRegistration>>('/auth/register/native', input);
  return response.data.data;
}

export async function resendRegistration(registration: RegistrationContext) {
  const { registrationId, resendToken } = registration;
  const response = await apiClient.post<ApiEnvelope<PendingRegistration>>('/auth/register/native/resend', { registrationId, resendToken });
  return response.data.data;
}

export async function getPendingRegistration(context: RegistrationContext) {
  const response = await apiClient.post<ApiEnvelope<RegistrationStatus | null>>('/auth/register/native/pending', context);
  return response.data.data;
}

export async function cancelRegistration({ registrationId, resendToken }: RegistrationContext) {
  await apiClient.post('/auth/register/native/cancel', { registrationId, resendToken });
}

export async function verifyRegistration(registrationId: string, code: string) {
  const response = await apiClient.post<ApiEnvelope<AuthSession>>('/auth/register/verify', { registrationId, code });
  return response.data.data;
}

export async function getCurrentUser(signal?: AbortSignal) {
  const response = await apiClient.get<ApiEnvelope<unknown>>('/auth/me', { signal });
  const user = response.data?.data;
  if (response.data?.success !== true || !isCurrentUser(user)) throw new Error('Invalid session response');
  return user;
}

function isCurrentUser(value: unknown): value is CurrentUser {
  if (value === null || typeof value !== 'object' || !('role' in value) || !('status' in value)) return false;
  const { role, status } = value;
  return 'userId' in value && typeof value.userId === 'string' && value.userId !== ''
    && 'email' in value && typeof value.email === 'string'
    && 'username' in value && typeof value.username === 'string'
    && (role === 'READER' || role === 'AUTHOR' || role === 'ADMIN' || role === 'MODERATOR')
    && status === 'ACTIVE';
}
