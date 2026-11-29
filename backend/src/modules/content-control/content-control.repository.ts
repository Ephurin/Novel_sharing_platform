import type { QueryResultRow, PoolClient } from 'pg';
import { getPostgresPool } from '../../core/database/postgres.js';
import type { ListReviewsInput, CreateReportInput } from './content-control.schemas.js';
import type {
  MatchedRule,
  ModerationSnapshot,
  ModerationSource,
  ModerationStatus,
  ModerationTargetType
} from './content-control.types.js';

export type ResolvedModerationReview = {
  review_id: string;
  target_type: ModerationTargetType;
  target_id: string;
  status: ModerationStatus;
  submitted_content: ModerationSnapshot | null;
};

export async function listLatestPublicationReviews(
  targetType: 'NOVEL' | 'CHAPTER',
  targetIds: string[]
) {
  type PublicationReview = { status: ModerationStatus; reason: string | null };
  if (targetIds.length === 0) return new Map<string, PublicationReview>();

  const { rows } = await getPostgresPool().query<PublicationReview & { target_id: string }>(
    `select distinct on (target_id) target_id, status, reason
       from moderation_reviews
      where target_type=$1 and target_id=any($2::text[])
        and (source='PUBLICATION_REQUEST' or (source='KEYWORD_FILTER' and submitted_content is not null))
      order by target_id, (status='PENDING') desc, created_at desc, review_id desc`,
    [targetType, targetIds]
  );
  return new Map(rows.map(({ target_id, status, reason }) => [target_id, { status, reason }]));
}

function mapRule(row: QueryResultRow): MatchedRule {
  return {
    ruleId: row.rule_id,
    name: row.name,
    pattern: row.pattern,
    category: row.category,
    severity: row.severity
  };
}

export async function listActiveFilterRules(client?: PoolClient) {
  const result = await (client ?? getPostgresPool()).query(
    `
      select *
      from content_filter_rules
      where status = 'ACTIVE'
      order by severity desc, created_at asc
    `
  );

  return result.rows.map(mapRule);
}

export async function createModerationReview(
  input: {
    targetType: ModerationTargetType;
    targetId: string;
    source: ModerationSource;
    evidenceId?: string | null;
    submittedContent?: ModerationSnapshot;
  },
  client?: PoolClient
) {
  const runner = client ?? getPostgresPool();
  const result = await runner.query(
    `
      insert into moderation_reviews (target_type, target_id, source, evidence_id, submitted_content)
      values ($1, $2, $3, $4, $5)
      on conflict (target_type, target_id, source) where status = 'PENDING'
      do update set updated_at = now()
      returning *
    `,
    [
      input.targetType,
      input.targetId,
      input.source,
      input.evidenceId ?? null,
      input.submittedContent ?? null
    ]
  );

  return result.rows[0];
}

export async function findOpenReview(
  targetType: ModerationTargetType,
  targetId: string,
  client?: PoolClient,
  sources?: ModerationSource[]
) {
  const runner = client ?? getPostgresPool();
  const result = await runner.query(
    `
      select *
      from moderation_reviews
      where target_type = $1 and target_id = $2 and status = 'PENDING' and ($3::moderation_source[] is null or source=any($3))
      order by created_at desc
      limit 1
    `,
    [targetType, targetId, sources ?? null]
  );

  return result.rows[0] ?? null;
}

export async function createReport(
  input: CreateReportInput & {
    reporterId: string;
    reviewId: string;
  },
  client?: PoolClient
) {
  const runner = client ?? getPostgresPool();
  const result = await runner.query(
    `
      insert into reports (reporter_id, target_type, target_id, review_id, reason, description)
      values ($1, $2, $3, $4, $5, $6)
      returning *
    `,
    [
      input.reporterId,
      input.targetType,
      input.targetId,
      input.reviewId,
      input.reason,
      input.description ?? null
    ]
  );

  return result.rows[0];
}

export async function findOpenReportByReporter(
  reporterId: string,
  targetType: string,
  targetId: string,
  client?: PoolClient
) {
  const runner = client ?? getPostgresPool();
  const result = await runner.query(
    `
      select *
      from reports
      where reporter_id = $1 and target_type = $2 and target_id = $3 and status = 'OPEN'
      limit 1
    `,
    [reporterId, targetType, targetId]
  );

  return result.rows[0] ?? null;
}

const reviewUrlProjection = `case
  when target_type = 'NOVEL' and target_id ~* '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
    then (select n.slug from novels n where n.novel_id = target_id::uuid)
  when target_type = 'CHAPTER' and target_id ~* '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'
    then (select n.slug from chapters c join novels n using(novel_id) where c.chapter_id = target_id::uuid)
  end as novel_slug`;

export async function findReviewForRead(reference: { reviewId: string } | { urlNumber: number; novelSlug: string }) {
  const byId = 'reviewId' in reference;
  const projection = `select moderation_reviews.*, ${reviewUrlProjection} from moderation_reviews`;
  const result = await getPostgresPool().query(
    byId
      ? `${projection} where review_id = $1`
      : `select candidate.* from (${projection} where url_number = $1) candidate
         where coalesce(candidate.novel_slug, 'ho-so') = $2
            or candidate.novel_slug = (select slug from novels where novel_id = resolve_novel_slug($2))`,
    byId ? [reference.reviewId] : [reference.urlNumber, reference.novelSlug]
  );
  return result.rows[0] ?? null;
}

export async function listReviews(input: ListReviewsInput) {
  const offset = (input.page - 1) * input.limit;
  const result = await getPostgresPool().query(
    `
      select moderation_reviews.*, ${reviewUrlProjection}, (select count(*)::int from reports r where r.review_id=moderation_reviews.review_id) as report_count,
        (select r.reason from reports r where r.review_id=moderation_reviews.review_id
          group by r.reason order by count(*) desc, min(r.created_at) limit 1) as top_reason
      from moderation_reviews
      where ($1::moderation_target_type is null or target_type = $1)
        and ($2::moderation_status is null or status = $2)
        and ($3::moderation_source is null or source = $3)
      order by created_at desc, review_id
      limit $4 offset $5
    `,
    [input.targetType ?? null, input.status ?? null, input.source ?? null, input.limit, offset]
  );

  const countResult = await getPostgresPool().query(
    `
      select count(*)::int as total
      from moderation_reviews
      where ($1::moderation_target_type is null or target_type = $1)
        and ($2::moderation_status is null or status = $2)
        and ($3::moderation_source is null or source = $3)
    `,
    [input.targetType ?? null, input.status ?? null, input.source ?? null]
  );

  return {
    items: result.rows,
    totalItems: countResult.rows[0]?.total ?? 0
  };
}

export async function findReviewById(reviewId: string, client?: PoolClient) {
  const result = await (client ?? getPostgresPool()).query(
    'select * from moderation_reviews where review_id = $1 limit 1',
    [reviewId]
  );

  return result.rows[0] ?? null;
}

export async function countReportsForReview(reviewId: string) {
  const result = await getPostgresPool().query(
    'select count(*)::int as total from reports where review_id = $1',
    [reviewId]
  );

  return result.rows[0]?.total ?? 0;
}

export async function listReportsForReview(reviewId: string) {
  const result = await getPostgresPool().query(
    `
      select *
      from reports
      where review_id = $1
      order by created_at asc
    `,
    [reviewId]
  );

  return result.rows;
}

export async function resolveReportsForReview(input: {
  reviewId: string;
  resolvedBy: string;
  status: 'RESOLVED' | 'REJECTED';
  resolution?: string;
}) {
  await getPostgresPool().query(
    `
      update reports
      set status = $2,
          resolved_by = $3,
          resolved_at = now(),
          resolution = $4,
          updated_at = now()
      where review_id = $1 and status = 'OPEN'
    `,
    [input.reviewId, input.status, input.resolvedBy, input.resolution ?? null]
  );
}

export async function resolveReview(
  input: {
    reviewId: string;
    status: ModerationStatus;
    reviewedBy: string;
    reason?: string;
  },
  client?: PoolClient
) {
  const result = await (client ?? getPostgresPool()).query<ResolvedModerationReview>(
    `
      update moderation_reviews
      set status = $2,
          reviewed_by = $3,
          notification_pending = true,
          reviewed_at = now(),
          reason = $4,
          updated_at = now()
      where review_id = $1 and status = 'PENDING'
      returning *
    `,
    [input.reviewId, input.status, input.reviewedBy, input.reason ?? null]
  );

  return result.rows[0] ?? null;
}
