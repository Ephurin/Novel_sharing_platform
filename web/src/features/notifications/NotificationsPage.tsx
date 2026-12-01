import { formatDateTime } from '../../shared/lib/format-vi';
import { hasReaderCapability } from '../auth/auth-types';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Badge, Box, Button, Group, Pagination, Paper, SegmentedControl, Stack, Text, Title } from '@mantine/core';
import {
  getUnreadNotificationCount,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  notificationHref,
  notificationTypeLabel,
  groupNotifications,
  type AppNotification
} from './notification-api';
import { useAuthStore } from '../auth/useAuthStore';
import { ResultsSurface } from '../../shared/components/AuthorAdminMotion';
import { EmptyState, ErrorState, LoadingState } from '../../shared/components/PageStates';

export function NotificationsPage() {
  const user = useAuthStore((state) => state.user);
  const reader = hasReaderCapability(user?.role);
  const cache = useQueryClient();
  const [filter, setFilter] = useState<'ALL' | 'UNREAD' | 'READ'>('ALL');
  const [page, setPage] = useState(1);

  const query = useQuery({
    queryKey: ['notifications', filter, page],
    queryFn: () => listNotifications(filter === 'ALL' ? undefined : filter, page),
    refetchInterval: 15000
  });
  const unreadCountQuery = useQuery({
    queryKey: ['notifications', 'unread-count', user?.userId],
    queryFn: getUnreadNotificationCount,
    enabled: Boolean(user?.userId),
    refetchInterval: 15000
  });

  const mark = useMutation({
    // A grouped card marks every notice it stands for.
    mutationFn: async (item: AppNotification & { grouped?: AppNotification[] }) => {
      for (const notice of item.grouped ?? [item]) {
        if (notice.status === 'UNREAD') await markNotificationRead(notice.notificationId);
      }
    },
    onSettled: () => cache.invalidateQueries({ queryKey: ['notifications'] })
  });
  const markAll = useMutation({
    mutationFn: () => markAllNotificationsRead(query.data?.data ?? []),
    onSettled: () => cache.invalidateQueries({ queryKey: ['notifications'] })
  });

  const hasUnread =
    (query.data?.data ?? []).some((item) => item.status === 'UNREAD') ||
    (typeof unreadCountQuery.data === 'number' && unreadCountQuery.data > 0);

  return (
    <Box maw="var(--sc-content-width)" mx="auto" w="100%">
      <Group justify="space-between" wrap="wrap" gap="sm" mb="lg">
        <Title order={1}>Thông báo</Title>
        <Group wrap="wrap" gap="sm">
          {hasUnread && (
            <Button
              variant="default"
              size="sm"
              loading={markAll.isPending}
              onClick={() => markAll.mutate()}
            >
              Đánh dấu tất cả đã đọc
            </Button>
          )}
          <SegmentedControl
            value={filter}
            data={[
              { value: 'ALL', label: 'Tất cả' },
              { value: 'UNREAD', label: 'Chưa đọc' },
              { value: 'READ', label: 'Đã đọc' }
            ]}
            onChange={(value) => {
              setFilter(value as typeof filter);
              setPage(1);
            }}
          />
        </Group>
      </Group>

      <Stack>
        {query.isPending && <LoadingState label="Đang tải thông báo…" />}
        {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
        {mark.isError && <ErrorState error={mark.error} />}
        {markAll.isError && <ErrorState title="Chưa đánh dấu được tất cả thông báo" error={markAll.error} />}
        {markAll.data && markAll.data.failed > 0 && <Text c="red" role="alert">Chưa đánh dấu đã đọc {markAll.data.failed}/{markAll.data.total} thông báo.</Text>}
        {query.data?.data.length === 0 && <EmptyState description="Chưa có thông báo." />}

        <ResultsSurface identity={`${filter}-${page}`} busy={query.isFetching}>
          <Stack gap="sm">
            {groupNotifications(query.data?.data ?? []).map((group) => {
              const item = { ...group.lead, grouped: group.items };
              const href = notificationHref(item, reader);
              const isMarkingThis = mark.isPending && mark.variables?.notificationId === item.notificationId;
              return (
                <Paper
                  key={item.notificationId}
                  p="md"
                  withBorder
                  data-testid={`notification-card-${item.notificationId}`}
                >
                  <Stack gap="xs">
                    <Group justify="space-between" wrap="wrap" gap="xs">
                      <Text fw={600}>{item.title}</Text>
                      {item.status === 'UNREAD' && <Badge variant="light">Mới</Badge>}
                    </Group>
                    <Badge
                      size="sm"
                      variant="outline"
                      w="fit-content"
                      data-testid={`notification-type-${item.type}`}
                    >
                      {notificationTypeLabel(item.type)}
                    </Badge>
                    <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
                      {group.content}
                    </Text>
                    <Text size="xs" c="dimmed">
                      <time dateTime={item.createdAt} title={formatDateTime(item.createdAt)}>{formatDateTime(item.createdAt, 'relative')}</time>
                    </Text>
                    <Group wrap="wrap" gap="xs">
                      {href && (
                        <Button
                          component={Link}
                          to={href}
                          variant="light"
                          size="xs"
                          onClick={() => {
                            if (item.status === 'UNREAD') mark.mutate(item);
                          }}
                        >
                          Xem nội dung
                        </Button>
                      )}
                      {item.status === 'UNREAD' && (
                        <Button
                          variant="subtle"
                          size="xs"
                          loading={isMarkingThis}
                          disabled={markAll.isPending}
                          onClick={() => mark.mutate(item)}
                        >
                          Đánh dấu đã đọc
                        </Button>
                      )}
                    </Group>
                  </Stack>
                </Paper>
              );
            })}
          </Stack>
        </ResultsSurface>

        {(query.data?.meta?.totalPages ?? 0) > 1 && (
          <Pagination total={query.data!.meta!.totalPages} value={page} onChange={setPage} />
        )}
      </Stack>
    </Box>
  );
}
