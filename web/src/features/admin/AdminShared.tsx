import { formatNumber } from '../../shared/lib/format-vi';
import { ApiClientError, getApiErrorMessage } from '../../shared/api/api-client';
import type { PropsWithChildren, ReactNode } from 'react';
import { useEffect } from 'react';
import {
  ActionIcon,
  Alert,
  Button,
  CopyButton,
  Group,
  Menu,
  Pagination,
  Textarea,
  VisuallyHidden
} from '@mantine/core';
import { IconDots } from '@tabler/icons-react';
import { AdminIcon } from './AdminShell';
import { AnimatedTooltip } from '../../shared/components/AnimatedTooltip';
import { FeedbackIcon } from '../../shared/components/ActionFeedback';
import { AnimatedModal as Modal } from '../../shared/components/AnimatedModal';

export { formatNumber as number, formatDateTime as dateTime } from '../../shared/lib/format-vi';
export const labels: Record<string, string> = {
  ADMIN: 'Quản trị viên',
  AUTHOR: 'Tác giả',
  READER: 'Độc giả',
  MODERATOR: 'Điều hành viên',
  WARN: 'Cảnh báo',
  HIDE: 'Ẩn nội dung',
  LOCK: 'Khóa tài khoản',
  DISMISS: 'Bác báo cáo',
  OPEN: 'Chờ xem xét',
  ACCEPTED: 'Đã chấp nhận',
  ACTIVE: 'Hoạt động',
  LOCKED: 'Đã khóa',
  DELETED: 'Đã xóa',
  DRAFT: 'Bản nháp',
  PENDING_MODERATION: 'Chờ kiểm duyệt',
  PUBLISHED: 'Đã xuất bản',
  REJECTED: 'Đã từ chối',
  APPROVED: 'Đã duyệt',
  PENDING: 'Chờ xử lý',
  REVISION_REQUIRED: 'Cần chỉnh sửa',
  ONGOING: 'Đang ra',
  COMPLETED: 'Hoàn thành',
  HIATUS: 'Tạm ngưng',
  NOVEL: 'Truyện',
  CHAPTER: 'Chương',
  COMMENT: 'Bình luận',
  DISCUSSION: 'Chủ đề thảo luận',
  DISCUSSION_COMMENT: 'Bình luận thảo luận',
  VISIBLE: 'Công khai',
  HIDDEN: 'Đã ẩn',
  USER: 'Người dùng',
  APPEAL: 'Khiếu nại',
  WITHDRAW: 'Yêu cầu rút xu',
  ADMIN_JOB: 'Tác vụ nền',
  genres: 'Thể loại',
  tags: 'Thẻ',
  GENRE: 'Thể loại',
  TAG: 'Thẻ',
  KEYWORD_FILTER: 'Từ khóa',
  PUBLICATION_REQUEST: 'Yêu cầu xuất bản',
  USER_REPORT: 'Báo cáo người dùng',
  SUCCESS: 'Thành công',
  FAILED: 'Đã từ chối',
  ARCHIVED: 'Lưu trữ',
  USER_LOCK: 'Khóa tài khoản',
  USER_UNLOCKED: 'Mở khóa tài khoản',
  USER_WARN: 'Cảnh báo người dùng',
  USER_ACCESS_CHANGED: 'Đổi vai trò & quyền',
  NOVEL_HIDE: 'Gỡ truyện',
  NOVEL_WARN: 'Cảnh báo truyện',
  NOVEL_RESTORED: 'Khôi phục truyện',
  CHAPTER_HIDE: 'Ẩn chương',
  CHAPTER_WARN: 'Cảnh báo chương',
  COMMENT_HIDE: 'Ẩn bình luận',
  COMMENT_WARN: 'Cảnh báo bình luận',
  SANCTION_RESTORED: 'Thu hồi chế tài',
  PUBLICATION_APPROVED: 'Duyệt xuất bản',
  PUBLICATION_REJECTED: 'Từ chối xuất bản',
  PUBLICATION_REVISION_REQUIRED: 'Yêu cầu chỉnh sửa',
  REPORT_ACCEPTED: 'Chấp nhận báo cáo',
  REPORT_DISMISSED: 'Từ chối báo cáo',
  ESCALATION_PROPOSED: 'Đề nghị chuyển cấp',
  ESCALATION_EXECUTED: 'Thực hiện chuyển cấp',
  ESCALATION_DISMISSED: 'Bác chuyển cấp',
  ESCALATION_APPROVED: 'Chấp nhận chuyển cấp',
  ESCALATION_REJECTED: 'Bác chuyển cấp',
  EXECUTED: 'Đã thực hiện',
  DISMISSED: 'Đã bác đề nghị',
  APPEAL_ACCEPTED: 'Chấp nhận khiếu nại',
  APPEAL_REJECTED: 'Bác khiếu nại',
  WITHDRAW_APPROVED: 'Duyệt rút xu',
  WITHDRAW_REJECTED: 'Từ chối rút xu',
  WITHDRAW_RECONCILED: 'Cập nhật đối soát',
  TAXONOMY_CREATED: 'Thêm danh mục',
  TAXONOMY_UPDATED: 'Sửa danh mục',
  TAXONOMY_MERGED: 'Gộp danh mục',
  TAXONOMY_DELETED: 'Xóa danh mục',
  ADMIN_JOB_RETRIED: 'Thử lại tác vụ lỗi',
  NOTIFY: 'Gửi thông báo',
  NOVEL_DRAFT_SYNC: 'Đồng bộ bản nháp truyện',
  COMMENT_SYNC: 'Đồng bộ bình luận'
};
export const options = (values: string[], all = 'Tất cả') => [
  { value: '', label: all },
  ...values.map((value) => ({ value, label: labels[value] || value }))
];
export function Status({ value, label }: { value: string; label?: string }) {
  return (
    <span className={`admin-status status-${value.toLowerCase()}`}>
      {label || labels[value] || value}
    </span>
  );
}
export function AdminId({
  value,
  label,
  compact = true
}: {
  value: string;
  label: string;
  compact?: boolean;
}) {
  const abbreviated =
    compact && /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(value)
      ? `${value.slice(0, 8)}…${value.slice(-4)}`
      : value;
  return (
    <span className={`admin-id-value ${compact ? 'is-compact' : ''}`}>
      <span title={value}>{abbreviated}</span>
      <CopyButton value={value}>
        {({ copied, copy }) => (
          <>
            <AnimatedTooltip label={copied ? 'Đã sao chép' : value}>
              <ActionIcon variant="subtle" size={28} onClick={copy} aria-label={`Sao chép ${label}`}>
                <FeedbackIcon icon={copied ? 'check' : 'content_copy'} />
              </ActionIcon>
            </AnimatedTooltip>
            <VisuallyHidden role="status">{copied ? 'Đã sao chép' : ''}</VisuallyHidden>
          </>
        )}
      </CopyButton>
    </span>
  );
}
export function AdminHeader({
  title,
  description,
  children,
  refresh
}: {
  title: string;
  description?: string;
  children?: ReactNode;
  refresh?: () => void;
}) {
  return (
    <div className="admin-page-header">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      <Group gap="sm">
        {children}
        {refresh && (
          <Button variant="default" leftSection={<AdminIcon name="refresh" />} onClick={refresh}>
            Làm mới dữ liệu
          </Button>
        )}
      </Group>
    </div>
  );
}
export function AdminPanel({
  children,
  className = ''
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={`admin-panel ${className}`}>{children}</section>;
}

export function AdminRowMenu({ label, disabled, children }: PropsWithChildren<{ label: string; disabled?: boolean }>) {
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <ActionIcon variant="subtle" color="gray" size={30} disabled={disabled} aria-label={label} title={label}>
          <IconDots size={18} />
        </ActionIcon>
      </Menu.Target>
      <Menu.Dropdown>{children}</Menu.Dropdown>
    </Menu>
  );
}
export type PageMeta = {
  page: number;
  limit: number;
  totalItems: number;
  totalPages: number;
};
export function AdminPagination({
  meta,
  onChange
}: {
  meta?: PageMeta;
  onChange: (page: number) => void;
}) {
  useEffect(() => {
    if (meta && meta.page > Math.max(1, meta.totalPages)) onChange(Math.max(1, meta.totalPages));
  }, [meta?.page, meta?.totalPages, onChange]);
  if (!meta || !meta.totalItems) return null;
  return (
    <div className="admin-pagination">
      <span>
        Hiển thị {formatNumber(Math.min((meta.page - 1) * meta.limit + 1, meta.totalItems))} –{' '}
        {formatNumber(Math.min(meta.page * meta.limit, meta.totalItems))} của {formatNumber(meta.totalItems)}{' '}
        mục
      </span>
      <Pagination
        total={Math.max(1, meta.totalPages)}
        value={meta.page}
        onChange={onChange}
        size="sm"
        aria-label="Phân trang"
      />
    </div>
  );
}
export function AdminError({ error, operation = 'admin.action' }: { error: unknown; operation?: string }) {
  if (!error) return null;
  const message = getApiErrorMessage(error, {
    operation,
    fallback: 'Chưa thể thực hiện thao tác. Vui lòng thử lại.'
  });
  return message ? (
    <Alert color="red" role="alert">
      {message}
    </Alert>
  ) : null;
}
export function AdminConfirm({
  opened,
  title,
  children,
  reason,
  setReason,
  reasonMaxLength = 1000,
  required = false,
  destructive = false,
  confirmLabel,
  pending,
  disabled = false,
  error,
  onClose,
  onConfirm
}: {
  opened: boolean;
  title: string;
  children: ReactNode;
  reason?: string;
  setReason?: (value: string) => void;
  reasonMaxLength?: number;
  required?: boolean;
  destructive?: boolean;
  confirmLabel: string;
  pending?: boolean;
  disabled?: boolean;
  error?: unknown;
  onClose: () => void;
  onConfirm: () => void;
}) {
  const reasonError = setReason && error instanceof ApiClientError && ['ADMIN_003', 'ADMIN_REASON'].includes(error.code)
    ? 'Vui lòng nhập lý do.' : undefined;
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={title}
      centered
      closeOnClickOutside={!pending}
      closeOnEscape={!pending}
      withCloseButton={!pending}
    >
      <div className="admin-confirm">
        <div>{children}</div>
        {setReason && (
          <Textarea
            label="Lý do xử lý"
            required={required}
            error={reasonError}
            value={reason}
            onChange={(event) => setReason(event.currentTarget.value)}
            maxLength={reasonMaxLength}
            minRows={3}
          />
        )}
        {!reasonError && <AdminError error={error} />}
        <Group justify="flex-end">
          <Button variant="default" disabled={pending} onClick={onClose}>
            Hủy bỏ
          </Button>
          <Button
            color={destructive ? 'red' : undefined}
            className={destructive ? 'admin-danger' : undefined}
            loading={pending}
            disabled={disabled || pending || (required && !reason?.trim())}
            onClick={onConfirm}
          >
            {confirmLabel}
          </Button>
        </Group>
      </div>
    </Modal>
  );
}
