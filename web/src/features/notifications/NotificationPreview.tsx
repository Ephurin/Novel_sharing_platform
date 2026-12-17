import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Popover } from '@animate-ui/react/primitives/radix-ui/popover';
import { AnimatedChoiceGroup } from '../../shared/components/AnimatedChoiceGroup';
import { ErrorState } from '../../shared/components/PageStates';
import { useToast } from '../../shared/components/ToastProvider';
import { formatDateTime } from '../../shared/lib/format-vi';
import { navigationHref } from '../../shared/routes';
import { hasReaderCapability } from '../auth/auth-types';
import { useAuthStore } from '../auth/useAuthStore';
import { groupNotifications, notificationHref, notificationIconName } from './notification-api';
import { useMarkNotificationRead, useNotifications } from './useNotifications';
import './notification-preview.css';

export function NotificationPreview() {
  const reader = useAuthStore(state => hasReaderCapability(state.user));
  const [filter, setFilter] = useState<'ALL' | 'UNREAD'>('ALL');
  const query = useNotifications(filter);
  const mark = useMarkNotificationRead();
  const { showToast } = useToast();
  const markOnNavigate = useMarkNotificationRead(() => {
    showToast('Không thể đánh dấu thông báo là đã đọc. Vui lòng thử lại.', 'error');
  });
  const groups = groupNotifications(query.data?.data ?? []);

  return (
    <>
      <header>
        <h2 className="text-card-title">Thông báo</h2>
        <Popover.Close asChild>
          <Link className="text-button" to={navigationHref('/notifications')}>Xem tất cả</Link>
        </Popover.Close>
      </header>
      <AnimatedChoiceGroup
        label="Lọc thông báo"
        value={filter}
        options={[{ value: 'ALL', label: 'Tất cả' }, { value: 'UNREAD', label: 'Chưa đọc' }]}
        onChange={setFilter}
      />
      <div className="sc-notification-list" key={filter} aria-busy={query.isFetching}>
        {query.isPending && <p role="status">Đang tải thông báo…</p>}
        {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
        {mark.isError && <ErrorState title="Chưa đánh dấu được thông báo đã đọc" error={mark.error} />}
        {query.isSuccess && groups.length === 0 && (
          <p role="status">{filter === 'UNREAD' ? 'Không có thông báo chưa đọc.' : 'Chưa có thông báo.'}</p>
        )}
        {groups.map(group => {
          const item = group.lead;
          const unread = item.status === 'UNREAD';
          const href = notificationHref(item, reader);
          const content = (
            <>
              <span className="material-symbols-outlined" aria-hidden="true">{notificationIconName(item.type)}</span>
              <span className="sc-notification-copy">
                <strong>{item.title}</strong>
                {group.content && <span>{group.content}</span>}
                <time className="text-meta" dateTime={item.createdAt} title={formatDateTime(item.createdAt)}>
                  {formatDateTime(item.createdAt, 'relative')}
                </time>
              </span>
              {unread && <span className="sc-notification-dot"><span className="sr-only">Chưa đọc</span></span>}
            </>
          );
          const className = unread ? 'sc-notification-row is-unread' : 'sc-notification-row';
          if (href) return (
            <Popover.Close key={item.notificationId} asChild>
              <Link className={className} to={href} onClick={() => { if (unread) markOnNavigate.mutate(group); }}>
                {content}
              </Link>
            </Popover.Close>
          );
          if (!unread) return <div key={item.notificationId} className={className}>{content}</div>;
          return (
            <button key={item.notificationId} type="button" className={className} title="Đánh dấu đã đọc"
              disabled={mark.isPending && mark.variables.lead.notificationId === item.notificationId}
              onClick={() => mark.mutate(group)}>
              <span className="sr-only">Đánh dấu đã đọc</span>
              {content}
            </button>
          );
        })}
      </div>
    </>
  );
}
