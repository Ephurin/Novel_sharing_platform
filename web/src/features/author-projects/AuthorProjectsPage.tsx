import { managedNovelHref, studioHref, novelHref, navigationHref } from '../../shared/routes';
import { chapterShortLabel } from '../novels/chapter-title';
import { AuthorNovelStatusBadge } from './AuthorNovelStatusBadge';
import { formatDateTime, formatNumber } from '../../shared/lib/format-vi';
import { FilterPresets, useUrlFilters, useWorkspacePreference, stringArray, useListScroll } from '../../shared/components/WorkspacePreferences';
import { ActiveFilterChips, AnimatedCollection, AnimatedNumber, LoadedImage, ProjectLayout, ProjectMotionCard, ResultsSurface, SuggestionReveal } from '../../shared/components/AuthorAdminMotion';
import { ImageLightbox, useUpdatedItems } from '../../shared/components/InteractionWidgets';
import { useToast } from '../../shared/components/ToastProvider';
import { getApiErrorMessage } from '../../shared/api/api-client';
import { LoadingState } from '../../shared/components/PageStates';
import { uploadImage } from '../../shared/components/ImageUpload';
import { CoverCropEditor } from '../../shared/components/CoverCropEditor';
import { getCoverErrorMessage, prepareCoverImage } from '../../shared/components/cover-image';
import { WorkspacePreview } from '../../shared/components/WorkspacePreview';
import { ReactionIcon } from '../../shared/components/InteractionWidgets';
import { AuthorNavbar } from '../../shared/components/AuthorTheme';
import { AnimatedDisclosure } from '../../shared/components/AnimatedDisclosure';
import { AnimatedMenu as Menu } from '../../shared/components/AnimatedMenu';
import { AnimatedModal } from '../../shared/components/AnimatedModal';
import { TagsInput } from '@mantine/core';
import { navigationLabels } from '../../shared/components/navigation';
import React, { useState, useMemo, useRef, useEffect, useId } from 'react';
import { LayoutGroup, motion, useReducedMotion } from 'motion/react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthStore } from '../auth/useAuthStore';
import { writeAuthorContext } from '../author-ide/author-context';
import { createNovel, listGenres, listMyNovels, NOVEL_SYNOPSIS_MIN, NOVEL_TITLE_MAX } from '../novels/novel-api';
import { sortProjects, type ProjectSort } from './project-sorting';
import type { Novel, NovelStatus } from '../novels/novel-types';
import './author-projects.css';

function ProjectPin({ title, active, onClick }: { title: string; active: boolean; onClick: () => void }) {
  return <button type="button" className="sc-project-pin" aria-pressed={active} aria-label={`${active ? 'Bỏ ghim' : 'Ghim'} ${title}`} title={active ? 'Bỏ ghim' : 'Ghim lên đầu'} onClick={onClick}><ReactionIcon icon="push_pin" active={active} /></button>;
}

export function AuthorProjectsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const user = useAuthStore((state: any) => state.user);
  const reduce = useReducedMotion();
  const statusGroupId = useId();
  const viewGroupId = useId();

  // Search & Filter State
  const filters = useUrlFilters({ q: '', status: 'ALL' as 'ALL' | 'ONGOING' | 'COMPLETED' | 'DRAFT', sort: 'updated' as ProjectSort, genre: 'ALL', pinned: false as boolean }, { status: ['ALL','ONGOING','COMPLETED','DRAFT'], sort: ['updated','created-desc','created-asc','title-asc','title-desc','views','chapters'] });
  const [searchQuery, setSearchQuery] = filters.field('q');
  const [selectedStatusTab, setSelectedStatusTab] = filters.field('status');
  const [sortOrder, setSortOrder] = filters.field('sort');
  const [selectedGenre, setSelectedGenre] = filters.field('genre');
  const [onlyPinned, setOnlyPinned] = filters.field('pinned');
  const [viewMode, setViewMode] = useWorkspacePreference<'grid' | 'list'>('project-view', 'grid', (v): v is 'grid' | 'list' => v === 'grid' || v === 'list');
  const secondaryFilterCount = (selectedGenre !== 'ALL' ? 1 : 0) + (onlyPinned ? 1 : 0);
  // Start expanded when a restored URL already applies one of the collapsed filters.
  const [moreFiltersOpen, setMoreFiltersOpen] = useState(() => secondaryFilterCount > 0);
  const moreFiltersId = useId();
  const [pinnedIds, setPinnedIds] = useWorkspacePreference<string[]>('pinned-projects', [], stringArray);
  const [recentIds] = useWorkspacePreference<string[]>('recent-projects', [], stringArray);
  const togglePin = (id: string) => setPinnedIds(ids => ids.includes(id) ? ids.filter(item => item !== id) : [id, ...ids].slice(0, 200));
  const [previewId, setPreviewId] = useState<string | null>(null);

  // Modal State for New Project
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [showProjectValidation, setShowProjectValidation] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newGenres, setNewGenres] = useState<string[]>([]);
  const [newSynopsis, setNewSynopsis] = useState('');
  const [newCoverUrl, setNewCoverUrl] = useState('');
  const [coverToCrop, setCoverToCrop] = useState<File | null>(null);
  const [coverSource, setCoverSource] = useState<File | null>(null);
  useEffect(() => { if (!createModalOpen) setCoverToCrop(null); }, [createModalOpen]);
  const [isCoverDragging, setIsCoverDragging] = useState(false);

  const coverInputRef = useRef<HTMLInputElement>(null);

  // Toast State
  const { showToast } = useToast();

  // Queries
  const projectsQuery = useQuery({
    queryKey: ['author-projects', user?.userId],
    queryFn: () => listMyNovels()
  });
  useListScroll(!projectsQuery.isPending);
  const genresQuery = useQuery({ queryKey: ['novel-genres'], queryFn: listGenres });
  const genres = genresQuery.data ?? [];

  const projects: Novel[] = projectsQuery.data ?? [];
  const updated = useUpdatedItems(projectsQuery.data?.map(project => ({ id: project.novelId, version: [project.updatedAt, project.status, project.title, project.chaptersCount, project.coverImageUrl, project.serialStatus].join('|') })));

  // Filtered Projects
  const filteredProjects = useMemo(() => {
    return sortProjects(projects.filter((project) => {
      if (onlyPinned && !pinnedIds.includes(project.novelId)) return false;
      // 1. Text Search
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchTitle = project.title.toLowerCase().includes(q);
        const matchSynopsis = (project.synopsis || '').toLowerCase().includes(q);
        if (!matchTitle && !matchSynopsis) return false;
      }

      // 2. Status Tab Filter
      if (selectedStatusTab === 'DRAFT') {
        if (project.status !== 'DRAFT') return false;
      } else if (selectedStatusTab === 'COMPLETED') {
        if (project.serialStatus !== 'COMPLETED') return false;
      } else if (selectedStatusTab === 'ONGOING') {
        if (project.status === 'DRAFT' || project.serialStatus === 'COMPLETED') return false;
      }

      // 3. Genre Filter
      if (selectedGenre !== 'ALL') {
        if (project.genre !== selectedGenre && !project.genres?.includes(selectedGenre)) return false;
      }

      return true;
    }), sortOrder).sort((a, b) => Number(pinnedIds.includes(b.novelId)) - Number(pinnedIds.includes(a.novelId)));
  }, [projects, searchQuery, selectedStatusTab, selectedGenre, sortOrder, pinnedIds, onlyPinned]);

  // Status Counts for Pills
  const counts = useMemo(() => {
    let writing = 0;
    let completed = 0;
    let draft = 0;

    for (const p of projects) {
      if (p.status === 'DRAFT') {
        draft++;
      } else if (p.serialStatus === 'COMPLETED') {
        completed++;
      } else {
        writing++;
      }
    }

    return {
      all: projects.length,
      writing,
      completed,
      draft
    };
  }, [projects]);

  // Statistics across all projects
  const totalReads = useMemo(() => {
    return projects.reduce((sum, p) => sum + (p.viewsCount ?? 0), 0);
  }, [projects]);

  // UI walkthrough (UI-7): the card is "published chapters", so count only those.
  const publishedChapters = useMemo(() => {
    return projects.reduce((sum, p) => sum + (p.publishedChaptersCount ?? 0), 0);
  }, [projects]);

  // Create Project Mutation
  const coverUpload = useMutation({
    mutationFn: async ({ file, cropped }: { file: File; cropped?: boolean }) => uploadImage(cropped ? file : await prepareCoverImage(file)),
    onSuccess: (url, input) => { setNewCoverUrl(url); if (!input.cropped) setCoverSource(input.file); }
  });
  const createProjectMutation = useMutation({
    mutationFn: async () => {
      const trimmedTitle = newTitle.trim();

      const cleanedGenres = newGenres.map((g) => g.trim()).filter(Boolean);
      const novel = await createNovel({
        title: trimmedTitle,
        synopsis: newSynopsis.trim(),
        genre: cleanedGenres[0] || undefined,
        genres: cleanedGenres.length ? cleanedGenres : undefined,
        tags: [],
        coverImageUrl: newCoverUrl.trim() || null
      });

      return novel;
    },
    onSuccess: async (novel: Novel) => {
      writeAuthorContext(user?.userId ?? '', { novelId: novel.novelId, chapterId: '' });
      await queryClient.invalidateQueries({ queryKey: ['author-projects'] });
      await queryClient.invalidateQueries({ queryKey: ['novel-genres'] });
      setCreateModalOpen(false);
      setShowProjectValidation(false);
      setNewTitle('');
      setNewGenres([]);
      setNewSynopsis('');
      setNewCoverUrl('');
      setCoverSource(null);
      showToast('Đã tạo tác phẩm mới thành công!');
      navigate(managedNovelHref('/author/novels/:novelId', novel));
    }
  });
  const titleError = newTitle.trim().length < 2 ? 'Vui lòng nhập tên tác phẩm (tối thiểu 2 ký tự).'
    : newTitle.trim().length > NOVEL_TITLE_MAX ? `Tên tác phẩm tối đa ${NOVEL_TITLE_MAX} ký tự.` : '';
  const synopsisError = newSynopsis.trim().length < NOVEL_SYNOPSIS_MIN
    ? `Giới thiệu cần ít nhất ${NOVEL_SYNOPSIS_MIN} ký tự.` : '';
  const createError = createProjectMutation.isError ? getApiErrorMessage(createProjectMutation.error, {
    operation: 'novel.create', fallback: 'Chưa tạo được tác phẩm. Vui lòng kiểm tra thông tin và thử lại.'
  }) : null;
  const coverError = coverUpload.isError && !coverToCrop && !coverUpload.variables?.cropped
    ? getCoverErrorMessage(coverUpload.error) : null;

  // UI walkthrough (UI-3): "Viết tiếp" opens the chapter the author edited last, not the chapter
  // remembered in this browser (which could be an old one) or the first chapter.
  const openIde = (novelId: string) => {
    const project = projects.find(item => item.novelId === novelId);
    navigate(studioHref(project ?? { novelId }, project?.latestChapter ?? undefined));
  };
  const selectCover = (file: File) => {
    if (coverUpload.isPending || createProjectMutation.isPending) return;
    setCoverToCrop(null); coverUpload.mutate({ file });
  };

  return (
    <div className="min-h-screen bg-surface font-body-md text-stone-800 antialiased selection:bg-primary-100 selection:text-primary-900 flex flex-col">
      {/* ──────────────────────────────────────────
          1. Fixed Top Header Navigation Bar
         ────────────────────────────────────────── */}
      <AuthorNavbar />

      {/* ──────────────────────────────────────────
          2. Main Body Container
         ────────────────────────────────────────── */}
      <main className="w-full flex-1 pt-0 pb-16">
        <div className="max-w-7xl mx-auto px-4 lg:px-8 py-6 flex flex-col gap-6">
          {/* Page Header & Main Title */}
          {/* C04: title and create button share one row on phones too, so the first work stays above the fold. */}
          <header className="flex flex-row items-center md:items-end justify-between gap-3 md:gap-4">
            <div className="flex flex-col gap-1">
              <h1 className="font-headline-sm text-2xl md:text-3xl font-bold text-stone-900 tracking-tight">
                {navigationLabels.authorHome}
              </h1>
            </div>

            {/* Quick Action Button */}
            <div className="flex items-center gap-2">
              <button
                type="button"
                data-workspace-create onClick={() => setCreateModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-primary-600 hover:bg-primary-700 text-white font-label-md text-meta font-semibold shadow-2xs transition-all transform  cursor-pointer"
              >
                <span className="material-symbols-outlined text-[18px]">add_circle</span>
                <span>Tạo tác phẩm mới</span>
              </button>
            </div>
          </header>

          {/* Compact Overview Statistics (3 Cards, Single Row). C04: phones keep the single row with smaller cards. */}
          <section className="grid grid-cols-3 gap-2 md:gap-4" aria-label="Tổng quan tác phẩm">
            {/* Card 1: Tổng tác phẩm */}
            <div className="bg-surface-container-lowest rounded-xl p-4 max-md:p-2.5 shadow-2xs border border-stone-200/80 flex items-center justify-between min-w-0">
              <div className="flex flex-col gap-1 min-w-0">
                <span className="text-form-label text-stone-500 max-md:text-[12px] max-md:leading-4">
                  Tổng tác phẩm
                </span>
                <span className="font-headline-sm text-2xl max-md:text-xl font-bold text-stone-900 leading-none">
                  <AnimatedNumber value={counts.all} ready={Boolean(projectsQuery.data)} />
                </span>
              </div>
              <div className="hidden md:flex w-10 h-10 rounded-xl bg-primary-600/10 items-center justify-center text-primary-600 shrink-0">
                <span className="material-symbols-outlined text-[22px]" aria-hidden="true">auto_stories</span>
              </div>
            </div>

            {/* Card 2: Tổng lượt đọc */}
            <div className="bg-surface-container-lowest rounded-xl p-4 max-md:p-2.5 shadow-2xs border border-stone-200/80 flex items-center justify-between min-w-0">
              <div className="flex flex-col gap-1 min-w-0">
                <span className="text-form-label text-stone-500 max-md:text-[12px] max-md:leading-4">
                  Tổng lượt đọc
                </span>
                <span className="font-headline-sm text-2xl max-md:text-xl font-bold text-stone-900 leading-none">
                  <AnimatedNumber value={totalReads} ready={Boolean(projectsQuery.data)} format={value => value >= 1000 ? `${(value / 1000).toFixed(1)}K` : String(value)} />
                </span>
              </div>
              <div className="hidden md:flex w-10 h-10 rounded-xl bg-primary-50 items-center justify-center text-primary-600 shrink-0">
                <span className="material-symbols-outlined text-[22px]" aria-hidden="true">visibility</span>
              </div>
            </div>

            {/* Card 3: Chương đã xuất bản */}
            <div className="bg-surface-container-lowest rounded-xl p-4 max-md:p-2.5 shadow-2xs border border-stone-200/80 flex items-center justify-between min-w-0">
              <div className="flex flex-col gap-1 min-w-0">
                <span className="text-form-label text-stone-500 max-md:text-[12px] max-md:leading-4">
                  Chương đã xuất bản
                </span>
                <span className="font-headline-sm text-2xl max-md:text-xl font-bold text-stone-900 leading-none">
                  <AnimatedNumber value={publishedChapters} ready={Boolean(projectsQuery.data)} />
                </span>
              </div>
              <div className="hidden md:flex w-10 h-10 rounded-xl bg-stone-100 items-center justify-center text-stone-700 shrink-0">
                <span className="material-symbols-outlined text-[22px]" aria-hidden="true">history_edu</span>
              </div>
            </div>
          </section>

          {/* Main Section: Tác phẩm của tôi */}
          <section className="sc-project-library flex flex-col gap-3">
            {/* Section Header with Count Badge */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold text-stone-900">Tác phẩm của tôi</h2>
                <span className="px-2.5 py-0.5 rounded-full bg-stone-200/80 text-stone-700 text-meta font-semibold">
                  {filteredProjects.length} tác phẩm
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <label htmlFor="project-sort" className="text-form-label text-stone-500">Sắp xếp</label>
                <select id="project-sort" value={sortOrder} onChange={event => setSortOrder(event.target.value as ProjectSort)} className="bg-surface-container-lowest border border-stone-200 rounded-lg px-3 py-2 text-body text-stone-700">
                  <option value="updated">Mới cập nhật</option>
                  <option value="created-desc">Mới tạo</option>
                  <option value="created-asc">Tạo lâu nhất</option>
                  <option value="title-asc">Tên A–Z</option>
                  <option value="title-desc">Tên Z–A</option>
                  <option value="views">Lượt đọc nhiều nhất</option>
                  <option value="chapters">Số chương nhiều nhất</option>
                </select>
              </div>
            </div>

            {/* Filter Toolbar Row */}
            <div className="bg-surface-container-lowest rounded-xl px-3 py-2.5 shadow-2xs border border-stone-200/80 flex flex-col md:flex-row items-stretch md:items-center justify-between gap-3">
              {/* Search Input */}
              <div className="relative flex-1 min-w-[220px]">
                <span className="material-symbols-outlined absolute left-3 top-1/2 -translate-y-1/2 text-stone-400 text-[18px]">
                  search
                </span>
                <input
                  type="text"
                  aria-label="Tìm kiếm tác phẩm"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  data-workspace-search placeholder="Tìm kiếm tác phẩm theo tên..."
                  className="w-full pl-9 pr-3 py-1.5 rounded-lg bg-stone-50/80 text-meta text-stone-900 placeholder:text-stone-400 border border-stone-200/80 focus:outline-none focus:bg-surface-container-lowest focus:border-primary-600 focus:ring-1 focus:ring-primary-600 transition-colors"
                />
              </div>

              {/* Filters & View Mode */}
              <div className="flex flex-wrap items-center gap-2.5 min-w-0 max-w-full">
                {/* Status Segmented Buttons */}
                <LayoutGroup id={statusGroupId}>
                  <div className="sc-filter-tabs flex items-center bg-stone-100 p-0.5 rounded-lg text-meta font-medium">
                    {(
                      [
                        ['ALL', `Tất cả (${counts.all})`],
                        ['ONGOING', `Đang sáng tác (${counts.writing})`],
                        ['COMPLETED', `Hoàn thành (${counts.completed})`],
                        ['DRAFT', `Bản nháp (${counts.draft})`],
                      ] as const
                    ).map(([value, label]) => {
                      const active = selectedStatusTab === value;
                      return (
                        <button
                          key={value}
                          type="button"
                          aria-pressed={active}
                          onClick={() => setSelectedStatusTab(value)}
                          className={`relative z-10 px-3 py-1 rounded-md transition-colors cursor-pointer ${
                            active ? 'text-on-primary font-semibold' : 'text-stone-600 hover:text-stone-900'
                          }`}
                        >
                          {active && (
                            <motion.span
                              layoutId="author-projects-status-pill"
                              aria-hidden="true"
                              className="absolute inset-0 -z-10 rounded-md bg-primary-600 shadow-xs"
                              transition={{ duration: reduce ? 0 : 0.18, ease: [0.22, 1, 0.36, 1] }}
                            />
                          )}
                          {label}
                        </button>
                      );
                    })}
                  </div>
                </LayoutGroup>

                {/* C04: on phones genre, view mode and the saved/pinned options sit behind one toggle. */}
                <button
                  type="button"
                  className="md:hidden inline-flex items-center gap-1 min-h-[32px] px-2.5 rounded-lg border border-stone-200/80 bg-stone-50/80 text-meta font-medium text-stone-700"
                  aria-expanded={moreFiltersOpen}
                  aria-controls={moreFiltersId}
                  onClick={() => setMoreFiltersOpen(open => !open)}
                >
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">tune</span>
                  <span>Bộ lọc khác{secondaryFilterCount ? ` (${secondaryFilterCount})` : ''}</span>
                </button>
                <div id={moreFiltersId} className={`${moreFiltersOpen ? 'flex' : 'hidden'} md:contents flex-wrap items-center gap-2.5`}>
                {/* Genre Dropdown */}
                <div className="relative">
                  <select
                    aria-label="Lọc theo thể loại"
                    value={selectedGenre}
                    onChange={(e) => setSelectedGenre(e.target.value)}
                    className="appearance-none bg-stone-50/80 hover:bg-stone-50 border border-stone-200/80 text-stone-700 text-meta py-1.5 pl-3 pr-7 rounded-lg focus:outline-none focus:border-primary-600 cursor-pointer transition-colors"
                  >
                    <option value="ALL">Tất cả thể loại</option>
                    {genres.map((genre) => (
                      <option key={genre} value={genre}>
                        {genre}
                      </option>
                    ))}
                  </select>
                </div>

                {/* View Mode Toggle */}
                <LayoutGroup id={viewGroupId}>
                  <div className="flex items-center bg-stone-100 p-0.5 rounded-lg">
                    {(
                      [
                        ['grid', 'grid_view', 'Lưới'],
                        ['list', 'view_list', 'Danh sách'],
                      ] as const
                    ).map(([mode, icon, title]) => {
                      const active = viewMode === mode;
                      return (
                        <button
                          key={mode}
                          type="button"
                          aria-pressed={active}
                          aria-label={`Chế độ hiển thị ${title}`}
                          onClick={() => setViewMode(mode)}
                          className={`relative z-10 p-1 rounded-md cursor-pointer transition-colors ${
                            active ? 'text-primary-600' : 'text-stone-400 hover:text-stone-700'
                          }`}
                          title={title}
                        >
                          {active && (
                            <motion.span
                              layoutId="author-projects-view-pill"
                              aria-hidden="true"
                              className="absolute inset-0 -z-10 rounded-md bg-surface-container-lowest shadow-xs"
                              transition={{ duration: reduce ? 0 : 0.16, ease: [0.22, 1, 0.36, 1] }}
                            />
                          )}
                          <span className="material-symbols-outlined text-[18px]">{icon}</span>
                        </button>
                      );
                    })}
                  </div>
                </LayoutGroup>
                </div>
              </div>
            </div>

            <div className={`sc-project-library-options${moreFiltersOpen ? '' : ' max-md:hidden'}`}>
              <label className="text-meta"><input type="checkbox" checked={onlyPinned} onChange={e => setOnlyPinned(e.target.checked)} /> Chỉ tác phẩm đã ghim</label>
              <FilterPresets name="author-projects" fields={['q', 'status', 'sort', 'genre', 'pinned']} presentation="popover" />
              {recentIds.some(id => projects.some(p => p.novelId === id)) && (
                <AnimatedDisclosure className="sc-filter-presets" summary={<span>Vừa làm việc</span>}>
                  <div className="sc-workspace-row">
                    {recentIds.map(id => projects.find(p => p.novelId === id)).filter((p): p is Novel => Boolean(p)).slice(0, 5).map(project => (
                      <Link className="sc-workspace-button" key={project.novelId} to={managedNovelHref('/author/novels/:novelId', project)}>{project.title}</Link>
                    ))}
                  </div>
                </AnimatedDisclosure>
              )}
            </div>
            <ActiveFilterChips items={[
              ...(onlyPinned ? [{ id: 'pinned', label: 'Đã ghim', onRemove: () => setOnlyPinned(false) }] : []),
              ...(searchQuery.trim() ? [{ id: 'q', label: `Tìm: ${searchQuery.trim()}`, onRemove: () => setSearchQuery('') }] : []),
              ...(selectedStatusTab !== 'ALL' ? [{ id: 'status', label: selectedStatusTab === 'DRAFT' ? 'Bản nháp' : selectedStatusTab === 'COMPLETED' ? 'Hoàn thành' : 'Đang sáng tác', onRemove: () => setSelectedStatusTab('ALL') }] : []),
              ...(selectedGenre !== 'ALL' ? [{ id: 'genre', label: `Thể loại: ${selectedGenre}`, onRemove: () => setSelectedGenre('ALL') }] : [])
            ]} />
            {/* Loading / Error States */}
            {projectsQuery.isLoading && (
              <LoadingState label="Đang tải danh sách tác phẩm…" variant="cards" />
            )}

            {projectsQuery.isError && (
              <div className="p-8 bg-surface-container-lowest rounded-xl border border-rose-200 flex flex-col items-center justify-center gap-2 text-center">
                <span className="material-symbols-outlined text-rose-500 text-3xl">error</span>
                <p className="text-meta font-semibold text-stone-800">Không thể tải danh sách tác phẩm</p>
                <button
                  type="button"
                  onClick={() => projectsQuery.refetch()}
                  className="mt-2 px-3 py-1 rounded-lg bg-stone-100 hover:bg-stone-200 text-meta font-medium text-stone-700"
                >
                  Thử lại
                </button>
              </div>
            )}

            <ResultsSurface identity={[searchQuery, selectedStatusTab, selectedGenre, sortOrder, projectsQuery.dataUpdatedAt].join('|')} retain={Boolean(searchQuery.trim() || selectedStatusTab !== 'ALL' || selectedGenre !== 'ALL')} busy={projectsQuery.isFetching}>
            {/* Empty State */}
            {!projectsQuery.isLoading && !projectsQuery.isError && filteredProjects.length === 0 && (
              <SuggestionReveal><div className="p-12 bg-surface-container-lowest rounded-xl border border-stone-200/80 flex flex-col items-center justify-center text-center gap-3">
                <div className="w-12 h-12 rounded-full bg-stone-100 flex items-center justify-center text-stone-400">
                  <span className="material-symbols-outlined text-[28px]">menu_book</span>
                </div>
                <div className="flex flex-col gap-1 max-w-sm">
                  <h3 className="text-body font-bold text-stone-900">Chưa có tác phẩm phù hợp</h3>
                  <p className="text-meta text-stone-500">
                    {searchQuery.trim()
                      ? 'Không tìm thấy tác phẩm nào khớp với từ khóa tìm kiếm.'
                      : 'Tạo tác phẩm đầu tiên.'}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setCreateModalOpen(true)}
                  className="mt-1 px-4 py-2 rounded-lg bg-primary-600 hover:bg-primary-700 text-white text-meta font-semibold shadow-2xs transition-colors cursor-pointer"
                >
                  Tạo tác phẩm đầu tiên
                </button>
              </div></SuggestionReveal>
            )}

            {/* Novel Cards: Grid View (Strict 3 columns on desktop) */}
            <ProjectLayout>
            {viewMode === 'grid' && (
              <AnimatedCollection key="grid" className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 lg:gap-4">
                {filteredProjects.map((project) => {
                  const cover = project.coverImageUrl;
                  const readsFormatted = (project.viewsCount ?? 0).toLocaleString('vi-VN');

                  return (
                    <ProjectMotionCard id={project.novelId}
                      key={project.novelId}
                      className={`sc-novel-card bg-surface-container-lowest rounded-xl p-3.5 shadow-2xs hover:shadow-sm border border-stone-200/90 transition-all flex flex-col justify-between h-full group ${updated.has(project.novelId) ? 'sc-item-updated' : ''}`}
                    >
                      <div className="flex gap-3.5 items-start">
                        {/* Left: Compact vertical novel cover (approx 96px wide, fixed 2:3 aspect ratio) */}
                        <Link
                          to={managedNovelHref('/author/novels/:novelId', project)}
                          className="sc-cover-hover relative w-[96px] shrink-0 aspect-[2/3] rounded-lg overflow-hidden bg-stone-100 border border-stone-200/70 block group-hover:opacity-95 transition-opacity"
                        >
                          {cover ? <LoadedImage src={cover} alt={project.title} className="w-full h-full object-cover  transition-transform duration-300" /> : <span className="flex h-full items-center justify-center p-2 text-center text-meta text-stone-500">{project.title}</span>}
                        </Link>

                        {/* Right: Novel Info (Title, Status, Genre, Stats, Updated time) */}
                        <div className="flex flex-col flex-1 min-w-0 justify-between self-stretch py-0.5">
                          <div>
                            {/* C09: a short genre wraps beside the badge instead of being cut ("Trinh th..."). */}
                            <div className="flex flex-wrap items-center justify-between gap-1 mb-1">
                              <span className="text-meta font-medium text-stone-500 min-w-0 [overflow-wrap:anywhere]">
                                {project.genre || 'Chưa phân loại'}
                              </span>
                              <div className="flex items-center gap-1 shrink-0">
                                <AuthorNovelStatusBadge status={project.status} serialStatus={project.serialStatus} />
                                <ProjectPin title={project.title} active={pinnedIds.includes(project.novelId)} onClick={() => togglePin(project.novelId)} />
                              </div>
                            </div>

                            {/* Novel Title: Prominently, up to 2 lines */}
                            <Link
                              to={managedNovelHref('/author/novels/:novelId', project)}
                              className="text-body font-bold text-stone-900 line-clamp-2 leading-snug group-hover:text-primary-600 transition-colors"
                              title={project.title}
                            >
                              {project.title}
                            </Link>

                          </div>

                          <div className="mt-2 space-y-1">
                            <div className="flex items-center gap-1.5 text-meta text-stone-600 whitespace-nowrap">
                              <span className="material-symbols-outlined text-[15px] text-primary-600">menu_book</span>
                              <span><strong>{project.chaptersCount || 0}</strong> chương</span>
                              <span className="text-stone-300">•</span>
                              <span className="material-symbols-outlined text-[15px] text-stone-400">visibility</span>
                              <span><strong>{readsFormatted}</strong> đọc</span>
                            </div>

                            <div className="flex items-center gap-1 text-meta text-stone-400">
                              <span className="material-symbols-outlined text-table">update</span>
                              <span className="truncate">{project.latestChapter ? `${chapterShortLabel(project.latestChapter.chapterNumber, project.latestChapter.title)} · Sửa` : 'Cập nhật:'} {formatDateTime(project.latestChapter?.updatedAt ?? project.updatedAt, 'relative')}</span>
                            </div>
                          </div>
                        </div>
                      </div>

                      {/* Bottom Action Footer */}
                      <div className="mt-3.5 pt-2.5 border-t border-stone-100 flex items-center justify-between gap-1.5 relative">
                        <div className="flex items-center gap-1.5 flex-1">
                          {project.serialStatus === 'COMPLETED' ? (
                            <Link
                              to={novelHref({ novelId: project.novelId, novelSlug: project.slug }, '/public')}
                              className="inline-flex items-center justify-center gap-1 flex-1 py-1 px-2.5 rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-700 text-meta font-semibold shadow-2xs transition-colors"
                            >
                              <span className="material-symbols-outlined text-[15px]" aria-hidden="true">visibility</span>
                              <span>Xem tác phẩm</span>
                            </Link>
                          ) : (
                            <button
                              type="button"
                              onClick={() => openIde(project.novelId)}
                              className="inline-flex items-center justify-center gap-1 flex-1 py-1 px-2.5 rounded-lg bg-primary-50 hover:bg-primary-100 border border-primary-200 text-primary-700 text-meta font-semibold transition-colors cursor-pointer"
                            >
                              <span className="material-symbols-outlined text-[15px]" aria-hidden="true">draw</span>
                              <span>Viết tiếp</span>
                            </button>
                          )}

                          <Link
                            to={managedNovelHref('/author/novels/:novelId', project)}
                            className="inline-flex items-center justify-center gap-1 py-1 px-2.5 rounded-lg bg-stone-50 hover:bg-stone-100 text-meta font-medium text-stone-700 border border-stone-200/80 shadow-2xs transition-colors"
                          >
                            <span className="material-symbols-outlined text-[15px]" aria-hidden="true">settings</span>
                            <span>Quản lý</span>
                          </Link>
                        </div>

                        {/* Three-dot overflow menu */}
                        <Menu position="bottom-end">
                          <Menu.Target>
                            <button
                              type="button"
                              className="p-1 rounded-lg text-stone-400 hover:text-stone-700 hover:bg-stone-100 transition-colors cursor-pointer"
                              title="Thêm thao tác"
                              aria-label={`Thêm thao tác ${project.title}`}
                            >
                              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">more_vert</span>
                            </button>
                          </Menu.Target>
                          <Menu.Dropdown>
                            <Menu.Item
                              leftSection={<span className="material-symbols-outlined text-[16px] text-stone-500" aria-hidden="true">preview</span>}
                              onClick={() => setPreviewId(project.novelId)}
                            >
                              Xem nhanh
                            </Menu.Item>
                            <Menu.Item
                              component={Link}
                              to={managedNovelHref('/author/context/:novelId', project)}
                              leftSection={<span className="material-symbols-outlined text-[16px] text-primary-600" aria-hidden="true">menu_book</span>}
                            >
                              Cẩm nang bối cảnh
                            </Menu.Item>
                            <Menu.Item
                              component={Link}
                              to={managedNovelHref('/author/import/:novelId', project)}
                              leftSection={<span className="material-symbols-outlined text-[16px] text-emerald-600" aria-hidden="true">file_upload</span>}
                            >
                              Nhập bản thảo
                            </Menu.Item>
                            <Menu.Item
                              component={Link}
                              to={novelHref({ novelId: project.novelId, novelSlug: project.slug }, '/public')}
                              leftSection={<span className="material-symbols-outlined text-[16px] text-stone-500" aria-hidden="true">visibility</span>}
                            >
                              Xem trang độc giả
                            </Menu.Item>
                          </Menu.Dropdown>
                        </Menu>
                      </div>
                    </ProjectMotionCard>
                  );
                })}
              </AnimatedCollection>
            )}

            {/* Novel Cards: List View */}
            {viewMode === 'list' && (
              <AnimatedCollection key="list" className="bg-surface-container-lowest rounded-xl shadow-2xs border border-stone-200/80 overflow-hidden divide-y divide-stone-100">
                {filteredProjects.map((project) => {
                  const cover = project.coverImageUrl;
                  return (
                    <ProjectMotionCard id={project.novelId} as="div"
                      key={project.novelId}
                      className="p-3.5 hover:bg-stone-50/70 transition-colors flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3"
                    >
                      <div className="flex items-center gap-3.5 min-w-0 flex-1">
                        <Link
                          to={managedNovelHref('/author/novels/:novelId', project)}
                          className="sc-cover-hover relative w-12 aspect-[2/3] shrink-0 rounded overflow-hidden bg-stone-100 border border-stone-200/60 block"
                        >
                          {cover ? <LoadedImage src={cover} alt={project.title} className="w-full h-full object-cover" /> : <span className="flex h-full items-center justify-center text-meta text-stone-500">{project.title.slice(0, 1)}</span>}
                        </Link>
                        <div className="flex flex-col min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <Link
                              to={managedNovelHref('/author/novels/:novelId', project)}
                              className="text-meta font-bold text-stone-900 hover:text-primary-600 truncate transition-colors"
                            >
                              {project.title}
                            </Link>
                            <AuthorNovelStatusBadge status={project.status} serialStatus={project.serialStatus} />
                          </div>
                          <p className="text-meta text-stone-500 font-normal mt-0.5 truncate">
                            {project.genre || 'Chưa phân loại'}
                          </p>
                          <div className="flex items-center gap-2 text-meta text-stone-400 mt-0.5">
                            <span>
                              {project.chaptersCount || 0} chương •{' '}
                              {(project.viewsCount ?? 0).toLocaleString('vi-VN')}{' '}
                              lượt đọc
                            </span>
                            <span>•</span>
                            <span>
                              {project.latestChapter ? `${chapterShortLabel(project.latestChapter.chapterNumber, project.latestChapter.title)} · Sửa` : 'Cập nhật:'} {formatDateTime(project.latestChapter?.updatedAt ?? project.updatedAt, 'relative')}
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 self-end sm:self-auto shrink-0">
                        <ProjectPin title={project.title} active={pinnedIds.includes(project.novelId)} onClick={() => togglePin(project.novelId)} />
                        <button type="button" className="sc-project-pin" aria-label={`Xem nhanh ${project.title}`} title="Xem nhanh tác phẩm" onClick={() => setPreviewId(project.novelId)}><span className="material-symbols-outlined" aria-hidden="true">visibility</span></button>
                        <Link
                          to={managedNovelHref('/author/novels/:novelId', project)}
                          className="inline-flex items-center justify-center px-2.5 py-1 min-h-[32px] rounded-lg bg-stone-50 hover:bg-stone-100 border border-stone-200/80 text-meta font-medium text-stone-700 shadow-2xs transition-colors"
                        >
                          Quản lý
                        </Link>
                        {project.serialStatus === 'COMPLETED' ? (
                          <Link
                            to={novelHref({ novelId: project.novelId, novelSlug: project.slug }, '/public')}
                            className="inline-flex items-center justify-center px-3 py-1 min-h-[32px] rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-700 text-meta font-semibold shadow-2xs transition-colors"
                          >
                            Xem tác phẩm
                          </Link>
                        ) : (
                          <button
                            type="button"
                            onClick={() => openIde(project.novelId)}
                            className="inline-flex items-center justify-center px-3 py-1 min-h-[32px] rounded-lg bg-primary-50 hover:bg-primary-100 border border-primary-200 text-primary-700 text-meta font-semibold transition-colors cursor-pointer"
                          >
                            Viết tiếp
                          </button>
                        )}
                      </div>
                    </ProjectMotionCard>
                  );
                })}
              </AnimatedCollection>
            )}
            </ProjectLayout>
            </ResultsSurface>
          </section>

        </div>
      </main>
      <WorkspacePreview selected={previewId} onSelect={setPreviewId} records={filteredProjects.map(project => ({ id: project.novelId, title: project.title, to: managedNovelHref('/author/novels/:novelId', project), fields: [['Giới thiệu', project.synopsis || 'Chưa có giới thiệu'], ['Thể loại', project.genres?.join(', ') || project.genre || 'Chưa phân loại'], ['Chương', formatNumber(project.chaptersCount ?? 0)], ['Lượt đọc', (project.viewsCount ?? 0).toLocaleString('vi-VN')], ['Cập nhật', formatDateTime(project.latestChapter?.updatedAt ?? project.updatedAt, 'relative')]] }))} />

      {/* ──────────────────────────────────────────
          3. Create Novel Modal Dialog
         ────────────────────────────────────────── */}
      <AnimatedModal
        opened={createModalOpen}
        onClose={() => setCreateModalOpen(false)}
        title="Tạo tác phẩm mới"
        size="md"
        centered
      >
            {/* Modal Form */}
            <form
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                setShowProjectValidation(true);
                if (titleError || synopsisError) {
                  createProjectMutation.reset();
                  e.currentTarget.querySelector<HTMLElement>(titleError ? '#create-novel-title' : '#create-novel-synopsis')?.focus();
                  return;
                }
                if (!coverUpload.isPending && !coverToCrop) createProjectMutation.mutate();
              }}
              className="flex flex-col gap-4"
            >
              {/* Field 1: Tên tác phẩm */}
              <div className="flex flex-col gap-1.5">
                <label htmlFor="create-novel-title" className="text-meta font-bold text-stone-900">
                  Tên tác phẩm <span className="text-red-500">*</span>
                </label>
                <input
                  id="create-novel-title"
                  aria-invalid={Boolean(showProjectValidation && titleError)}
                  aria-describedby="create-novel-title-hint"
                  type="text"
                  required
                  minLength={2}
                  maxLength={NOVEL_TITLE_MAX}
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="Tên tác phẩm"
                  className="w-full px-3.5 py-2.5 rounded-xl bg-surface-container-low text-meta text-stone-900 placeholder:text-stone-400 focus:outline-none focus:ring-1 focus:ring-primary-600 focus:bg-surface-container-lowest border-0 transition-colors"
                />
                <p id="create-novel-title-hint" className={showProjectValidation && titleError ? 'text-meta text-danger' : 'text-meta text-stone-500'}
                  role={showProjectValidation && titleError ? 'alert' : undefined}>
                  {showProjectValidation && titleError ? titleError : 'Tối thiểu 2 ký tự.'}
                </p>
              </div>

              {/* Field 2: Thể loại (accessible TagsInput combobox) */}
              <TagsInput
                label="Thể loại"
                description={genresQuery.isError ? 'Không tải được danh sách thể loại; bạn vẫn có thể nhập thể loại mới.' : 'Chọn hoặc nhập tối đa 5 thể loại.'}
                placeholder="Chọn hoặc nhập thể loại"
                data={genres}
                value={newGenres}
                onChange={setNewGenres}
                maxTags={5}
                maxLength={100}
                clearable
                comboboxProps={{ withinPortal: false }}
              />

              {/* Field 3: Giới thiệu ngắn */}
              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <label htmlFor="create-novel-synopsis" className="text-meta font-bold text-stone-900">Giới thiệu ngắn</label>
                  <span className="text-meta text-stone-400 font-normal">Tối thiểu {NOVEL_SYNOPSIS_MIN} ký tự · {formatNumber(newSynopsis.trim().length)}/{formatNumber(NOVEL_SYNOPSIS_MIN)}</span>
                </div>
                <textarea
                  id="create-novel-synopsis"
                  aria-invalid={Boolean(showProjectValidation && synopsisError)}
                  aria-describedby={showProjectValidation && synopsisError ? 'create-novel-synopsis-error' : undefined}
                  rows={5}
                  value={newSynopsis}
                  onChange={(e) => setNewSynopsis(e.target.value)}
                  placeholder="Giới thiệu tác phẩm"
                  className="w-full px-3.5 py-2.5 rounded-xl bg-surface-container-low text-meta text-stone-900 placeholder:text-stone-400 focus:outline-none focus:ring-1 focus:ring-primary-600 focus:bg-surface-container-lowest border-0 resize-none transition-colors leading-relaxed"
                />
                {showProjectValidation && synopsisError && <p id="create-novel-synopsis-error" className="text-meta text-danger" role="alert">{synopsisError}</p>}
              </div>

              {/* Field 4: Ảnh bìa tác phẩm */}
              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <label className="text-meta font-bold text-stone-900">Ảnh bìa tác phẩm</label>
                  <span className="text-meta text-stone-400 font-normal">Tùy chọn</span>
                </div>
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setIsCoverDragging(true);
                  }}
                  onDragLeave={() => setIsCoverDragging(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setIsCoverDragging(false);
                    const file = e.dataTransfer.files?.[0];
                    if (file && file.type.startsWith('image/')) {
                      selectCover(file);
                    }
                  }}
                  className={`rounded-xl p-3 flex items-center justify-between gap-3 transition-colors ${
                    isCoverDragging
                      ? 'bg-primary-100 border-2 border-dashed border-primary-600'
                      : 'bg-surface-container-low border border-transparent'
                  }`}
                >
                  <div className="flex items-center gap-3 overflow-hidden">
                    <div className="w-12 h-12 rounded-lg bg-surface-container text-primary-600 flex items-center justify-center shrink-0 overflow-hidden">
                      {newCoverUrl ? (
                        <ImageLightbox src={newCoverUrl} alt="Ảnh bìa tác phẩm" className="sc-image-preview-fill"><LoadedImage src={newCoverUrl} alt="Cover Preview" className="w-full h-full object-cover" /></ImageLightbox>
                      ) : (
                        <span className="material-symbols-outlined text-[24px]">photo_library</span>
                      )}
                    </div>
                    <div className="min-w-0">
                      <p className="text-meta font-semibold text-stone-800 truncate">
                        {coverUpload.isPending ? 'Đang tải ảnh…' : newCoverUrl ? 'Đã chọn ảnh bìa' : 'Kéo thả ảnh hoặc tải lên'}
                      </p>
                      <p className="text-meta text-stone-500 truncate">
                        Hỗ trợ: JPG, PNG, WEBP (Tỷ lệ gợi ý 2:3)
                      </p>
                    </div>
                  </div>

                  <input
                    type="file"
                    ref={coverInputRef}
                    accept="image/jpeg,image/png,image/webp"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) {
                        selectCover(file);
                      }
                      e.target.value = '';
                    }}
                  />
                  <div className="flex items-center gap-1.5 shrink-0">
                    {newCoverUrl && (
                      <button
                        type="button"
                        aria-label="Xóa ảnh bìa"
                        onClick={() => { setNewCoverUrl(''); setCoverSource(null); setCoverToCrop(null); }}
                        disabled={coverUpload.isPending}
                        title="Xóa ảnh"
                        className="p-1 rounded text-stone-400 hover:text-rose-500 hover:bg-stone-200/50 transition cursor-pointer"
                      >
                        <span className="material-symbols-outlined text-[16px]">delete</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => coverInputRef.current?.click()}
                      disabled={coverUpload.isPending || createProjectMutation.isPending}
                      className="px-3.5 py-1.5 rounded-lg bg-surface-container-lowest hover:bg-stone-50 border border-stone-200/80 text-stone-700 text-meta font-medium shadow-2xs transition-colors cursor-pointer"
                    >
                      Chọn ảnh
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-meta text-stone-500">Ảnh lớn tự căn giữa về khung 600 × 900. Có thể chỉnh vùng cắt nếu cần.</p>
                  {coverSource && !coverToCrop && <button type="button" className="sc-workspace-button" disabled={coverUpload.isPending} onClick={() => setCoverToCrop(coverSource)}>Cắt ảnh</button>}
                </div>
              </div>

              {coverToCrop && <CoverCropEditor file={coverToCrop} onCancel={() => setCoverToCrop(null)} onConfirm={async file => { await coverUpload.mutateAsync({ file, cropped: true }); setCoverToCrop(null); }} />}
              {coverError && <p className="text-meta text-danger" role="alert">{coverError}</p>}
              {createError && <p className="text-meta text-danger" role="alert">{createError}</p>}
              {/* Info Notice Box */}
              <div className="rounded-xl bg-primary-50 p-2.5 flex items-start gap-2.5">
                <span className="material-symbols-outlined text-primary-600 text-[18px] shrink-0 mt-0.5">
                  info
                </span>
                <p className="text-meta text-stone-800 leading-relaxed">
                  Tác phẩm mới sẽ được lưu dưới dạng bản nháp riêng tư. Bạn có thể thay đổi trạng thái sau.
                </p>
              </div>

              {/* Modal Actions */}
              <div className="flex items-center justify-end gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => setCreateModalOpen(false)}
                  className="px-4 py-2 rounded-lg bg-surface-container-low hover:bg-surface-container text-stone-700 font-semibold text-meta cursor-pointer transition-colors"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={createProjectMutation.isPending || coverUpload.isPending || !!coverToCrop}
                  className="px-5 py-2 rounded-lg bg-primary-600 hover:bg-primary-700 disabled:opacity-50 text-white font-semibold text-meta shadow-2xs transition-colors cursor-pointer flex items-center gap-1.5"
                >
                  {createProjectMutation.isPending && (
                    <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                  )}
                  <span>Tạo tác phẩm</span>
                </button>
              </div>
            </form>
      </AnimatedModal>

      {/* ──────────────────────────────────────────
          Toast Notification
         ────────────────────────────────────────── */}
    </div>
  );
}
