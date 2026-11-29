import type { QueryResultRow } from 'pg';
import { env } from '../../core/config/env.js';
import { getPostgresPool } from '../../core/database/postgres.js';
import { readerFollowingSql } from './reader-following.sql.js';
import type { BookmarkEntriesInput, BookmarkEntryInput } from './reading.schemas.js';
import { withPostgresTransaction } from '../../core/database/transaction.js';
import type {
  HistoryListInput,
  ReadingPreferencesInput,
  SearchNovelsInput,
  SyncReadingHistoryInput,
  ReadingBookmarkInput
} from './reading.schemas.js';

const publishedNovel = "n.status = 'PUBLISHED' and n.deleted_at is null";
const publishedChapter = "c.status = 'PUBLISHED' and c.deleted_at is null";

type NovelLocatorSelector = { novelId: string } | { novelSlug: string };
type ChapterLocatorSelector = { chapterId: string } | { novelSlug: string; chapterSlug: string };

export async function findNovelLocator(selector: NovelLocatorSelector) {
  const byId = 'novelId' in selector;
  const result = await getPostgresPool().query<{ novelId: string; novelSlug: string }>(
    `select n.novel_id as "novelId", n.slug as "novelSlug"
     from novels n where ${publishedNovel} and ${byId ? 'n.novel_id = $1' : 'n.novel_id = resolve_novel_slug($1)'}`,
    [byId ? selector.novelId : selector.novelSlug]
  );
  return result.rows[0];
}

export async function findChapterLocator(selector: ChapterLocatorSelector) {
  const byId = 'chapterId' in selector;
  const result = await getPostgresPool().query<{ novelId: string; novelSlug: string; chapterId: string; chapterSlug: string }>(
    `select n.novel_id as "novelId", n.slug as "novelSlug", c.chapter_id as "chapterId", c.slug as "chapterSlug"
     from chapters c join novels n using(novel_id)
     where ${publishedNovel} and ${publishedChapter}
       and ${byId ? 'c.chapter_id = $1' : 'n.novel_id = resolve_novel_slug($1) and c.slug = $2'}`,
    byId ? [selector.chapterId] : [selector.novelSlug, selector.chapterSlug]
  );
  return result.rows[0];
}

function mapPreference(row: QueryResultRow) {
  return {
    fontFamily: row.font_family,
    fontSize: row.font_size,
    background: row.background,
    lineHeight: Number(row.line_height),
    margin: row.margin_size ?? 24,
    textAlign: row.text_align ?? 'LEFT'
  };
}

export function mapNovelSummary(row: QueryResultRow) {
  return {
    novelId: row.novel_id,
    novelSlug: row.slug,
    title: row.title,
    authorId: row.author_id,
    authorPublicKey: row.author_public_key,
    authorName: row.author_name,
    synopsis: row.synopsis,
    coverImageUrl: row.cover_image_url,
    genre: row.genre_name,
    genres: row.genres?.length ? (row.genres as string[]) : row.genre_name ? [row.genre_name as string] : [],
    tags: row.tags ?? [],
    status: row.serial_status,
    // UAT 2026-11-21 round 3 (BUG-007): the reader novel page reads this summary, not /novels/:id.
    ageRating: row.age_rating,
    likesCount: row.likes_count,
    viewsCount: row.views_count,
    chaptersCount: row.published_chapters_count ?? row.chapters_count,
    latestChapter: row.latest_chapter ?? null,
    lastUpdatedAt: row.last_updated_at ?? null,
    updatedAt: row.last_updated_at ?? row.updated_at
  };
}

function mapChapterSummary(row: QueryResultRow) {
  return {
    chapterId: row.chapter_id,
    chapterSlug: row.slug,
    novelId: row.novel_id,
    title: row.title,
    chapterNumber: row.chapter_number,
    wordCount: row.word_count,
    isVip: row.is_vip,
    priceCoins: row.price_coins,
    publishedAt: row.published_at
  };
}

function mapHistory(row: QueryResultRow) {
  return {
    readChapterIds: (row.read_chapter_ids ?? []) as string[],
    novelId: row.novel_id,
    chapterId: row.chapter_id,
    chapterSlug: row.chapter_slug,
    novelSlug: row.novel_slug,
    paragraphIndex: row.paragraph_index,
    pageOffset: row.page_offset === null ? null : Number(row.page_offset),
    readAt: row.read_at,
    novel: {
      title: row.novel_title,
      coverImageUrl: row.cover_image_url
    },
    chapter: {
      title: row.chapter_title,
      chapterNumber: row.chapter_number
    }
  };
}

export async function findOrCreateReadingPreference(userId: string) {
  const result = await getPostgresPool().query(
    `
      insert into reading_preferences (user_id)
      values ($1)
      on conflict (user_id) do update set user_id = excluded.user_id
      returning *
    `,
    [userId]
  );

  return mapPreference(result.rows[0]);
}

export async function updateReadingPreference(userId: string, input: ReadingPreferencesInput) {
  const result = await getPostgresPool().query(
    `
      insert into reading_preferences (user_id, font_family, font_size, background, line_height, margin_size, text_align)
      values ($1, $2, $3, $4, $5, coalesce($6, 24), coalesce($7, 'LEFT'))
      on conflict (user_id) do update
      set font_family = excluded.font_family,
          font_size = excluded.font_size,
          background = excluded.background,
          line_height = excluded.line_height,
          margin_size = coalesce($6, reading_preferences.margin_size),
          text_align = coalesce($7, reading_preferences.text_align),
          updated_at = now()
      returning *
    `,
    [userId, input.fontFamily ?? null, input.fontSize, input.background, input.lineHeight, input.margin ?? null, input.textAlign ?? null]
  );

  return mapPreference(result.rows[0]);
}

export async function findReadingBookmark(userId: string, novelId: string) {
  const result = await getPostgresPool().query(`
    select b.* from reading_position_bookmarks b
    join novels n on n.novel_id = b.novel_id
    join chapters c on c.chapter_id = b.chapter_id and c.novel_id = b.novel_id
    where b.user_id = $1 and b.novel_id = $2
      and n.status = 'PUBLISHED' and n.deleted_at is null
      and c.status = 'PUBLISHED' and c.deleted_at is null
  `, [userId, novelId]);
  const row = result.rows[0];
  return row ? {
    novelId: row.novel_id as string,
    chapterId: row.chapter_id as string,
    paragraphIndex: Number(row.paragraph_index),
    pageOffset: Number(row.page_offset),
    updatedAt: row.updated_at as Date
  } : null;
}

export async function upsertReadingBookmark(userId: string, novelId: string, input: ReadingBookmarkInput) {
  await getPostgresPool().query(`
    insert into reading_position_bookmarks (user_id, novel_id, chapter_id, paragraph_index, page_offset)
    values ($1, $2, $3, $4, $5)
    on conflict (user_id, novel_id) do update set
      chapter_id = excluded.chapter_id,
      paragraph_index = excluded.paragraph_index,
      page_offset = excluded.page_offset,
      updated_at = now()
  `, [userId, novelId, input.chapterId, input.paragraphIndex, input.pageOffset]);
  return findReadingBookmark(userId, novelId);
}

export async function deleteReadingBookmark(userId: string, novelId: string) {
  const result = await getPostgresPool().query('delete from reading_position_bookmarks where user_id = $1 and novel_id = $2', [userId, novelId]);
  return { removed: Boolean(result.rowCount) };
}

export async function listPositionBookmarks(userId: string, input: BookmarkEntriesInput, admin: boolean) {
  const filter = `from reading_bookmark_entries b
    join novels n on n.novel_id=b.novel_id
    join chapters c on c.chapter_id=b.chapter_id and c.novel_id=b.novel_id
    where b.user_id=$1 and ($2::uuid is null or b.novel_id=$2)
      and n.status='PUBLISHED' and n.deleted_at is null and c.status='PUBLISHED' and c.deleted_at is null
      and (not c.is_vip or n.author_id=$1 or $3 or exists (
        select 1 from chapter_unlocks u where u.user_id=$1 and u.chapter_id=c.chapter_id))`;
  const values = [userId, input.novelId ?? null, admin];
  const [rows, count] = await Promise.all([
    getPostgresPool().query(`select b.*, n.slug as novel_slug, c.slug as chapter_slug, n.title as novel_title, n.cover_image_url, c.title as chapter_title, c.chapter_number
      ${filter} order by b.updated_at desc, b.bookmark_id limit $4 offset $5`, [...values, input.limit, (input.page - 1) * input.limit]),
    getPostgresPool().query(`select count(*)::int as total ${filter}`, values)
  ]);
  return { totalItems: count.rows[0].total as number, items: rows.rows.map(row => ({
    bookmarkId: row.bookmark_id as string, novelId: row.novel_id as string, chapterId: row.chapter_id as string,
    paragraphIndex: Number(row.paragraph_index), pageOffset: Number(row.page_offset), excerpt: row.excerpt as string,
    startOffset: Number(row.start_offset), endOffset: row.end_offset == null ? null : Number(row.end_offset),
    novelSlug: row.novel_slug as string, chapterSlug: row.chapter_slug as string,
    novelTitle: row.novel_title as string, coverImageUrl: row.cover_image_url as string | null,
    chapterTitle: row.chapter_title as string, chapterNumber: Number(row.chapter_number), updatedAt: row.updated_at as Date
  })) };
}

export async function savePositionBookmark(userId: string, input: BookmarkEntryInput) {
  const result = await getPostgresPool().query(`insert into reading_bookmark_entries
    (user_id, novel_id, chapter_id, paragraph_index, page_offset, excerpt, start_offset, end_offset) values ($1,$2,$3,$4,$5,$6,$7,$8)
    on conflict (user_id, chapter_id, paragraph_index, start_offset) do update set
      page_offset=excluded.page_offset, excerpt=excluded.excerpt, end_offset=excluded.end_offset, updated_at=now()
    returning bookmark_id`, [userId, input.novelId, input.chapterId, input.paragraphIndex, input.pageOffset, input.excerpt, input.startOffset ?? 0, input.endOffset ?? null]);
  return { bookmarkId: result.rows[0].bookmark_id as string };
}

export async function deletePositionBookmark(userId: string, bookmarkId: string) {
  const result = await getPostgresPool().query('delete from reading_bookmark_entries where user_id=$1 and bookmark_id=$2', [userId, bookmarkId]);
  return Boolean(result.rowCount);
}

export async function listReadingFilters() {
  const result = await getPostgresPool().query(`
    select
      coalesce((select json_agg(name order by name) from genres), '[]'::json) as genres,
      -- UI-18: tags that only repeat a genre name (Cyberpunk/cyberpunk) are not listed twice.
      coalesce((select json_agg(t.name order by t.name) from tags t
        where not exists (select 1 from genres g where lower(g.name) = lower(t.name) or g.slug = t.slug)), '[]'::json) as tags
  `);
  return result.rows[0] as { genres: string[]; tags: string[] };
}

const CONTENT_UPDATED_AT_SQL = `coalesce(
  (select max(coalesce(c.published_updated_at, c.published_at, c.updated_at)) from chapters c
    where c.novel_id = n.novel_id and c.status = 'PUBLISHED' and c.deleted_at is null),
  n.published_at,
  n.updated_at,
  n.created_at
)`;

export async function searchPublishedNovels(input: SearchNovelsInput) {
  const offset = (input.page - 1) * input.limit;
  const trimmedQuery = input.q?.trim() ?? '';
  const search = trimmedQuery ? `%${trimmedQuery}%` : null;
  const exactQuery = trimmedQuery || null;
  const prefixQuery = trimmedQuery ? `${trimmedQuery}%` : null;
  const genres = [...new Set([input.genre, ...(input.genres ?? [])].filter((value): value is string => Boolean(value)).map(value => value.toLowerCase()))];
  const tags = [...new Set([input.tag, ...(input.tags ?? [])].filter((value): value is string => Boolean(value)).map(value => value.toLowerCase()))];
  const orderDirection = input.order === 'asc' ? 'asc' : 'desc';
  const isRelevanceWithQuery = input.sort === 'relevance' && Boolean(trimmedQuery);
  const orderByClause =
    input.sort === 'relevance'
      ? isRelevanceWithQuery
        ? `case
            when lower(f_unaccent(n.title)) = lower(f_unaccent($7::text)) then 3
            when f_unaccent(n.title) ilike f_unaccent($8::text) then 2
            when f_unaccent(n.title) ilike f_unaccent($1) then 1
            else 0
          end ${orderDirection},
          (
            case when f_unaccent(coalesce(up.display_name, u.username)) ilike f_unaccent($1) then 25 else 0 end
            + case when coalesce(f_unaccent(g.name) ilike f_unaccent($1), false) or exists (
                select 1 from novel_genres ngr join genres ggr on ggr.genre_id = ngr.genre_id
                where ngr.novel_id = n.novel_id and f_unaccent(ggr.name) ilike f_unaccent($1)
              ) then 15 else 0 end
            + case when exists (
                select 1 from novel_tags ntr join tags tr on tr.tag_id = ntr.tag_id
                where ntr.novel_id = n.novel_id and f_unaccent(tr.name) ilike f_unaccent($1)
              ) then 15 else 0 end
            + case when f_unaccent(n.synopsis) ilike f_unaccent($1) then 10 else 0 end
          ) ${orderDirection}, n.views_count desc, ${CONTENT_UPDATED_AT_SQL} desc, n.novel_id asc`
        : `n.views_count ${orderDirection}, ${CONTENT_UPDATED_AT_SQL} desc, n.novel_id asc`
      : `${
          input.sort === 'views'
            ? 'n.views_count'
            : input.sort === 'likes'
              ? 'n.likes_count'
              : input.sort === 'title'
                ? 'lower(n.title)'
                : input.sort === 'wordCount'
                  ? `(select coalesce(sum(c.word_count), 0) from chapters c
                      where c.novel_id = n.novel_id and c.status = 'PUBLISHED' and c.deleted_at is null)`
                  : CONTENT_UPDATED_AT_SQL
        } ${orderDirection}, n.novel_id asc`;

  const dataParams = isRelevanceWithQuery
    ? [search, genres, tags, input.status ?? null, input.limit, offset, exactQuery, prefixQuery]
    : [search, genres, tags, input.status ?? null, input.limit, offset];

  const dataResult = await getPostgresPool().query(
    `
      select
        n.*,
        max(u.public_key) as author_public_key,
        -- UI-07: readers only see published chapters, so count those (novels.chapters_count includes drafts).
        (select count(*)::int from chapters pc where pc.novel_id = n.novel_id and pc.deleted_at is null and pc.status = 'PUBLISHED') as published_chapters_count,
        coalesce(up.display_name, u.username) as author_name,
        g.name as genre_name,
        (select array_agg(gg.name order by (ng.genre_id = n.genre_id) desc, gg.name)
          from novel_genres ng join genres gg on gg.genre_id = ng.genre_id
          where ng.novel_id = n.novel_id) as genres,
        (select json_build_object(
          'chapterId', c.chapter_id, 'chapterSlug', c.slug, 'chapterNumber', c.chapter_number,
          'title', c.title, 'publishedAt', c.published_at
        ) from chapters c
          where c.novel_id = n.novel_id and c.status = 'PUBLISHED' and c.deleted_at is null
          order by c.published_at desc nulls last, c.chapter_number desc
          limit 1) as latest_chapter,
        ${CONTENT_UPDATED_AT_SQL} as last_updated_at,
        coalesce(
          json_agg(t.name order by t.name) filter (where t.tag_id is not null),
          '[]'::json
        ) as tags
      from novels n
      join users u on u.user_id = n.author_id
      left join user_profiles up on up.user_id = u.user_id
      left join genres g on g.genre_id = n.genre_id
      left join novel_tags nt on nt.novel_id = n.novel_id
      left join tags t on t.tag_id = nt.tag_id
      where n.deleted_at is null
        and n.status = 'PUBLISHED'
        and (
          $1::text is null
          or f_unaccent(n.title) ilike f_unaccent($1)
          or f_unaccent(n.synopsis) ilike f_unaccent($1)
          or f_unaccent(coalesce(up.display_name, u.username)) ilike f_unaccent($1)
          or coalesce(f_unaccent(g.name) ilike f_unaccent($1), false)
          or exists (
            select 1 from novel_genres ngq join genres ggq on ggq.genre_id = ngq.genre_id
            where ngq.novel_id = n.novel_id and f_unaccent(ggq.name) ilike f_unaccent($1)
          )
          or exists (
            select 1 from novel_tags ntq join tags tq on tq.tag_id = ntq.tag_id
            where ntq.novel_id = n.novel_id and f_unaccent(tq.name) ilike f_unaccent($1)
          )
        )
        and not exists (select 1 from unnest($2::text[]) as selected(value) where not (coalesce(lower(g.slug) = selected.value or lower(g.name) = selected.value, false) or exists (
          select 1 from novel_genres ng join genres gg on gg.genre_id = ng.genre_id
          where ng.novel_id = n.novel_id and (lower(gg.slug) = selected.value or lower(gg.name) = selected.value)) or exists (
          -- UI-18: a tag that repeats a genre name is folded into that genre in the filter list.
          select 1 from novel_tags ntg join tags tg on tg.tag_id = ntg.tag_id
          where ntg.novel_id = n.novel_id and (lower(tg.slug) = selected.value or lower(tg.name) = selected.value))))
        and not exists (select 1 from unnest($3::text[]) as selected(value) where not exists (
          select 1 from novel_tags ntf join tags tf on tf.tag_id = ntf.tag_id
          where ntf.novel_id = n.novel_id and (lower(tf.slug) = selected.value or lower(tf.name) = selected.value)))
        and ($4::novel_serial_status is null or n.serial_status = $4)
      group by n.novel_id, up.display_name, u.username, g.name
      order by ${orderByClause}
      limit $5 offset $6
    `,
    dataParams
  );

  const countResult = await getPostgresPool().query(
    `
      select count(distinct n.novel_id)::int as total
      from novels n
      join users u on u.user_id = n.author_id
      left join user_profiles up on up.user_id = u.user_id
      left join genres g on g.genre_id = n.genre_id
      left join novel_tags nt on nt.novel_id = n.novel_id
      left join tags t on t.tag_id = nt.tag_id
      where n.deleted_at is null
        and n.status = 'PUBLISHED'
        and (
          $1::text is null
          or f_unaccent(n.title) ilike f_unaccent($1)
          or f_unaccent(n.synopsis) ilike f_unaccent($1)
          or f_unaccent(coalesce(up.display_name, u.username)) ilike f_unaccent($1)
          or coalesce(f_unaccent(g.name) ilike f_unaccent($1), false)
          or exists (
            select 1 from novel_genres ngq join genres ggq on ggq.genre_id = ngq.genre_id
            where ngq.novel_id = n.novel_id and f_unaccent(ggq.name) ilike f_unaccent($1)
          )
          or exists (
            select 1 from novel_tags ntq join tags tq on tq.tag_id = ntq.tag_id
            where ntq.novel_id = n.novel_id and f_unaccent(tq.name) ilike f_unaccent($1)
          )
        )
        and not exists (select 1 from unnest($2::text[]) as selected(value) where not (coalesce(lower(g.slug) = selected.value or lower(g.name) = selected.value, false) or exists (
          select 1 from novel_genres ng join genres gg on gg.genre_id = ng.genre_id
          where ng.novel_id = n.novel_id and (lower(gg.slug) = selected.value or lower(gg.name) = selected.value)) or exists (
          -- UI-18: a tag that repeats a genre name is folded into that genre in the filter list.
          select 1 from novel_tags ntg join tags tg on tg.tag_id = ntg.tag_id
          where ntg.novel_id = n.novel_id and (lower(tg.slug) = selected.value or lower(tg.name) = selected.value))))
        and not exists (select 1 from unnest($3::text[]) as selected(value) where not exists (
          select 1 from novel_tags ntf join tags tf on tf.tag_id = ntf.tag_id
          where ntf.novel_id = n.novel_id and (lower(tf.slug) = selected.value or lower(tf.name) = selected.value)))
        and ($4::novel_serial_status is null or n.serial_status = $4)
    `,
    [search, genres, tags, input.status ?? null]
  );

  return {
    items: dataResult.rows.map(mapNovelSummary),
    totalItems: countResult.rows[0]?.total ?? 0
  };
}

export async function listLatestPublishedChapters(limit: number) {
  const result = await getPostgresPool().query(
    `
      select
        c.chapter_id,
        c.novel_id,
        n.slug as novel_slug,
        c.slug as chapter_slug,
        c.chapter_number,
        c.title as chapter_title,
        coalesce(c.published_at, c.created_at) as published_at,
        n.title as novel_title,
        n.cover_image_url,
        g.name as genre_name,
        (select array_agg(gg.name order by (ng.genre_id = n.genre_id) desc, gg.name)
          from novel_genres ng join genres gg on gg.genre_id = ng.genre_id
          where ng.novel_id = n.novel_id) as genres
      from chapters c
      join novels n on n.novel_id = c.novel_id
      left join genres g on g.genre_id = n.genre_id
      where c.status = 'PUBLISHED'
        and c.deleted_at is null
        and n.status = 'PUBLISHED'
        and n.deleted_at is null
      order by coalesce(c.published_at, c.created_at) desc, c.chapter_number desc, c.chapter_id desc
      limit $1
    `,
    [limit]
  );

  return result.rows.map(row => ({
    chapterId: row.chapter_id as string,
    novelId: row.novel_id as string,
    novelSlug: row.novel_slug as string,
    chapterSlug: row.chapter_slug as string,
    chapterNumber: Number(row.chapter_number),
    title: row.chapter_title as string,
    publishedAt: row.published_at as Date | null,
    novelTitle: row.novel_title as string,
    coverImageUrl: (row.cover_image_url as string | null) ?? null,
    genre: (row.genre_name as string | null) ?? null,
    genres: row.genres?.length ? (row.genres as string[]) : row.genre_name ? [row.genre_name as string] : []
  }));
}

export async function findRandomPublishedNovel() {
  const result = await getPostgresPool().query(
    `
      select novel_id, title, slug
      from novels
      where deleted_at is null
        and status = 'PUBLISHED'
      order by random()
      limit 1
    `
  );
  const row = result.rows[0];
  return row ? { novelId: row.novel_id as string, novelSlug: row.slug as string, title: row.title as string } : null;
}

export async function findPublishedNovelDetail(novelId: string, includeSelection = false) {
  const selectionEnabled = includeSelection && env.NOVEL_SELECTION_ENABLED;
  const result = await getPostgresPool().query(
    `
      ${selectionEnabled ? 'with selection_eligibility as materialized (select novel_selection_branches($1) as branches)' : ''}
      select
        n.*,
        -- UI-07: readers only see published chapters, so count those (novels.chapters_count includes drafts).
        (select count(*)::int from chapters pc where pc.novel_id = n.novel_id and pc.deleted_at is null and pc.status = 'PUBLISHED') as published_chapters_count,
        ${selectionEnabled ? `(select cardinality(branches)>0 from selection_eligibility) as selection_eligible,
          exists (select 1 from novel_selection_cases s cross join selection_eligibility e
            where s.novel_id=n.novel_id and s.status='SELECTED' and s.reviewed_branch=any(e.branches)) as selected,` : ''}
        max(u.public_key) as author_public_key,
        coalesce(up.display_name, u.username) as author_name,
        g.name as genre_name,
        (select array_agg(gg.name order by (ng.genre_id = n.genre_id) desc, gg.name)
          from novel_genres ng join genres gg on gg.genre_id = ng.genre_id
          where ng.novel_id = n.novel_id) as genres,
        ${CONTENT_UPDATED_AT_SQL} as last_updated_at,
        coalesce(
          json_agg(distinct t.name) filter (where t.tag_id is not null),
          '[]'::json
        ) as tags
      from novels n
      join users u on u.user_id = n.author_id
      left join user_profiles up on up.user_id = u.user_id
      left join genres g on g.genre_id = n.genre_id
      left join novel_tags nt on nt.novel_id = n.novel_id
      left join tags t on t.tag_id = nt.tag_id
      where n.novel_id = $1
        and n.deleted_at is null
        and n.status = 'PUBLISHED'
      group by n.novel_id, up.display_name, u.username, g.name
      limit 1
    `,
    [novelId]
  );

  const row = result.rows[0];
  return row ? {
    ...mapNovelSummary(row),
    ...(selectionEnabled ? { selectionEnabled: true, selectionEligible: Boolean(row.selection_eligible),
      ...(row.selected ? { selectionLabel: 'Tác phẩm được tuyển chọn' } : {}) } : {}),
    genres: row.genres?.length ? row.genres as string[] : row.genre_name ? [row.genre_name as string] : [],
    authorNote: (row.author_note as string | null) ?? null,
    lastUpdatedAt: row.last_updated_at ?? row.published_at ?? row.created_at
  } : null;
}

export async function listPublishedChaptersForNovel(novelId: string) {
  const result = await getPostgresPool().query(
    `
      select *
      from chapters
      where novel_id = $1
        and deleted_at is null
        and status = 'PUBLISHED'
      order by chapter_number asc
    `,
    [novelId]
  );

  return result.rows.map(mapChapterSummary);
}

export async function findReadableChapter(chapterId: string) {
  const result = await getPostgresPool().query(
    `
      select c.*, n.slug as novel_slug, n.status as novel_status, n.author_id, n.title as novel_title
      from chapters c
      join novels n on n.novel_id = c.novel_id
      where c.chapter_id = $1
        and ${publishedChapter}
        and ${publishedNovel}
      limit 1
    `,
    [chapterId]
  );

  return result.rows[0]
    ? {
        ...mapChapterSummary(result.rows[0]),
        novelSlug: result.rows[0].novel_slug as string,
        content: result.rows[0].content,
        authorId: result.rows[0].author_id as string,
        novelTitle: result.rows[0].novel_title as string
      }
    : null;
}

export async function incrementNovelViews(novelId: string) {
  await getPostgresPool().query(
    'update novels set views_count = views_count + 1 where novel_id = $1',
    [novelId]
  );
}

export async function upsertReadingHistory(userId: string, input: SyncReadingHistoryInput) {
  await getPostgresPool().query(
    `
      insert into reading_histories (user_id, novel_id, chapter_id, paragraph_index, page_offset, read_at, updated_at)
      values ($1, $2, $3, $4, $5, now(), now())
      on conflict (user_id, novel_id) do update
      set chapter_id = excluded.chapter_id,
          paragraph_index = excluded.paragraph_index,
          page_offset = excluded.page_offset,
          read_at = now(),
          updated_at = now()
    `,
    [userId, input.novelId, input.chapterId, input.paragraphIndex, input.pageOffset ?? null]
  );
}

export async function listReadingHistories(userId: string, input: HistoryListInput) {
  const offset = (input.page - 1) * input.limit;
  const dataResult = await getPostgresPool().query(
    `
      select rh.*, n.slug as novel_slug, c.slug as chapter_slug, n.title as novel_title, n.cover_image_url, c.title as chapter_title, c.chapter_number,
        array(select cr.chapter_id from chapter_reads cr
          where cr.user_id = rh.user_id and cr.novel_id = rh.novel_id and cr.verified_at is not null) as read_chapter_ids
      from reading_histories rh
      join novels n on n.novel_id = rh.novel_id
      join chapters c on c.chapter_id = rh.chapter_id
      where rh.user_id = $1
      order by rh.updated_at desc
      limit $2 offset $3
    `,
    [userId, input.limit, offset]
  );
  const countResult = await getPostgresPool().query(
    'select count(*)::int as total from reading_histories where user_id = $1',
    [userId]
  );

  return {
    items: dataResult.rows.map(mapHistory),
    totalItems: countResult.rows[0]?.total ?? 0
  };
}

export async function findReadingHistory(userId: string, novelId: string) {
  const result = await getPostgresPool().query(
    `
      select rh.*, n.slug as novel_slug, c.slug as chapter_slug, n.title as novel_title, n.cover_image_url, c.title as chapter_title, c.chapter_number
      from reading_histories rh
      join novels n on n.novel_id = rh.novel_id
      join chapters c on c.chapter_id = rh.chapter_id
      where rh.user_id = $1 and rh.novel_id = $2
      limit 1
    `,
    [userId, novelId]
  );

  return result.rows[0] ? { ...mapHistory(result.rows[0]), readChapterIds: await listReadChapterIds(userId, novelId) } : null;
}

export async function recordChapterRead(userId: string, novelId: string, chapterId: string) {
  await getPostgresPool().query(
    `insert into chapter_reads (user_id, novel_id, chapter_id, verified_at) values ($1, $2, $3, now())
      on conflict (user_id, chapter_id) do update set verified_at = excluded.verified_at`,
    [userId, novelId, chapterId]
  );
}

export async function listReadChapterIds(userId: string, novelId: string): Promise<string[]> {
  const result = await getPostgresPool().query('select chapter_id from chapter_reads where user_id = $1 and novel_id = $2 and verified_at is not null order by chapter_id', [userId, novelId]);
  return result.rows.map(row => row.chapter_id as string);
}

export async function addBookmark(userId: string, novelId: string) {
  const result = await getPostgresPool().query(
    `
      insert into bookmarks (user_id, novel_id)
      values ($1, $2)
      on conflict do nothing
      returning *
    `,
    [userId, novelId]
  );

  return result.rowCount === 1;
}

export async function removeBookmark(userId: string, novelId: string) {
  return withPostgresTransaction(async client => {
    await client.query("select pg_advisory_xact_lock(hashtextextended($1::text || ':' || $2::text, 0))", [novelId, userId]);
    const follow = await client.query('delete from novel_follows where novel_id = $1 and user_id = $2', [novelId, userId]);
    const bookmark = await client.query('delete from bookmarks where novel_id = $1 and user_id = $2', [novelId, userId]);
    const like = await client.query('delete from likes where novel_id = $1 and user_id = $2 returning novel_id', [novelId, userId]);
    if (like.rowCount) await client.query('update novels set likes_count = greatest(likes_count - 1, 0) where novel_id = $1', [novelId]);
    return Boolean(follow.rowCount || bookmark.rowCount || like.rowCount);
  });
}

export async function listBookmarks(userId: string, input: HistoryListInput) {
  const offset = (input.page - 1) * input.limit;
  const dataResult = await getPostgresPool().query(
    `
      select
        n.*,
        max(u.public_key) as author_public_key,
        -- UI-07: readers only see published chapters, so count those (novels.chapters_count includes drafts).
        (select count(*)::int from chapters pc where pc.novel_id = n.novel_id and pc.deleted_at is null and pc.status = 'PUBLISHED') as published_chapters_count,
        coalesce(up.display_name, u.username) as author_name,
        g.name as genre_name,
        coalesce(
          json_agg(t.name order by t.name) filter (where t.tag_id is not null),
          '[]'::json
        ) as tags,
        b.created_at as bookmarked_at
      from (${readerFollowingSql}) b
      join novels n on n.novel_id = b.novel_id
      join users u on u.user_id = n.author_id
      left join user_profiles up on up.user_id = u.user_id
      left join genres g on g.genre_id = n.genre_id
      left join novel_tags nt on nt.novel_id = n.novel_id
      left join tags t on t.tag_id = nt.tag_id
      where b.user_id = $1
        and n.deleted_at is null
        and n.status = 'PUBLISHED'
      group by n.novel_id, up.display_name, u.username, g.name, b.created_at
      order by b.created_at desc, n.novel_id asc
      limit $2 offset $3
    `,
    [userId, input.limit, offset]
  );
  const countResult = await getPostgresPool().query(
    `
      select count(*)::int as total
      from (${readerFollowingSql}) b
      join novels n on n.novel_id = b.novel_id
      where b.user_id = $1
        and n.deleted_at is null
        and n.status = 'PUBLISHED'
    `,
    [userId]
  );

  return {
    items: dataResult.rows.map((row) => ({
      ...mapNovelSummary(row),
      bookmarkedAt: row.bookmarked_at
    })),
    totalItems: countResult.rows[0]?.total ?? 0
  };
}
