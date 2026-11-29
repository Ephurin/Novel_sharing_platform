import { novelHref } from '../../shared/routes';
import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { apiClient, type ApiEnvelope } from '../../shared/api/api-client';
import { HomeNovelCover } from './HomeNovelCover';
import type { ReaderNovel } from './reader-api';

type FeaturedFeed = {
  items: Array<ReaderNovel & { placementId: string; endsAt: string }>;
  refreshInMs: number | null;
};

const SELECTIONS_PER_PAGE = 2;

export function FeaturedSelectionsShelf({ catalogPath }: { catalogPath: string }) {
  const [observedAt, setObservedAt] = useState(Date.now);
  const [page, setPage] = useState(0);
  const { data, dataUpdatedAt, refetch, isError } = useQuery({
    queryKey: ['featured-selections'],
    queryFn: async ({ signal }) => (await apiClient.get<ApiEnvelope<FeaturedFeed>>(
      '/reading/featured-selections', { signal })).data.data,
    refetchInterval: 30_000,
    retry: false
  });
  useEffect(() => {
    if (data?.refreshInMs == null) return;
    const timer = window.setTimeout(() => {
      setObservedAt(Date.now());
      void refetch();
    }, Math.max(20, dataUpdatedAt + data.refreshInMs - Date.now()));
    return () => window.clearTimeout(timer);
  }, [data?.refreshInMs, dataUpdatedAt, refetch]);
  const items = isError ? [] : (data?.items ?? []).filter(item =>
    Date.parse(item.endsAt) > Math.max(observedAt, dataUpdatedAt));
  const pageCount = Math.max(1, Math.ceil(items.length / SELECTIONS_PER_PAGE));
  const activePage = Math.min(page, pageCount - 1);

  useEffect(() => {
    setPage(previous => Math.min(previous, pageCount - 1));
  }, [pageCount]);

  if (!items.length) return null;

  const first = activePage * SELECTIONS_PER_PAGE;
  const visibleItems = items.slice(first, first + SELECTIONS_PER_PAGE);

  return (
    <section className="sc-home-panel sc-home-section sc-home-selections" aria-labelledby="featured-selections-title">
      <div className="sc-home-sec-head">
        <div className="sc-home-sec-left">
          <span className="material-symbols-outlined sc-home-sec-icon" aria-hidden="true">auto_awesome</span>
          <h2 id="featured-selections-title">Tác phẩm được tuyển chọn</h2>
        </div>
      </div>
      <div className="sc-home-selection-grid">
        {visibleItems.map(item => {
          const titleId = `featured-selection-title-${item.placementId}`;
          const genre = item.genres?.[0] || item.genre;
          const synopsis = item.synopsis?.trim();

          return (
            <Link
              key={item.placementId}
              className="sc-home-selection-card"
              to={novelHref(item, catalogPath)}
              aria-labelledby={titleId}
            >
              <span className="sc-home-selection-cover"><HomeNovelCover novel={item} size="card" /></span>
              <div className="sc-home-selection-body">
                <h3 id={titleId}>{item.title}</h3>
                {(item.authorName || genre) && (
                  <div className="sc-home-selection-meta">
                    {item.authorName && <span>{item.authorName}</span>}
                    {genre && <span className="sc-home-selection-genre" translate="no">{genre}</span>}
                  </div>
                )}
                {synopsis && <p className="sc-home-selection-synopsis">{synopsis}</p>}
                <span className="sc-home-selection-cta" aria-hidden="true">
                  Đọc truyện
                  <span className="material-symbols-outlined">arrow_forward</span>
                </span>
              </div>
            </Link>
          );
        })}
      </div>
      {pageCount > 1 && (
        <nav className="sc-home-slider-nav" aria-label="Chuyển trang tuyển chọn">
          <button
            type="button"
            className="sc-home-slider-arrow"
            aria-label="Trang trước"
            onClick={() => setPage((activePage - 1 + pageCount) % pageCount)}
          >
            <span className="material-symbols-outlined" aria-hidden="true">chevron_left</span>
          </button>
          <div className="sc-home-slider-dots" role="group" aria-label="Chọn trang tuyển chọn">
            {Array.from({ length: pageCount }, (_, index) => (
              <button
                key={index}
                type="button"
                className={`sc-home-slider-dot${index === activePage ? ' is-active' : ''}`}
                aria-label={`Trang ${index + 1}`}
                aria-current={index === activePage ? 'page' : undefined}
                onClick={() => setPage(index)}
              />
            ))}
          </div>
          <button
            type="button"
            className="sc-home-slider-arrow"
            aria-label="Trang tiếp theo"
            onClick={() => setPage((activePage + 1) % pageCount)}
          >
            <span className="material-symbols-outlined" aria-hidden="true">chevron_right</span>
          </button>
          <span className="sr-only" role="status">Trang {activePage + 1} trên {pageCount}</span>
        </nav>
      )}
    </section>
  );
}
