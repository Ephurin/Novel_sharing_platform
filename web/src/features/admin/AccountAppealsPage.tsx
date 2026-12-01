import { formatDateTime } from '../../shared/lib/format-vi';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Button, Divider, PasswordInput, TextInput, Textarea, useComputedColorScheme } from '@mantine/core';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { AuthorNavbar, AuthorTheme } from '../../shared/components/AuthorTheme';
import { FeedbackReveal } from '../../shared/components/ActionFeedback';
import { ThemeControl } from '../../shared/components/ThemeControl';
import { apiClient, apiResponseError, getApiErrorMessage } from '../../shared/api/api-client';
import { useAuthStore } from '../auth/useAuthStore';
import { loadGoogleIdentity } from '../auth/GoogleSignIn';
import {
  AdminHeader,
  AdminPanel,
  AdminConfirm,
  AdminError,
  AdminId,
  Status,
  dateTime,
  labels
} from './AdminShared';
import { EmptyState, LoadingState, ErrorState } from '../../shared/components/PageStates';
import './admin.css';

type Decision = {
  audit_id: string;
  target_type: string;
  target_id: string;
  action: string;
  active: boolean;
  reason: string;
  created_at: string;
  appeal_id?: string;
  appeal_status?: string;
  message?: string;
  resolution?: string;
};

async function readAppealResponse<T>(response: Response): Promise<T> {
  const result: unknown = await response.json().catch(() => null);
  if (!response.ok || typeof result !== 'object' || result === null || !('data' in result)
    || ('success' in result && result.success === false)) throw apiResponseError(response.status, result);
  return result.data as T;
}

async function accountApi<T>(path: string, token: string, body?: unknown): Promise<T> {
  const response = await fetch(`${apiClient.defaults.baseURL}/account${path}`, {
    method: body ? 'POST' : 'GET',
    headers: {
      'content-type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    ...(body ? { body: JSON.stringify(body) } : {})
  });
  return readAppealResponse<T>(response);
}

async function appealGoogleApi<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${apiClient.defaults.baseURL}/account/appeal-session/google${path}`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'content-type': 'application/json' },
    ...(body ? { body: JSON.stringify(body) } : {})
  });
  return readAppealResponse<T>(response);
}

function AppealGoogleVerify({ onSession }: { onSession: (token: string) => void }) {
  const theme = useComputedColorScheme('light');
  const button = useRef<HTMLDivElement>(null);
  const sending = useRef(false);
  const [error, setError] = useState('');
  const { data: challenge, isError, refetch } = useQuery({
    queryKey: ['account', 'appeal-google-challenge'],
    queryFn: () => appealGoogleApi<{ clientId: string; nonce: string } | null>('/challenge'),
    retry: false,
    staleTime: Infinity,
    gcTime: 0
  });

  const submit = async (credential: string) => {
    if (sending.current) return;
    sending.current = true;
    setError('');
    try {
      const session = await appealGoogleApi<{ token: string }>('', { credential });
      onSession(session.token);
    } catch (caught) {
      setError(getApiErrorMessage(caught, {
        operation: 'appeal.verify', fallback: 'Chưa xác minh được bằng Google. Hãy thử lại hoặc dùng cách xác minh khác.'
      }) ?? '');
      void refetch();
    } finally {
      sending.current = false;
    }
  };

  useEffect(() => {
    const mount = button.current;
    if (!challenge || !mount) return;
    let active = true;
    void loadGoogleIdentity()
      .then((identity) => {
        if (!active) return;
        identity.initialize({
          client_id: challenge.clientId,
          nonce: challenge.nonce,
          callback: ({ credential }) => {
            if (active && credential) void submit(credential);
          }
        });
        mount.replaceChildren();
        identity.renderButton(mount, {
          theme: theme === 'dark' ? 'filled_black' : 'outline',
          size: 'large',
          text: 'continue_with',
          width: Math.min(400, Math.floor(mount.clientWidth) || 320),
          locale: 'vi'
        });
      })
      .catch(() => {
        if (active) setError('Không tải được nút xác minh Google.');
      });
    return () => {
      active = false;
    };
  }, [challenge, theme]);

  if (challenge === null) return null;
  return (
    <>
      <Divider my="sm" label="hoặc" labelPosition="center" />
      <h3 className="admin-muted">Xác minh bằng Google cho tài khoản Google-only</h3>
      <div ref={button} />
      {isError && (
        <p className="admin-muted" role="alert">
          Không lấy được yêu cầu xác minh Google. Hãy tải lại trang.
        </p>
      )}
      {error && (
        <Alert color="red" role="alert" mt="xs">
          {error}
        </Alert>
      )}
    </>
  );
}

export function AccountAppealsPage() {
  const user = useAuthStore((s) => s.user);
  const [token, setToken] = useState(
    () =>
      sessionStorage.getItem('storycraft_appeal_token') ||
      localStorage.getItem('ephurin_access_token') ||
      ''
  );
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [selected, setSelected] = useState<Decision | null>(null);
  const [message, setMessage] = useState('');
  const cache = useQueryClient();

  const query = useQuery({
    queryKey: ['account-decisions', token],
    queryFn: () => accountApi<Decision[]>('/decisions', token),
    enabled: !!token,
    retry: false
  });

  const login = useMutation({
    mutationFn: () =>
      accountApi<{ token: string }>('/appeal-session', '', { identifier, password }),
    onSuccess: (session) => {
      sessionStorage.setItem('storycraft_appeal_token', session.token);
      setToken(session.token);
      setPassword('');
    }
  });

  const appeal = useMutation({
    mutationFn: () => accountApi('/appeals', token, { auditId: selected!.audit_id, message }),
    onSuccess: async () => {
      setSelected(null);
      await cache.invalidateQueries({ queryKey: ['account-decisions'] });
    }
  });

  const messageError =
    message.length > 0 && message.trim().length < 10
      ? 'Vui lòng nhập ít nhất 10 ký tự.'
      : undefined;

  return (
    <AuthorTheme>
      {user && <AuthorNavbar />}
      <div className="admin-shell admin-appeal-portal">
        {(!user || token) && (
          <div className="admin-actions" style={{ marginBottom: 16 }}>
            {!user && (
              <>
                <Button component={Link} to="/" variant="subtle">
                  ← StoryCraft
                </Button>
                <ThemeControl />
              </>
            )}
            {token && (
              <Button
                variant="default"
                onClick={() => {
                  sessionStorage.removeItem('storycraft_appeal_token');
                  setToken('');
                  cache.removeQueries({ queryKey: ['account-decisions'] });
                }}
              >
                Đổi tài khoản
              </Button>
            )}
          </div>
        )}
        <AdminHeader
          title="Quyết định & khiếu nại"
          description="Xem lý do xử lý và gửi đề nghị xem xét lại. Tài khoản bị khóa vẫn có thể truy cập trang này."
        />
        {!token ? (
          <AdminPanel>
            <form
              className="admin-form-stack"
              onSubmit={(e) => {
                e.preventDefault();
                login.mutate();
              }}
            >
              <TextInput
                label="Email hoặc tên đăng nhập"
                value={identifier}
                required
                onChange={(e) => setIdentifier(e.currentTarget.value)}
              />
              <PasswordInput
                label="Mật khẩu"
                required
                value={password}
                onChange={(e) => setPassword(e.currentTarget.value)}
              />
              <AdminError error={login.error} operation="appeal.verify" />
              <Button type="submit" loading={login.isPending}>
                Đăng nhập để khiếu nại
              </Button>
            </form>
            <p className="admin-muted">
              Phiên này chỉ dùng để xem quyết định và khiếu nại, hết hạn sau 15 phút.
            </p>
            <AppealGoogleVerify
              onSession={(sessionToken) => {
                sessionStorage.setItem('storycraft_appeal_token', sessionToken);
                setToken(sessionToken);
              }}
            />
          </AdminPanel>
        ) : (
          <>
            {query.isLoading && <LoadingState label="Đang tải quyết định..." />}
            {query.isError && (
              <ErrorState error={query.error} onRetry={() => void query.refetch()} />
            )}
            {appeal.isSuccess && (
              <Alert color="green" role="status" mb="md">
                Đã gửi khiếu nại để Admin xem xét.
              </Alert>
            )}
            {query.data && !query.data.length && (
              <EmptyState description="Bạn chưa có quyết định quản trị." />
            )}
            {query.data?.map((item) => (
              <FeedbackReveal key={item.audit_id}>
                <AdminPanel>
                  <div className="admin-page-header">
                    <h2>
                      {labels[item.action] || item.action} ·{' '}
                      {labels[item.target_type] || item.target_type}
                    </h2>
                    <Status
                      value={item.active ? (item.action === 'WARN' ? 'PENDING' : 'LOCKED') : 'ACTIVE'}
                      label={item.active ? 'Còn hiệu lực' : 'Đã thu hồi'}
                    />
                  </div>
                  <p className="admin-muted"><time dateTime={item.created_at} title={dateTime(item.created_at)}>{formatDateTime(item.created_at, 'relative')}</time></p>
                  <p className="admin-prose">{item.reason}</p>
                  <AdminId value={item.target_id} label="mã đối tượng" />
                  {item.appeal_id ? (
                    <>
                      <p>
                        Khiếu nại: <Status value={item.appeal_status || 'OPEN'} />
                      </p>
                      <p className="admin-prose">{item.message}</p>
                      {item.resolution && <p>Kết quả: {item.resolution}</p>}
                    </>
                  ) : (
                    item.active && (
                      <Button
                        mt="md"
                        variant="default"
                        onClick={() => {
                          appeal.reset();
                          setMessage('');
                          setSelected(item);
                        }}
                      >
                        Gửi khiếu nại
                      </Button>
                    )
                  )}
                </AdminPanel>
              </FeedbackReveal>
            ))}
          </>
        )}
        <AdminConfirm
          opened={!!selected}
          title="Gửi khiếu nại"
          confirmLabel="Gửi để xem xét"
          disabled={message.trim().length < 10}
          pending={appeal.isPending}
          error={appeal.error}
          onClose={() => setSelected(null)}
          onConfirm={() => {
            if (message.trim().length >= 10) appeal.mutate();
          }}
        >
          <p>{selected?.reason}</p>
          <Textarea
            label="Nội dung khiếu nại"
            description="Tối thiểu 10 ký tự. Trình bày lý do và bằng chứng liên quan."
            error={messageError}
            minRows={5}
            minLength={10}
            maxLength={4000}
            value={message}
            onChange={(e) => setMessage(e.currentTarget.value)}
          />
        </AdminConfirm>
      </div>
    </AuthorTheme>
  );
}
