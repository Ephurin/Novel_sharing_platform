import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuthStore } from '../auth/useAuthStore';
import { listNotifications, markNotificationRead, type NotificationGroup } from './notification-api';

export function useNotifications(filter: 'ALL' | 'UNREAD' | 'READ', page = 1) {
  const userId = useAuthStore(state => state.user?.userId);
  return useQuery({
    queryKey: ['notifications', userId, filter, page],
    queryFn: () => listNotifications(filter === 'ALL' ? undefined : filter, page),
    enabled: Boolean(userId),
    refetchInterval: 15000
  });
}

export function useMarkNotificationRead(onError?: () => void) {
  const cache = useQueryClient();
  return useMutation({
    mutationFn: async (group: NotificationGroup) => {
      for (const notice of group.items) {
        if (notice.status === 'UNREAD') await markNotificationRead(notice.notificationId);
      }
    },
    onError,
    onSettled: () => cache.invalidateQueries({ queryKey: ['notifications'] })
  });
}
