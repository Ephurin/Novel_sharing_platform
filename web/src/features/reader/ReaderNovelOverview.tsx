import { catalogHref, novelHref, navigationHref } from '../../shared/routes';
import { formatDateTime } from '../../shared/lib/format-vi';
import { hasReaderCapability } from '../auth/auth-types';
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { animate, motion, useReducedMotion } from 'motion/react';
import { Link, useLocation } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AnimatedModal } from '../../shared/components/AnimatedModal';
import { ReactionIcon } from '../../shared/components/InteractionWidgets';
import { useToast } from '../../shared/components/ToastProvider';
import { getApiErrorMessage } from '../../shared/api/api-client';
import { NominationForm } from '../novel-selection/SelectionPages';
import { useAuthStore } from '../auth/useAuthStore';
import { followNovel, getNovelStatistics, setNovelNotifications } from '../novels/novel-statistics-api';
import type { ReaderChapter, ReaderNovel } from './reader-api';
import './reader-detail.css';

const labels: Record<string, string> = { ONGOING: 'Đang ra', COMPLETED: 'Hoàn thành', HIATUS: 'Tạm ngưng' };

export function NovelOverview({ novel, chapters, authorLink, notice, actions }: {
  novel: ReaderNovel; chapters: ReaderChapter[]; authorLink?: string; notice?: string | null; actions?: ReactNode;
}) {
  const user = useAuthStore(state => state.user);
  const location = useLocation();
  const client = useQueryClient();
  const { showToast } = useToast();
  const statsKey = ['novel-statistics', novel.novelId, user?.userId ?? 'guest'];
  const statistics = useQuery({ queryKey: statsKey, queryFn: () => getNovelStatistics(novel.novelId) });
  const follow = useMutation({
    mutationFn: () => followNovel(novel.novelId, !statistics.data?.isFollowing),
    onSuccess: async data => {
      client.setQueryData(statsKey, data);
      showToast(data.isFollowing ? 'Đã theo dõi truyện.' : 'Đã bỏ theo dõi truyện.', 'success');
      await client.invalidateQueries({ queryKey: ['reader-library'] });
    },
    onError: error => {
      const message = getApiErrorMessage(error, { operation: 'reader.follow', fallback: 'Chưa cập nhật được trạng thái theo dõi. Hãy tải lại rồi thử lại.' });
      if (message) showToast(message, 'error');
    }
  });
  const notifications = useMutation({
    mutationFn: () => setNovelNotifications(novel.novelId, !statistics.data?.notificationsEnabled),
    onSuccess: data => {
      client.setQueryData(statsKey, data);
      showToast(data.notificationsEnabled ? 'Đã bật thông báo chương mới.' : 'Đã tắt thông báo chương mới.', 'success');
    },
    onError: error => {
      const message = getApiErrorMessage(error, { operation: 'reader.novel.notifications', fallback: 'Chưa cập nhật được thông báo chương mới. Vui lòng thử lại.' });
      if (message) showToast(message, 'error');
    }
  });
  const [shareOpen, setShareOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const [coverFailed, setCoverFailed] = useState(false);
  const statusCode = novel.serialStatus ?? novel.status ?? 'ONGOING';
  const status = labels[statusCode] ?? 'Đang ra';
  // UAT 2026-11-21 (BUG-007): the saved age rating was never shown to readers.
  const ageLabel = novel.ageRating === 'MATURE' ? '18+' : novel.ageRating === 'TEEN' ? '16+' : null;
  const genres = novel.genres?.length ? novel.genres : novel.genre ? [novel.genre] : [];
  // UI-18: a tag that repeats a genre name is shown once, as the genre.
  const genreKeys = new Set(genres.map(genre => genre.toLowerCase()));
  const tags = (novel.tags ?? []).filter(tag => !genreKeys.has(tag.toLowerCase()));
  const stats = statistics.data;
  const score = typeof stats?.ratingAverage === 'number' ? `${stats.ratingAverage.toLocaleString('vi-VN', { maximumFractionDigits: 1 })}/10` : 'Chưa có';
  const updated = novel.lastUpdatedAt;
  const shareUrl = window.location.origin + novelHref(novel, '/public');
  const canFollow = hasReaderCapability(user) && user?.status === 'ACTIVE' && user?.userId !== novel.authorId;
  const canNominate = novel.selectionEligible && canFollow;
  const legacyCatalog = location.pathname.startsWith('/reader') ? '/reader' : '/public';
  const catalogPath = catalogHref(legacyCatalog);
  const reviewsPath = novelHref(novel, legacyCatalog, true);
  const followLabel = stats?.isFollowing ? 'Bỏ theo dõi truyện' : 'Theo dõi truyện';

  return <section className="sc-novel-overview sc-reader-overview" aria-label="Thông tin truyện">
    <div className="sc-novel-identity">
      <div className="sc-novel-cover sc-reader-detail-cover">
        {novel.coverImageUrl && !coverFailed ? <img src={novel.coverImageUrl} alt={novel.title} onError={() => setCoverFailed(true)} /> : <span>{novel.title}</span>}
      </div>
      <div className="sc-novel-description">
        {/* UI-15: status and age rating sit on one row. */}
        <div className="sc-reader-badges">
          <Link to={`${catalogPath}?status=${encodeURIComponent(labels[statusCode] ? statusCode : 'ONGOING')}`} className="sc-reader-status" data-completed={statusCode === 'COMPLETED' || undefined} title={`Tìm truyện ${status.toLocaleLowerCase('vi-VN')}`}>{status}</Link>
          {ageLabel && <span className="sc-reader-age-rating" data-mature={novel.ageRating === 'MATURE' || undefined} data-testid="reader-age-rating" title={`Truyện dành cho độc giả từ ${ageLabel.replace('+', '')} tuổi`}>{ageLabel}</span>}
        </div>
        <h1 className="text-page-title">{novel.title}</h1>
        {novel.selectionLabel && <span className="sc-reader-status" data-completed>{novel.selectionLabel}</span>}
        {novel.authorName && <p className="sc-reader-author">Tác giả: {authorLink ? <Link to={authorLink}>{novel.authorName}</Link> : <span>{novel.authorName}</span>}</p>}
        <div className="sc-reader-taxonomy" aria-label="Thể loại và thẻ" translate="no">
          {!!genres.length && <div className="sc-reader-genres" aria-label="Thể loại">{genres.map(genre => <Link key={genre} to={`${catalogPath}?genre=${encodeURIComponent(genre)}`} className="sc-genre-tag">{genre}</Link>)}</div>}
          {!!tags.length && <div className="sc-reader-tags" aria-label="Thẻ">{tags.map(tag => <Link key={tag} to={`${catalogPath}?tag=${encodeURIComponent(tag)}`} className="sc-reader-tag">#{tag}</Link>)}</div>}
        </div>
        <div className="sc-reader-primary-actions">
          {actions}
          {canFollow ? <button type="button" className="sc-button sc-reader-secondary-action sc-reader-follow-toggle" disabled={follow.isPending || notifications.isPending || !statistics.isSuccess} aria-label={followLabel} title={followLabel} aria-pressed={stats?.isFollowing ?? false} onClick={() => follow.mutate()} data-testid="reader-follow-novel-btn">
            <ReactionIcon icon="favorite" active={stats?.isFollowing ?? false} />
          </button> : !user ? <Link to={navigationHref("/login")} className="sc-button sc-reader-secondary-action sc-reader-follow-toggle" aria-label="Đăng nhập để theo dõi truyện" title="Đăng nhập để theo dõi truyện"><Icon name="favorite" /></Link> : null}
          {canFollow ? <button type="button" className="sc-button sc-reader-secondary-action sc-reader-notification-toggle" aria-pressed={stats?.notificationsEnabled ?? false} disabled={notifications.isPending || follow.isPending || !statistics.isSuccess} onClick={() => notifications.mutate()} data-testid="reader-notifications-btn">
            <Icon name={stats?.notificationsEnabled ? 'notifications_active' : 'notifications_none'} /><span className="sc-reader-notification-label"><span className="sc-reader-notification-reserve" aria-hidden="true">Nhận thông báo</span><span>{stats?.notificationsEnabled ? 'Tắt thông báo' : 'Nhận thông báo'}</span></span>
          </button> : !user ? <Link to={navigationHref("/login")} className="sc-button sc-reader-secondary-action sc-reader-notification-toggle" title="Đăng nhập để nhận thông báo chương mới"><Icon name="notifications_none" />Nhận thông báo</Link> : null}
          <button type="button" className="sc-button sc-reader-share-btn" onClick={() => { setCopied(false); setCopyError(false); setShareOpen(true); }}><Icon name="share" /><span>Chia sẻ</span></button>
        </div>
        <nav className="sc-reader-inline-actions sc-reader-section-nav" aria-label="Thao tác với truyện">
          <a href="#reader-chapters" className="sc-reader-jump-link"><Icon name="format_list_bulleted" /><span>Mục lục</span></a>
          <Link to={reviewsPath} className="sc-reader-jump-link"><Icon name="star" /><span>Đánh giá</span></Link>
          <a href="#reader-comments" className="sc-reader-jump-link"><Icon name="forum" /><span>Bình luận</span></a>
        </nav>
        {novel.selectionEnabled && canFollow && <div className="sc-reader-inline-actions">
          {canNominate && !novel.selectionLabel && <NominationForm novelId={novel.novelId} />}
          <Link to={navigationHref("/account/nominations")} className="sc-reader-jump-link">Đề cử của tôi</Link>
        </div>}
        {notice && <p className="sc-reader-detail-notice" role="status" data-testid="reader-interaction-notice">{notice}</p>}
      </div>
    </div>
    <dl className="sc-novel-metrics sc-reader-detail-metrics" aria-label="Thống kê truyện">
      <div><dt>Cập nhật</dt><dd className="sc-reader-updated"><time dateTime={updated ?? undefined} title={updated ? formatDateTime(updated) : undefined}>{formatDateTime(updated)}</time></dd></div>
      <div><dt>Tổng chương</dt><dd><MetricNumber value={chapters.length} /></dd></div>
      <div><dt>Lượt đọc</dt><dd><MetricNumber value={novel.viewsCount ?? 0} /></dd></div>
      <div><dt>Đánh giá</dt><dd><span className="sc-rating-metric">{statistics.isPending ? '…' : statistics.isError ? '—' : score}</span></dd></div>
      <div><dt>Số từ</dt><dd><MetricNumber value={chapters.reduce((sum, chapter) => sum + (chapter.wordCount ?? 0), 0)} /></dd></div>
    </dl>
    {statistics.isError && <button type="button" className="sc-review-link" onClick={() => void statistics.refetch()}>Không tải được thống kê · Thử lại</button>}
    <div className="sc-reader-description-section"><h2>Giới thiệu</h2><ExpandableSynopsis text={novel.synopsis || 'Chưa có lời giới thiệu.'} id={`reader-synopsis-${novel.novelId}`} /></div>
    {novel.authorNote && <div className="sc-reader-description-section sc-author-note"><h2>Lời tác giả</h2><p>{novel.authorNote}</p></div>}
    <AnimatedModal opened={shareOpen} onClose={() => setShareOpen(false)} title="Chia sẻ truyện" centered>
      <div className="sc-reader-share"><p>Chia sẻ đường dẫn công khai để mọi người cùng đọc truyện.</p><input aria-label="Đường dẫn chia sẻ" readOnly value={shareUrl} onFocus={event => event.currentTarget.select()} /><button type="button" className="sc-button sc-button-primary" onClick={() => {
        if (!navigator.clipboard) { setCopyError(true); return; }
        void navigator.clipboard.writeText(shareUrl).then(() => { setCopied(true); setCopyError(false); }).catch(() => setCopyError(true));
      }}>Sao chép đường dẫn</button>{copied && <p role="status">Đã sao chép đường dẫn.</p>}{copyError && <p role="status">Hãy chọn đường dẫn phía trên và sao chép.</p>}</div>
    </AnimatedModal>
  </section>;
}

function MetricNumber({ value }: { value: number }) {
  const reduce = useReducedMotion();
  const [display, setDisplay] = useState(value);
  const previous = useRef(value);
  useEffect(() => {
    const start = previous.current;
    previous.current = value;
    if (reduce || start === value) { setDisplay(value); return; }
    const controls = animate(start, value, { duration: 0.28, ease: 'easeOut', onUpdate: latest => setDisplay(Math.round(latest)) });
    return () => controls.stop();
  }, [value, reduce]);
  return <motion.span style={{ fontVariantNumeric: 'tabular-nums' }} initial={reduce ? false : { opacity: 0.7 }} animate={{ opacity: 1 }} transition={{ duration: reduce ? 0 : 0.2 }}>{display.toLocaleString('vi-VN')}</motion.span>;
}

function Icon({ name }: { name: string }) {
  return <span className="material-symbols-outlined" aria-hidden="true">{name}</span>;
}

function ExpandableSynopsis({ text, id }: { text: string; id: string }) {
  const element = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [overflows, setOverflows] = useState(false);
  const [height, setHeight] = useState<number>();
  const reduce = useReducedMotion();
  useLayoutEffect(() => setExpanded(false), [text]);
  useLayoutEffect(() => {
    const paragraph = element.current;
    if (!paragraph) return;
    const measure = () => {
      if (!expanded) setOverflows(paragraph.scrollHeight > paragraph.clientHeight + 1);
      setHeight(paragraph.getBoundingClientRect().height);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(paragraph);
    return () => observer.disconnect();
  }, [text, expanded]);
  return <><motion.div initial={false} animate={{ height: height ?? 'auto' }} style={{ overflow: 'hidden' }} transition={{ duration: reduce ? 0 : .18 }}><p id={id} ref={element} className={expanded ? undefined : 'sc-reader-synopsis-collapsed'}>{text}</p></motion.div>{overflows && <button type="button" className="sc-reader-synopsis-toggle" aria-expanded={expanded} aria-controls={id} onClick={() => setExpanded(value => !value)}>{expanded ? 'Ẩn bớt' : 'Xem thêm'}</button>}</>;
}
