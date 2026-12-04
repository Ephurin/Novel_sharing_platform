import { formatDateTime } from '../../shared/lib/format-vi';
import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Alert, Button, Group, Stack, Text, TextInput } from '@mantine/core';
import { AnimatedModal as Modal } from '../../shared/components/AnimatedModal';
import { apiClient, ApiClientError, getApiErrorMessage } from '../../shared/api/api-client';
import { getChapter } from '../novels/novel-api';
import { ErrorState, LoadingState } from '../../shared/components/PageStates';
import { FeedbackIcon, FeedbackReveal } from '../../shared/components/ActionFeedback';

export function ChapterSchedule({ chapterId, novelId, onClose }: { chapterId: string; novelId: string; onClose: () => void }) {
  const cache = useQueryClient();
  const [date, setDate] = useState(() => {
    const next = new Date(Date.now() + 3600000);
    return new Date(next.getTime() - next.getTimezoneOffset() * 60000).toISOString().slice(0,16);
  });
  const chapter = useQuery({ queryKey: ['schedule-draft', chapterId], queryFn: () => getChapter(chapterId), refetchOnMount: 'always' });
  const save = useMutation({
    mutationFn: async (cancel: boolean) => {
      if (cancel) return apiClient.delete(`/chapters/${chapterId}/schedule`);
      const scheduledAt = new Date(date);
      if (!Number.isFinite(scheduledAt.getTime()) || scheduledAt.getTime() <= Date.now()) throw new Error('Chọn thời gian trong tương lai');
      return apiClient.post(`/chapters/${chapterId}/schedule`, { scheduledAt: scheduledAt.toISOString(), expectedVersion: chapter.data?.draft?.version ?? 0 });
    },
    onSuccess: async () => {
      await Promise.all([
        cache.invalidateQueries({ queryKey: ['chapters', novelId] }),
        cache.invalidateQueries({ queryKey: ['author','chapters',novelId] }),
        cache.invalidateQueries({ queryKey: ['author','chapter',chapterId] }),
        cache.invalidateQueries({ queryKey: ['schedule-draft',chapterId] })
      ]);
      onClose();
    }
  });
  const current = chapter.data?.publicationSchedule;
  const previewDate = new Date(date);
  const previewTime = Number.isFinite(previewDate.getTime()) ? formatDateTime(previewDate) : null;
  const futureDate = previewDate.getTime() > Date.now();
  const rejectedDate = save.variables === false && save.error instanceof ApiClientError && save.error.code === 'SCHEDULE_DATE';
  const invalidDate = Boolean(date && !futureDate) || rejectedDate;
  const scheduleError = save.isError && !rejectedDate ? getApiErrorMessage(save.error, {
    operation: 'chapter.schedule',
    fallback: save.variables ? 'Chưa hủy được lịch đăng. Hãy kiểm tra trạng thái chương.' : 'Chưa đặt được lịch đăng. Hãy kiểm tra bản nháp và thử lại.'
  }) : null;
  return <Modal opened onClose={() => !save.isPending && onClose()} title="Lên lịch xuất bản chương">
    <Stack>
      {chapter.isPending && <LoadingState label="Đang tải bản nháp…" />}
      {chapter.isError && <ErrorState error={chapter.error} onRetry={() => void chapter.refetch()} />}
      {chapter.data && <>
        <Text fw={600}>{chapter.data.draft?.title ?? chapter.data.title}</Text>
        {current?.status === 'PENDING' && <Text size="sm">Lịch hiện tại: {formatDateTime(current.scheduledAt)}</Text>}
        <TextInput type="datetime-local" label="Ngày giờ gửi duyệt" value={date} disabled={save.isPending} onChange={event => {
          setDate(event.currentTarget.value);
          if (save.variables === false) save.reset();
        }} required
          error={invalidDate ? 'Hãy chọn thời gian trong tương lai.' : undefined}
          description={`Múi giờ: ${Intl.DateTimeFormat().resolvedOptions().timeZone}. Sửa bản nháp sẽ hủy lịch cũ.`} />
        {previewTime && futureDate && <FeedbackReveal key={date}><Text size="sm" c="dimmed" role="status"><FeedbackIcon icon="event_available" /> Dự kiến: {previewTime} (Asia/Bangkok)</Text></FeedbackReveal>}
        <Text size="sm" c="dimmed">Tác phẩm cần được xuất bản trước. Đến giờ đã chọn, chương sẽ được gửi cho admin và chỉ đăng sau khi được duyệt.</Text>
        {scheduleError && <Alert color="red" role="alert">{scheduleError}</Alert>}
        <Group justify="flex-end">
          {current?.status === 'PENDING' && <Button variant="subtle" color="red" disabled={save.isPending} onClick={() => save.mutate(true)}>Hủy lịch</Button>}
          <Button loading={save.isPending} disabled={!date || !futureDate || chapter.isFetching || !['DRAFT','REJECTED'].includes(chapter.data.status)} onClick={() => save.mutate(false)}>Lưu lịch đăng</Button>
        </Group>
      </>}
    </Stack>
  </Modal>;
}
