import AsyncStorage from '@react-native-async-storage/async-storage';
import { getCurrentUser } from '../api/auth-api';
import { ApiClientError, getApiErrorMessage, isCanceledRequest, setAccessToken } from '../api/api-client';
import type { CurrentUser } from '../api/types';

const tokenStorageKey = 'ephurin_mobile_access_token';
let sessionRevision = 0;

type SessionRestore =
  | { kind: 'authenticated'; user: CurrentUser }
  | { kind: 'guest'; notice?: string }
  | { kind: 'failed'; message: string }
  | { kind: 'superseded' };

export async function persistSession(accessToken: string) {
  const revision = ++sessionRevision;
  await AsyncStorage.setItem(tokenStorageKey, accessToken);
  if (revision === sessionRevision) setAccessToken(accessToken);
}

export async function clearSession() {
  ++sessionRevision;
  setAccessToken(null);
  await AsyncStorage.removeItem(tokenStorageKey);
}

function isRejectedSession(error: unknown) {
  if (!(error instanceof ApiClientError)) return false;
  return (error.status === 401 && ['AUTH_002', 'AUTH_005', 'AUTH_006', 'AUTH_009'].includes(error.code))
    || (error.status === 403 && error.code === 'AUTH_ACCOUNT_INACTIVE');
}

export async function restoreSession(signal?: AbortSignal): Promise<SessionRestore> {
  const revision = ++sessionRevision;
  const isCurrent = () => revision === sessionRevision && !signal?.aborted;
  try {
    const accessToken = await AsyncStorage.getItem(tokenStorageKey);
    if (!isCurrent()) return { kind: 'superseded' };
    if (!accessToken) return { kind: 'guest' };

    setAccessToken(accessToken);
    const user = await getCurrentUser(signal);
    return isCurrent() ? { kind: 'authenticated', user } : { kind: 'superseded' };
  } catch (error) {
    if (!isCurrent() || isCanceledRequest(error)) return { kind: 'superseded' };
    const message = getApiErrorMessage(error, {
      operation: 'auth.session', fallback: 'Chưa xác minh được phiên đăng nhập. Vui lòng thử lại.'
    });
    if (isRejectedSession(error)) {
      setAccessToken(null);
      await AsyncStorage.removeItem(tokenStorageKey).catch(() => {});
      return isCurrent() ? { kind: 'guest', notice: message ?? undefined } : { kind: 'superseded' };
    }
    // Preserve the stored credential for a retry, without attaching it to other requests.
    setAccessToken(null);
    return message ? { kind: 'failed', message } : { kind: 'superseded' };
  }
}
