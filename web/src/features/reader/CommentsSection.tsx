import { navigationHref, profileHref, chapterHref, novelHref } from '../../shared/routes';
import { formatDateTime } from '../../shared/lib/format-vi';
import { hasReaderCapability } from '../auth/auth-types';
import { Alert, Avatar, Badge, Button, Group, Pagination, Paper, Stack, Text, Title } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { useAuthStore } from '../auth/useAuthStore';
import { getApiErrorMessage } from '../../shared/api/api-client';
import { EmptyState, ErrorState, LoadingState } from '../../shared/components/PageStates';
import { ManuscriptContent } from '../../shared/components/ManuscriptContent';
import { useStoryCraftAutoAnimate } from '../../shared/hooks/useStoryCraftAutoAnimate';
import { createTargetComment, listTargetComments, listCommentReplies, locateComment, reactToComment, replyToComment, type CommentTarget } from './comments-api';
import type { CommentInput, ReaderComment } from './reader-api';
import { CommentComposer, CommentIcon, emptyComment } from './CommentComposer';
import { useCommentManagement } from './CommentManagement';
import { GiphyMedia } from './CommentGifPicker';
import './comments.css';

function requireSameAccount(account: string) {
  if (useAuthStore.getState().user?.userId !== account) throw new Error('Phiên đăng nhập đã thay đổi.');
}

export function CommentsSection({ kind, id, authorFeedback }: CommentTarget & { authorFeedback?: ReactNode }) {
  const user = useAuthStore(state => state.user);
  const navigation = useLocation();
  const selectedCommentId = new URLSearchParams(navigation.search).has('threadId') ? null : new URLSearchParams(navigation.search).get('commentId');
  const section = useRef<HTMLDivElement>(null);
  const position = useQuery({ queryKey: ['comment-location', kind, id, selectedCommentId, user?.userId ?? 'guest'],
    queryFn: () => locateComment({ kind, id }, selectedCommentId!), enabled: Boolean(id && selectedCommentId), retry: false });
  const refresh = useRefreshComments();
  const [page, setPage] = useState(1);
  const [draft, setDraft] = useState<CommentInput>(emptyComment);
  const [notice, setNotice] = useState('');
  const scope = `${kind}:${id}:${user?.userId ?? 'guest'}`;
  const latestScope = useRef(scope);
  latestScope.current = scope;
  const query = useQuery({ queryKey: ['comments', kind, id, user?.userId ?? 'guest', page],
    queryFn: () => listTargetComments({ kind, id }, page), enabled: Boolean(id) });
  useEffect(() => { setPage(1); setDraft(emptyComment); setNotice(''); create.reset(); }, [scope]);
  useEffect(() => { if (selectedCommentId && position.data) setPage(position.data.page); }, [selectedCommentId, position.data, navigation.key]);
  useEffect(() => {
    if (navigation.hash !== '#reader-comments' || (selectedCommentId && !position.isError)) return;
    const frame = requestAnimationFrame(() => section.current?.scrollIntoView({ block: 'start', behavior: 'instant' }));
    return () => cancelAnimationFrame(frame);
  }, [navigation.key, navigation.hash, selectedCommentId, position.isError, query.isPending]);
  useEffect(() => { if (query.data) setPage(current => Math.min(current, Math.max(1, query.data.totalPages))); }, [query.data?.totalPages]);
  const create = useMutation({
    mutationFn: ({ target, draft, account }: { target: CommentTarget; draft: CommentInput; account: string; scope: string }) => {
      requireSameAccount(account);
      return createTargetComment(target, draft);
    },
    onSuccess: async (result, variables) => {
      if (latestScope.current === variables.scope) {
        setDraft(emptyComment); setPage(1);
        setNotice(result.status === 'APPROVED' ? 'Đã gửi bình luận.' : 'Bình luận đang chờ kiểm duyệt. Chỉ bạn thấy nội dung này.');
      }
      await refresh();
    }
  });
  const canComment = user?.status === 'ACTIVE';
  const createError = create.isError ? getApiErrorMessage(create.error, {
    operation: 'reader.comment.send', fallback: 'Chưa gửi được bình luận. Vui lòng thử lại.'
  }) : null;
  const commentsRef = useStoryCraftAutoAnimate<HTMLDivElement>();
  return <Paper ref={section} withBorder p="md" mt="lg" className="sc-comments" component="section" aria-label={kind === 'novel' ? 'Bình luận tác phẩm' : 'Bình luận chương'}>
    <Group justify="space-between" mb="md">
      <Title order={3}>{kind === 'novel' ? 'Bình luận tác phẩm' : 'Bình luận chương'}</Title>
      {query.data && <Text c="dimmed" size="sm">{query.data.totalItems.toLocaleString('vi-VN')} bình luận</Text>}
    </Group>
    <Stack ref={commentsRef} gap="md">
      {canComment ? <CommentComposer key={scope} value={draft} onChange={setDraft} label="Bình luận của bạn" submitLabel="Gửi bình luận" pending={create.isPending}
        onSubmit={draft => create.mutate({ target: { kind, id }, draft, account: user.userId, scope })} />
        : <Text size="sm" c="dimmed">{!user ? <><Link to={navigationHref("/login")}>Đăng nhập</Link> để bình luận.</> : 'Tài khoản đang hoạt động mới được bình luận.'}</Text>}
      {notice && <Text role="status" size="sm">{notice}</Text>}
      {createError && <Alert color="red" role="alert">{createError}</Alert>}
      {authorFeedback}
      {selectedCommentId && position.isError && <Alert color="orange" role="status">Không mở được bình luận này.</Alert>}
      {query.isPending && <LoadingState label="Đang tải bình luận…" />}
      {query.isError && <ErrorState title="Không tải được bình luận" error={query.error} onRetry={() => void query.refetch()} />}
      {query.data?.totalItems === 0 && <EmptyState title="Chưa có bình luận" description="Các bình luận đã duyệt sẽ xuất hiện tại đây." />}
      {query.data?.items.map(comment => <CommentThread key={`${user?.userId ?? 'guest'}:${comment.commentId}`} comment={comment} onChanged={refresh}
        focus={selectedCommentId && position.data?.rootCommentId === comment.commentId ? { commentId: selectedCommentId, replyPage: position.data.replyPage, key: navigation.key } : undefined} />)}
      {query.data && query.data.totalPages > 1 && <Group justify="center"><Pagination total={query.data.totalPages} value={page} onChange={setPage} siblings={0} boundaries={1} getItemProps={item => ({ 'aria-label': `Trang bình luận ${item}` })} /></Group>}
    </Stack>
  </Paper>;
}

type CommentFocus = { commentId: string; replyPage: number; key: string };

function CommentItem({ comment, onChanged, onReply, showContext = true, forceSpoiler = false, focus }: {
  comment: ReaderComment; onChanged: () => Promise<unknown>; onReply?: () => void; showContext?: boolean; forceSpoiler?: boolean;
  focus?: CommentFocus;
}) {
  const article = useRef<HTMLDivElement>(null);
  const focused = focus?.commentId === comment.commentId;
  useEffect(() => {
    if (!focused) return;
    const frame = requestAnimationFrame(() => {
      article.current?.scrollIntoView({ block: 'center', behavior: 'instant' });
      article.current?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [focused, focus?.key]);
  const user = useAuthStore(state => state.user);
  const own = user?.userId === comment.userId;
  const reduceMotion = useMediaQuery('(prefers-reduced-motion: reduce)', false, { getInitialValueInEffect: false });
  const management = useCommentManagement(comment, onChanged);
  const [revealed, setRevealed] = useState(false);
  const [playGif, setPlayGif] = useState(false);
  const [reaction, setReaction] = useState<Pick<ReaderComment, 'likesCount' | 'dislikesCount' | 'myReaction'> | null>(null);
  useEffect(() => { setRevealed(false); setPlayGif(false); }, [comment.content, comment.isSpoiler, comment.imageUrl, comment.gifId, forceSpoiler]);
  useEffect(() => setReaction(null), [comment.likesCount, comment.dislikesCount, comment.myReaction]);
  const vote = useMutation({
    scope: { id: `comment-reaction:${user?.userId}:${comment.commentId}` },
    mutationFn: ({ account, value }: { account: string; value: 'LIKE' | 'DISLIKE' | null }) => {
      requireSameAccount(account);
      return reactToComment(comment.commentId, value);
    },
    onSuccess: async result => { setReaction(result); await onChanged(); }
  });
  const voteError = vote.isError ? getApiErrorMessage(vote.error, {
    operation: 'reader.comment.vote', fallback: 'Chưa cập nhật được lượt bình chọn. Vui lòng thử lại.'
  }) : null;
  const active = user?.status === 'ACTIVE';
  const counts = reaction ?? comment;
  const spoiler = Boolean(comment.isSpoiler || forceSpoiler);
  const base = hasReaderCapability(user?.role) ? '/reader' : '/public';
  const source = comment.chapterId ? `Chương ${comment.chapterNumber ?? 'đã xóa'}` : 'Thảo luận chung';
  return <Paper ref={article} component="article" withBorder p="md" tabIndex={focused ? -1 : undefined}
    className={`sc-comment-item${focused ? ' is-focused' : ''}`} data-comment-id={comment.commentId}>
    <Group wrap="nowrap" align="flex-start">
      <Avatar src={comment.avatarUrl} alt={comment.displayName} size={36} radius="xl">{comment.displayName.trim().slice(0, 1) || '?'}</Avatar>
      <Stack gap={2} style={{ minWidth: 0, flex: 1 }}>
        <Text fw={600} style={{ overflowWrap: 'anywhere' }}><Link to={profileHref('member', comment.userId, comment.authorPublicKey)}>{comment.displayName}</Link>{own ? ' (Bạn)' : ''}{comment.isAuthor && <Badge ml="xs" size="xs" variant="light">Tác giả</Badge>}</Text>
        {showContext && <Link className="sc-comment-source" title={comment.chapterTitle ?? undefined}
          to={comment.audience && comment.audience !== 'PUBLIC'
            ? `${comment.chapterId ? chapterHref({ ...comment, chapterId: comment.chapterId }, base) : novelHref(comment, base)}?threadId=${comment.parentCommentId ?? comment.commentId}&commentId=${comment.commentId}`
            : comment.chapterId ? chapterHref({ ...comment, chapterId: comment.chapterId }, base) : `${novelHref(comment, base)}#reader-comments`}>{source}</Link>}
        <Text component="time" dateTime={comment.createdAt} title={formatDateTime(comment.createdAt)} size="xs" c="dimmed">{formatDateTime(comment.createdAt, 'relative')}</Text>
      </Stack>
      {comment.status !== 'APPROVED' && <Badge variant="light" color={comment.status === 'REJECTED' ? 'red' : 'yellow'}>{comment.status === 'REJECTED' ? 'Không được duyệt' : 'Chờ duyệt'}</Badge>}
    </Group>
    {management.action !== 'edit' && <div className="sc-comment-body">
        {spoiler && <button type="button" className="sc-comment-spoiler" aria-expanded={revealed} onClick={() => setRevealed(value => !value)}>
          <CommentIcon name="visibility_off" />{revealed ? 'Ẩn spoiler' : 'Có spoiler · Bấm để xem'}
        </button>}
        {(!spoiler || revealed) && <>
          {comment.replyToDisplayName && <Text component="div" className="sc-comment-mention">@{comment.replyToDisplayName}</Text>}
          <ManuscriptContent content={comment.content} />
          {comment.gifId && <div className="sc-comment-media">
            {(!reduceMotion || playGif) ? <><GiphyMedia id={comment.gifId} />
              {reduceMotion && <button type="button" className="sc-comment-text-action" onClick={() => setPlayGif(false)}>Ẩn GIF</button>}</>
              : <button type="button" className="sc-comment-text-action" onClick={() => setPlayGif(true)}><CommentIcon name="play_arrow" />Xem GIF</button>}
          </div>}
          {comment.imageUrl && <Text size="sm" c="dimmed">GIF cá nhân đang tạm ngưng hiển thị.</Text>}
        </>}
      </div>}
    {!management.action && <div className="sc-comment-actions">
      {comment.status === 'APPROVED' && <>
        {(['LIKE', 'DISLIKE'] as const).map(value => <button key={value} type="button" className="sc-comment-reaction" aria-label={value === 'LIKE' ? 'Thích bình luận' : 'Không thích bình luận'}
          aria-pressed={counts.myReaction === value} aria-description={`${(value === 'LIKE' ? counts.likesCount : counts.dislikesCount) ?? 0} lượt`}
          disabled={!active || vote.isPending} onClick={() => {
            if (user) vote.mutate({ account: user.userId, value: counts.myReaction === value ? null : value });
          }}>
          <CommentIcon name={value === 'LIKE' ? 'thumb_up' : 'thumb_down'} /><span>{(value === 'LIKE' ? counts.likesCount : counts.dislikesCount) ?? 0}</span>
        </button>)}
      </>}
      {active && <>
        {comment.canReply && onReply && <button type="button" className="sc-comment-text-action" onClick={onReply}><CommentIcon name="reply" />Trả lời</button>}
        {management.canEdit && <button type="button" className="sc-comment-text-action" onClick={() => management.open('edit')}>Sửa</button>}
        {management.canDelete && <button type="button" className="sc-comment-text-action is-danger" onClick={() => management.open('delete')}>Xóa</button>}
        {management.canReport && <button type="button" className="sc-comment-text-action" disabled={management.reported} onClick={() => management.open('report')}>Báo cáo</button>}
      </>}
    </div>}
    {management.form}
    {management.feedback}
    {voteError && <Alert mt="sm" color="red" role="alert">{voteError}</Alert>}
  </Paper>;
}

export function useRefreshComments() {
  const client = useQueryClient();
  return () => Promise.all([
    client.invalidateQueries({ queryKey: ['comments'] }),
    client.invalidateQueries({ queryKey: ['author-comments'] }),
    client.invalidateQueries({ queryKey: ['comment-replies'] })
  ]);
}

export function CommentThread({ comment, onChanged, showContext = true, focus }: { comment: ReaderComment; onChanged: () => Promise<unknown>; showContext?: boolean; focus?: CommentFocus }) {
  const user = useAuthStore(state => state.user);
  const [open, setOpen] = useState(false);
  const [replyTarget, setReplyTarget] = useState<ReaderComment | null>(null);
  const [page, setPage] = useState(1);
  const [draft, setDraft] = useState<CommentInput>(emptyComment);
  const [notice, setNotice] = useState('');
  const replies = useQuery({ queryKey: ['comment-replies', comment.commentId, user?.userId ?? 'guest', comment.audience ?? 'PUBLIC', page], queryFn: () => listCommentReplies(comment.commentId, page), enabled: open, gcTime: 0, retry: false, refetchOnWindowFocus: 'always' });
  useEffect(() => { if (replies.data) setPage(current => Math.min(current, Math.max(1, replies.data.totalPages))); }, [replies.data?.totalPages]);
  useEffect(() => { setReplyTarget(null); setDraft(emptyComment); setNotice(''); setOpen(false); setPage(1); create.reset(); }, [user?.userId]);
  useEffect(() => {
    if (focus && focus.commentId !== comment.commentId) { setOpen(true); setPage(focus.replyPage); }
  }, [focus?.commentId, focus?.replyPage, focus?.key, comment.commentId, user?.userId]);
  const create = useMutation({
    mutationFn: ({ draft, account, targetId }: { draft: CommentInput; account: string; targetId: string }) => {
      requireSameAccount(account);
      return replyToComment(targetId, draft);
    },
    onSuccess: async (result, variables) => {
      if (useAuthStore.getState().user?.userId === variables.account) {
        setReplyTarget(null); setDraft(emptyComment); setOpen(true); setPage(Math.max(1, Math.ceil((comment.repliesCount + 1) / 5)));
        setNotice(result.status === 'APPROVED' ? 'Đã gửi trả lời.' : 'Trả lời đang chờ kiểm duyệt.');
      }
      await onChanged();
    }
  });
  const replyError = create.isError ? getApiErrorMessage(create.error, {
    operation: 'reader.comment.reply', fallback: 'Chưa gửi được trả lời. Vui lòng thử lại.'
  }) : null;
  const accountKey = user?.userId ?? 'guest';
  const threadRef = useStoryCraftAutoAnimate<HTMLDivElement>();
  const repliesRef = useStoryCraftAutoAnimate<HTMLDivElement>();
  const startReply = (target: ReaderComment) => {
    if (create.isPending) return;
    setReplyTarget(target); setOpen(true); setNotice(''); create.reset();
  };
  if (comment.audience && comment.audience !== 'PUBLIC' && replies.isError) return <ErrorState title="Không thể xem cuộc trao đổi riêng" error={replies.error} onRetry={() => void onChanged()} />;
  return <Stack ref={threadRef} gap="xs" className="sc-comment-thread" data-comment-id={comment.commentId}>
    <CommentItem key={`${accountKey}:${comment.commentId}`} comment={comment} onChanged={onChanged} showContext={showContext} onReply={() => startReply(comment)} focus={focus} />
    {(comment.repliesCount > 0 || open) && <Button variant="subtle" size="compact-xs" style={{ alignSelf: 'flex-start' }} aria-expanded={open} aria-controls={`replies-${comment.commentId}`} onClick={() => setOpen(value => !value)}>{open ? 'Ẩn trả lời' : `Xem ${comment.repliesCount} trả lời`}</Button>}
    {open && <Stack ref={repliesRef} id={`replies-${comment.commentId}`} gap="sm" className="sc-comment-replies">
      {replies.isPending && <LoadingState label="Đang tải trả lời…" />}
      {replies.isError && <ErrorState title="Không tải được trả lời" error={replies.error} onRetry={() => void replies.refetch()} />}
      {!replies.isError && replies.data?.items.map(reply => <CommentItem key={`${accountKey}:${reply.commentId}`} comment={reply} onChanged={onChanged} showContext={showContext} forceSpoiler={comment.isSpoiler} onReply={() => startReply(reply)} focus={focus} />)}
      {replies.data && replies.data.totalPages > 1 && <Pagination size="sm" total={replies.data.totalPages} value={page} onChange={setPage} siblings={0} boundaries={1} />}
      {replyTarget && comment.canReply && <CommentComposer key={`${accountKey}:${replyTarget.commentId}`} value={draft} onChange={setDraft}
        privateMode={Boolean(comment.audience && comment.audience !== 'PUBLIC')} label={replyTarget.parentCommentId ? `Trả lời @${replyTarget.displayName}` : 'Trả lời bình luận'} autoFocus submitLabel="Gửi trả lời" pending={create.isPending}
        onSubmit={draft => { if (user) create.mutate({ draft, account: user.userId, targetId: replyTarget.commentId }); }} onCancel={() => { setReplyTarget(null); setDraft(emptyComment); create.reset(); }} />}
      {notice && <Text role="status" size="sm">{notice}</Text>}
      {replyError && <Alert color="red" role="alert">{replyError}</Alert>}
    </Stack>}
  </Stack>;
}
