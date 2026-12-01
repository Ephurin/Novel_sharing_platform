import { chapterHref, novelHref, profileHref, navigationHref } from '../../shared/routes';
import { formatDateTime } from '../../shared/lib/format-vi';
import { hasReaderCapability } from '../auth/auth-types';
import { AuthorPrivateFeedback } from './PrivateComments';
import { ReaderCatalog } from './ReaderCatalog';
import { ChapterReader } from './ChapterReader';
import { CommentsSection } from './CommentsSection';
import { NovelOverview } from './ReaderNovelOverview';
import { NovelChapterCatalog } from './NovelChapterCatalog';
import { NovelReadAction } from './NovelReadAction';
import { NovelReportDialog } from './NovelReportDialog';
import { useReadChapterIds } from './useReadChapterIds';
import { NovelReviews } from './NovelReviews';
import { useAuthStore } from '../auth/useAuthStore';
import { followNovel } from '../novels/novel-statistics-api';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useResourceId } from '../../app/ResourceRoute';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { getApiErrorMessage } from '../../shared/api/api-client';
import { AuthorNavbar } from '../../shared/components/AuthorTheme';
import { Breadcrumbs, type BreadcrumbItem } from '../../shared/components/Breadcrumbs';
import { homeCrumb, navigationLabels, readerHomeCrumb } from '../../shared/components/navigation';
import { EmptyState, ErrorState, LoadingState } from '../../shared/components/PageStates';
import { useStoryCraftAutoAnimate } from '../../shared/hooks/useStoryCraftAutoAnimate';
import { ReaderNotFound, isReaderNotFound } from './ReaderNotFound';
import { useToast } from '../../shared/components/ToastProvider';
import { useReadingFonts } from '../../theme/load-reading-fonts';
import {
  getHistoryForNovel,
  getReaderNovel,
  listHistory,
  listHistoryPage,
  listLibrary,
  removeFromLibrary,
  type ReaderNovel,
  type ReadingHistoryItem
} from './reader-api';
import { Menu } from '@mantine/core';

// Reader screens reuse the StoryCraft author vocabulary: sc-navbar/sc-shell-content for layout,
// sc-novel-card/sc-novel-overview/sc-novel-metrics for novels and sc-button for actions.

const card = 'bg-surface-container-lowest rounded-xl border border-stone-200/80 shadow-2xs';
const serialLabels: Record<string, string> = {
  ONGOING: 'Đang ra',
  COMPLETED: 'Hoàn thành',
  HIATUS: 'Tạm ngưng',
  PUBLISHED: 'Đã xuất bản'
};

// ─── Discovery ──────────────────────────────────────────────────────────────

export function ReaderPage() {
  return <ReaderCatalog />;
}

export function PublicReaderPage() {
  return <PublicLayout><ReaderCatalog publicMode /></PublicLayout>;
}

// ─── Novel detail ───────────────────────────────────────────────────────────

export function ReaderNovelDetailPage() {
  const novelId = useResourceId('novelId') ?? '';
  const navigate = useNavigate();
  const userId = useAuthStore(state => state.user?.userId);
  const novelQuery = useQuery({
    queryKey: ['reader-novel', novelId],
    queryFn: () => getReaderNovel(novelId),
    enabled: Boolean(novelId)
  });
  const continueQuery = useQuery({
    queryKey: ['reader-history-novel', novelId, userId],
    queryFn: () => getHistoryForNovel(novelId),
    enabled: Boolean(novelId && userId),
    retry: false
  });
  const [interactionNotice, setInteractionNotice] = useState<string | null>(null);

  if (novelQuery.isLoading) return <LoadingState label="Đang tải thông tin truyện..." />;
  if (novelQuery.isError && isReaderNotFound(novelQuery.error)) return <ReaderNotFound kind="novel" />;
  if (novelQuery.isError && !novelQuery.data) return <ErrorState title="Chưa tải được truyện" error={novelQuery.error} onRetry={() => void novelQuery.refetch()} />;

  const novel = novelQuery.data;
  const chapters = novel?.chapters ?? [];
  const firstChapter = [...chapters].sort((a, b) => a.chapterNumber - b.chapterNumber)[0];
  const readChapterIds = continueQuery.data?.readChapterIds ?? [];
  const currentChapter = chapters.find(chapter => chapter.chapterId === continueQuery.data?.chapterId && readChapterIds.includes(chapter.chapterId));
  const continueChapter = currentChapter ?? firstChapter;

  return (
    <div className="flex flex-col gap-4">
      <Breadcrumb back={readerHomeCrumb} current={novel?.title ?? 'Chi tiết truyện'}>
        <NovelReportDialog key={novelId} novelId={novelId} onSuccess={() => setInteractionNotice('Đã gửi báo cáo truyện tới quản trị viên.')} />
      </Breadcrumb>

      {novel ? (
        <NovelOverview
          novel={novel}
          chapters={chapters}
          authorLink={novel.authorId ? profileHref('author', novel.authorId, novel.authorPublicKey) : undefined}
          notice={interactionNotice}
          actions={
            <>
              {continueChapter ? (
                <NovelReadAction to={chapterHref({ ...continueChapter, novelSlug: novel.novelSlug })} label={currentChapter ? `Đọc tiếp · Chương ${currentChapter.chapterNumber}` : 'Bắt đầu đọc'} />
              ) : null}

            </>
          }
        />
      ) : null}

      {/* UI-15: the chapter list comes first; readers need it most. */}
      <NovelChapterCatalog
        chapters={chapters}
        novelSlug={novel?.novelSlug}
        readChapterIds={readChapterIds}
        onReadFirst={firstChapter ? () => navigate(chapterHref({ ...firstChapter, novelSlug: novel?.novelSlug })) : undefined}
      />
      <section id="reader-reviews" className="sc-reader-detail-section sc-reader-reviews-compact-section" aria-label="Đánh giá độc giả"><NovelReviews novelId={novelId} compact reviewsPath={novelHref({ novelId, novelSlug: novel?.novelSlug }, '/reader', true)} /></section>
      <section id="reader-comments" aria-label="Bình luận truyện"><CommentsSection kind="novel" id={novelId} authorFeedback={<AuthorPrivateFeedback target={{ kind: 'novel', id: novelId }} />} /></section>
    </div>
  );
}

function formatChapterTitle(chapterNumber: number, title: string) {
  const cleanTitle = title.replace(/^\s*(Chương|Chapter|Ch\.)\s*\d+\s*[:.\-–—]?\s*/i, '');
  return cleanTitle ? `Chương ${chapterNumber}: ${cleanTitle}` : `Chương ${chapterNumber}`;
}

export function PublicReaderNovelDetailPage() {
  const novelId = useResourceId('novelId') ?? '';
  const readChapterIds = useReadChapterIds(novelId);
  const novelQuery = useQuery({
    queryKey: ['reader-novel', novelId],
    queryFn: () => getReaderNovel(novelId),
    enabled: Boolean(novelId)
  });

  const novel = novelQuery.data;
  const chapters = novel?.chapters ?? [];
  const firstChapter = [...chapters].sort((a, b) => a.chapterNumber - b.chapterNumber)[0];

  return (
    <PublicLayout>
      {novelQuery.isLoading ? <LoadingState label="Đang tải thông tin truyện..." /> : null}
      {novelQuery.isError ? <ErrorState error={novelQuery.error} onRetry={() => void novelQuery.refetch()} /> : null}
      {novel ? (
        <>
          <Breadcrumb back={{ to: navigationHref('/public'), label: navigationLabels.publicHome }} current={novel.title} />
          <NovelOverview
            novel={novel}
            chapters={chapters}
            authorLink={novel.authorId ? profileHref('author', novel.authorId, novel.authorPublicKey) : undefined}
            notice="Đăng nhập để theo dõi truyện, đánh giá và bình luận."
            actions={
              <>
                {firstChapter ? (
                  <NovelReadAction to={chapterHref({ ...firstChapter, novelSlug: novel.novelSlug }, '/public')} label="Đọc chương đầu" />
                ) : null}
              </>
            }
          />
          <NovelChapterCatalog chapters={chapters} novelSlug={novel.novelSlug} publicMode readChapterIds={readChapterIds} />
          <section id="reader-reviews" className="sc-reader-detail-section sc-reader-reviews-compact-section" aria-label="Đánh giá độc giả"><NovelReviews novelId={novelId} compact reviewsPath={novelHref(novel, '/public', true)} /></section>
          <section id="reader-comments" aria-label="Bình luận truyện"><CommentsSection kind="novel" id={novelId} authorFeedback={<AuthorPrivateFeedback target={{ kind: 'novel', id: novelId }} />} /></section>
        </>
      ) : null}
    </PublicLayout>
  );
}

// ─── Chapter reading ────────────────────────────────────────────────────────

export function ReaderChapterPage() {
  useReadingFonts();
  return <ChapterReader />;
}

export function PublicReaderChapterPage() {
  useReadingFonts();
  return <PublicLayout><ChapterReader publicMode /></PublicLayout>;
}

// ─── Library & history ──────────────────────────────────────────────────────

export function ReaderLibraryPage() {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const user = useAuthStore(state => state.user);
  const libraryQuery = useQuery({ queryKey: ['reader-library'], queryFn: listLibrary });
  // UI-01: the main action on a followed novel is to keep reading, so look up where the reader stopped.
  const progressQuery = useQuery({ queryKey: ['reader-history', 'library-progress'], queryFn: () => listHistoryPage(1, 100) });
  const progressByNovel = new Map((progressQuery.data?.items ?? []).map(item => [item.novelId, item]));
  const removeMutation = useMutation({
    mutationFn: async (novelId: string) => {
      if (hasReaderCapability(user?.role)) await followNovel(novelId, false);
      else await removeFromLibrary(novelId);
    },
    onSuccess: async () => {
      showToast('Đã bỏ theo dõi truyện.', 'success');
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['reader-library'] }),
        queryClient.invalidateQueries({ queryKey: ['novel-statistics'] })
      ]);
    },
    onError: error => {
      const message = getApiErrorMessage(error, { operation: 'reader.library.remove', fallback: 'Chưa bỏ được truyện khỏi tủ sách. Vui lòng thử lại.' });
      if (message) showToast(message, 'error');
    }
  });
  const novels = libraryQuery.data ?? [];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader crumbs={[homeCrumb, { label: 'Thư viện của tôi' }]} title="Thư viện của tôi" />
      <section className="flex flex-col gap-4">
        <SectionHeading title="Truyện đang theo dõi" count={libraryQuery.isSuccess ? `${novels.length} truyện` : undefined} />
        <QueryStates
          loading={libraryQuery.isLoading}
          error={libraryQuery.isError ? libraryQuery.error : null}
          onRetry={() => void libraryQuery.refetch()}
          empty={libraryQuery.isSuccess && !novels.length}
          loadingLabel="Đang tải thư viện..."
          emptyTitle="Thư viện đang trống"
          emptyDescription="Bấm biểu tượng trái tim ở trang chi tiết để theo dõi truyện tại đây."
          emptyAction={<Link to={navigationHref("/reader")} className="sc-button sc-button-primary">Danh sách truyện</Link>}
        />
        <NovelGrid>
          {novels.map((novel) => (
            <NovelCard
              key={novel.novelId}
              novel={novel}
              extraAction={
                <LibraryCardActions
                  novel={novel}
                  progress={progressByNovel.get(novel.novelId)}
                  progressPending={progressQuery.isPending}
                  removing={removeMutation.isPending && removeMutation.variables === novel.novelId}
                  disabled={removeMutation.isPending}
                  onRemove={() => removeMutation.mutate(novel.novelId)}
                />
              }
            />
          ))}
        </NovelGrid>
      </section>
    </div>
  );
}

export function ReaderHistoryPage() {
  const historyQuery = useQuery({ queryKey: ['reader-history'], queryFn: listHistory });
  const items = historyQuery.data ?? [];
  const historyListRef = useStoryCraftAutoAnimate<HTMLDivElement>();

  return (
    <div className="flex flex-col gap-6">
      <PageHeader crumbs={[homeCrumb, { label: 'Lịch sử đọc' }]} title="Lịch sử đọc" />
      <section className="flex flex-col gap-4">
        <SectionHeading title="Đọc gần đây" count={historyQuery.isSuccess ? `${items.length} truyện` : undefined} />
        <QueryStates
          loading={historyQuery.isLoading}
          error={historyQuery.isError ? historyQuery.error : null}
          onRetry={() => void historyQuery.refetch()}
          empty={historyQuery.isSuccess && !items.length}
          loadingLabel="Đang tải lịch sử đọc..."
          emptyTitle="Chưa có lịch sử đọc"
          emptyDescription="Các chương bạn đọc sẽ xuất hiện tại đây."
        />
        {items.length ? (
          <div ref={historyListRef} className={`${card} overflow-hidden divide-y divide-stone-100`}>
            {items.map((item) => (
              <article key={item.novelId} className="flex items-center gap-4 px-4 py-3 hover:bg-stone-50 transition-colors">
                <Link
                  to={novelHref(item)}
                  className="w-12 shrink-0 aspect-[2/3] rounded-lg overflow-hidden bg-stone-100 border border-stone-200/70"
                >
                  <Cover url={item.novel.coverImageUrl} title={item.novel.title} />
                </Link>
                <div className="flex-1 min-w-0">
                  <Link
                    to={novelHref(item)}
                    className="py-0.5 text-body font-bold text-stone-900 hover:text-primary-600 line-clamp-1 transition-colors"
                  >
                    {item.novel.title}
                  </Link>
                  <p className="text-meta text-stone-600 truncate">
                    Đang đọc: {formatChapterTitle(item.chapter.chapterNumber, item.chapter.title)}
                  </p>
                  <p className="text-meta text-stone-400">Lần cuối: <time dateTime={item.readAt} title={formatDateTime(item.readAt)}>{formatDateTime(item.readAt, 'relative')}</time></p>
                </div>
                <Link
                  to={chapterHref(item)}
                  className="sc-button sc-button-primary shrink-0"
                  data-testid={`reader-history-continue-${item.chapterId}`}
                >
                  <span className="material-symbols-outlined" aria-hidden="true">play_arrow</span>
                  <span>Đọc tiếp</span>
                </Link>
              </article>
            ))}
          </div>
        ) : null}
      </section>
    </div>
  );
}

// ─── Building blocks ────────────────────────────────────────────────────────

const cardButton =
  'inline-flex items-center justify-center gap-1 flex-1 py-1 px-2.5 rounded-lg bg-stone-50 hover:bg-stone-100 text-meta font-medium text-stone-700 border border-stone-200/80 shadow-2xs transition-colors';

function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <AuthorNavbar />
      <main className="sc-shell-content flex flex-col gap-4">{children}</main>
    </>
  );
}

function PageHeader({ crumbs = [], title, description, actions }: { crumbs?: BreadcrumbItem[]; title: string; description?: string; actions?: ReactNode }) {
  return (
    <header className="flex flex-col md:flex-row md:items-end justify-between gap-4">
      <div className="flex flex-col gap-1">
        <Breadcrumbs items={crumbs} />
        <h1 className="text-page-title text-stone-900">{title}</h1>
        {description ? <p className="text-body text-stone-500">{description}</p> : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </header>
  );
}

function SectionHeading({ title, count, children }: { title: string; count?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
      <div className="flex items-center gap-2">
        <h2 className="text-base font-bold text-stone-900">{title}</h2>
        {count ? <span className="px-2.5 py-0.5 rounded-full bg-stone-200/80 text-stone-700 text-meta font-semibold">{count}</span> : null}
      </div>
      {children ? <div className="flex flex-wrap items-center gap-2">{children}</div> : null}
    </div>
  );
}

function Breadcrumb({ back, current, children }: { back: { to: string; label: string }; current: string; children?: ReactNode }) {
  return (
    <div className={`${card} px-3 py-1.5 flex items-center justify-between gap-3`}>
      <Breadcrumbs items={[back, { label: current }]} />
      {children ? <div className="flex items-center gap-1.5 shrink-0">{children}</div> : null}
    </div>
  );
}

function QueryStates({
  loading,
  error,
  onRetry,
  empty,
  loadingLabel,
  emptyTitle,
  emptyDescription,
  emptyAction
}: {
  loading: boolean;
  error: unknown;
  onRetry: () => void;
  empty: boolean;
  loadingLabel: string;
  emptyTitle: string;
  emptyDescription: string;
  emptyAction?: ReactNode;
}) {
  if (loading) return <LoadingState label={loadingLabel} />;
  if (error) return <ErrorState error={error} onRetry={onRetry} />;
  if (empty) return <EmptyState title={emptyTitle} description={emptyDescription} action={emptyAction} />;
  return null;
}

function NovelGrid({ children }: { children: ReactNode }) {
  return <div className="sc-novel-grid">{children}</div>;
}

function Cover({ url, title }: { url?: string | null; title: string }) {
  return url ? (
    <img src={url} alt={title} className="w-full h-full object-cover" />
  ) : (
    <span className="sc-cover-placeholder flex h-full items-center justify-center p-2 text-center text-meta text-stone-500">{title}</span>
  );
}

function LibraryCardActions({ novel, progress, progressPending, removing, disabled, onRemove }: {
  novel: ReaderNovel;
  progress?: ReadingHistoryItem;
  progressPending: boolean;
  removing: boolean;
  disabled: boolean;
  onRemove: () => void;
}) {
  const chapterNumber = progress?.chapter.chapterNumber;
  const total = novel.chaptersCount ?? 0;
  const percent = chapterNumber && total ? Math.min(100, Math.round((chapterNumber / total) * 100)) : 0;
  return (
    <div className="sc-library-actions">
      {progress ? (
        <div className="sc-library-progress" aria-label={`Đã đọc tới chương ${chapterNumber} trên ${total} chương`}>
          <span>Đang đọc: Chương {chapterNumber}</span>
          <span className="sc-library-progress-track" aria-hidden="true"><span style={{ width: `${percent}%` }} /></span>
        </div>
      ) : null}
      <div className="sc-library-action-row">
        <Link
          to={progress ? chapterHref({ ...progress, novelSlug: progress.novelSlug ?? novel.novelSlug }) : novelHref(novel)}
          className="sc-button sc-button-primary sc-library-read"
          aria-label={progress ? `Đọc tiếp ${novel.title}, chương ${chapterNumber}` : `Bắt đầu đọc ${novel.title}`}
          data-testid={`reader-library-read-${novel.novelId}`}
        >
          <span className="material-symbols-outlined text-[15px]" aria-hidden="true">menu_book</span>
          <span>{progressPending ? 'Đọc truyện' : progress ? 'Đọc tiếp' : 'Bắt đầu đọc'}</span>
        </Link>
        <Menu position="bottom-end" withinPortal={false}>
          <Menu.Target>
            <button type="button" className="sc-button sc-library-more" aria-label={`Tùy chọn khác cho ${novel.title}`} aria-busy={removing}>
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">more_horiz</span>
            </button>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item
              color="red"
              disabled={disabled}
              onClick={onRemove}
              leftSection={<span className="material-symbols-outlined text-[16px]" aria-hidden="true">heart_minus</span>}
              data-testid={`reader-remove-library-${novel.novelId}`}
            >
              {removing ? 'Đang bỏ theo dõi…' : 'Bỏ theo dõi'}
            </Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </div>
    </div>
  );
}

function NovelCard({ novel, extraAction, publicMode = false }: { novel: ReaderNovel; extraAction?: ReactNode; publicMode?: boolean }) {
  const detailPath = novelHref(novel, publicMode ? '/public' : '/reader');
  const statusLabel = serialLabels[novel.serialStatus ?? novel.status ?? ''] ?? 'Đã xuất bản';

  return (
    <article className="sc-novel-card sc-reader-book">
        <Link
          to={detailPath}
          className="sc-cover-hover sc-book-cover"
          aria-label={`Đọc truyện: ${novel.title}`}
          data-testid={`novel-open-detail-${novel.novelId}`}
        >
          <Cover url={novel.coverImageUrl} title={novel.title} />
          <span className="sc-book-status" data-completed={(novel.serialStatus ?? novel.status) === 'COMPLETED'}>{statusLabel}</span>
        </Link>
        <div className="sc-book-info">
            <Link
              to={detailPath}
              className="sc-book-title"
              title={novel.title}
            >
              {novel.title}
            </Link>
          <div className="sc-book-metrics">
            <span><span className="material-symbols-outlined" aria-hidden="true">menu_book</span>{novel.chaptersCount ?? 0} chương</span>
            <span><span className="material-symbols-outlined" aria-hidden="true">visibility</span>{(novel.viewsCount ?? 0).toLocaleString('vi-VN')} lượt đọc</span>
          </div>
        </div>
        {extraAction ? <div className="mt-auto">{extraAction}</div> : null}
    </article>
  );
}
