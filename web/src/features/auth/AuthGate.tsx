import { Alert, Button, Stack } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import type { PropsWithChildren } from 'react';
import { useEffect } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { navigationHref, roleHomePath } from '../../shared/routes';
import { ApiClientError, getApiErrorMessage, isCanceledRequest } from '../../shared/api/api-client';
import { getCurrentUser } from './auth-api';
import type { UserRole } from './auth-types';
import { useAuthStore } from './useAuthStore';
import { LoadingState, PermissionState } from '../../shared/components/PageStates';

// Restores the signed-in user from a stored access token; a rejected token clears the session.
function useSessionRestore() {
  const accessToken = useAuthStore((state) => state.accessToken);
  const user = useAuthStore((state) => state.user);
  const sessionStatus = useAuthStore((state) => state.sessionStatus);
  const beginRestore = useAuthStore((state) => state.beginRestore);
  const setUser = useAuthStore((state) => state.setUser);
  const clearSession = useAuthStore((state) => state.clearSession);
  const rejectSession = useAuthStore((state) => state.rejectSession);
  const sessionRevision = useAuthStore((state) => state.sessionRevision);

  const currentUserQuery = useQuery({
    queryKey: ['auth', 'me', sessionRevision],
    queryFn: ({ signal }) => getCurrentUser(signal),
    gcTime: 0,
    enabled: Boolean(accessToken && !user),
    retry: false
  });

  useEffect(() => {
    if (accessToken && !user && sessionStatus === 'unknown') {
      beginRestore();
    }
  }, [accessToken, beginRestore, sessionStatus, user]);

  useEffect(() => {
    if (!accessToken || useAuthStore.getState().sessionRevision !== sessionRevision) return;
    if (currentUserQuery.data) {
      setUser(currentUserQuery.data);
    } else if (isRejectedSession(currentUserQuery.error)) {
      const message = getApiErrorMessage(currentUserQuery.error, { operation: 'auth.session' });
      if (message) rejectSession(accessToken, message);
    }
  }, [accessToken, currentUserQuery.data, currentUserQuery.error, rejectSession, sessionRevision, setUser]);

  const restoreError = !currentUserQuery.isFetching && currentUserQuery.isError && !isRejectedSession(currentUserQuery.error) &&
    !isCanceledRequest(currentUserQuery.error)
    ? (getApiErrorMessage(currentUserQuery.error, {
        operation: 'auth.session', fallback: 'Chưa xác minh được phiên đăng nhập. Vui lòng thử lại.'
      }) ?? null)
    : null;

  return { accessToken, user, clearSession, restoreError, retry: () => void currentUserQuery.refetch() };
}

function isRejectedSession(error: unknown) {
  if (!(error instanceof ApiClientError)) return false;
  return (error.status === 401 && ['AUTH_002', 'AUTH_005', 'AUTH_006', 'AUTH_009'].includes(error.code))
    || (error.status === 403 && error.code === 'AUTH_ACCOUNT_INACTIVE');
}

function SessionRestoreState({ error, retry, onExit, exitLabel }: {
  error: string | null;
  retry: () => void;
  onExit: () => void;
  exitLabel: string;
}) {
  return <Stack align="flex-start" gap="sm">
    {error ? <Alert color="red" role="alert">
      <Stack align="flex-start" gap="sm">
        {error}
        <Button onClick={retry} variant="light">Thử lại</Button>
      </Stack>
    </Alert> : <LoadingState label="Đang khôi phục phiên đăng nhập…" />}
    <Button onClick={onExit} variant="subtle">{exitLabel}</Button>
  </Stack>;
}

const roleLabels: Record<UserRole, string> = {
  READER: 'Độc giả',
  AUTHOR: 'Tác giả',
  ADMIN: 'Quản trị viên',
  MODERATOR: 'Điều hành viên'
};

export function AuthGate({ children }: PropsWithChildren) {
  const { accessToken, user, clearSession, restoreError, retry } = useSessionRestore();
  const { pathname, search, hash } = useLocation();

  if (!accessToken) {
    return <Navigate to={navigationHref('/login')} state={{ returnTo: { pathname, search, hash } }} replace />;
  }

  if (!user) {
    return <SessionRestoreState error={restoreError} retry={retry} onExit={clearSession} exitLabel="Đăng nhập lại" />;
  }

  if (user.status === 'LOCKED') {
    return <PermissionState requiredRole="Tài khoản đang hoạt động (chưa bị khóa)" onBack={clearSession} />;
  }

  return children;
}

// Public pages: guests see them without logging in, while a stored session is still restored so
// signed-in users keep their navigation and per-user state. Mutations stay protected by the API.
export function OptionalSession({ children }: PropsWithChildren) {
  const { accessToken, user, clearSession, restoreError, retry } = useSessionRestore();

  if (accessToken && !user) {
    return <SessionRestoreState error={restoreError} retry={retry} onExit={clearSession} exitLabel="Tiếp tục với tư cách khách" />;
  }

  return children;
}

export function RoleGuard({ roles, children }: PropsWithChildren<{ roles: UserRole[] }>) {
  const user = useAuthStore((state) => state.user);
  const navigate = useNavigate();

  if (!user) {
    return <AuthGate>{children}</AuthGate>;
  }

  if (!roles.includes(user.role)) {
    return (
      <PermissionState
        requiredRole={roles.map((role) => roleLabels[role]).join(' hoặc ')}
        onBack={() => navigate(roleHomePath(user.role), { replace: true })}
      />
    );
  }

  return children;
}

export function RoleHomeRedirect() {
  const user = useAuthStore((state) => state.user);

  return <Navigate to={roleHomePath(user?.role)} replace />;
}
