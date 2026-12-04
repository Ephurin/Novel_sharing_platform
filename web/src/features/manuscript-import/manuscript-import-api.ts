import { apiClient, type ApiEnvelope } from '../../shared/api/api-client';

export type BootstrapRevisionInput = {
  chapter_id: string;
  revision_id: string;
  content_hash: string;
};

export type BootstrapJob = {
  job_id: string;
  novel_id: string;
  /** waiting_entity_review: paused after one chapter until the author settles it (sequential import). */
  status: 'queued' | 'running' | 'waiting_entity_review' | 'waiting_review' | 'completed' | 'failed';
  stage: string;
  progress: { current: number; total: number; unit: string; stage: string };
  result: { proposal_count?: number; required_proposal_ids?: string[]; awaiting_chapter?: number; awaiting_analysis_run_id?: string } | null;
  error: { message?: string } | null;
};

export type ReviewProposal = {
  proposal_id: string;
  proposal_type: string;
  dependency_group_id: string;
  payload: Record<string, unknown>;
  confidence: number | null;
  review_priority: number;
  review_reason: string;
  can_reject_individually?: boolean;
  /** Made against an older Story Brain and no longer acceptable (live retest 3, P2). */
  stale?: boolean;
  /** An approved event this proposal repeats. */
  duplicate_of_event?: { event_id: string; chapter: number; summary: string } | null;
  /** Live retest 10 (X2): an approved event of the previous chapters that this one may restate. */
  possible_repeat_of_event?: { event_id: string; chapter: number; summary: string; overlap: number } | null;
};

export type ProposalGroupBlock = {
  stale: boolean; duplicates: ReviewProposal[]; repeats: ReviewProposal[]; blocked: boolean; notice: string | null
};

// Live retest 3 (P2): a group made before another review, or one repeating approved events, failed
// on accept with a raw "AI Service returned status 409" and stayed pending for ever.
export function proposalGroupBlock(proposals: ReviewProposal[]): ProposalGroupBlock {
  const stale = proposals.some(p => p.stale);
  const duplicates = proposals.filter(p => p.duplicate_of_event);
  const repeats = proposals.filter(p => !p.duplicate_of_event && p.possible_repeat_of_event);
  const notices: string[] = [];
  if (stale) notices.push('Nhóm này được tạo trước khi bộ nhớ truyện thay đổi nên không thể duyệt nữa. Hãy loại nhóm; nếu nội dung vẫn cần, lưu lại chương để AI phân tích lại.');
  if (duplicates.length) {
    const chapters = [...new Set(duplicates.map(p => p.duplicate_of_event!.chapter))].sort((a, b) => a - b).join(', ');
    notices.push(`${duplicates.length}/${proposals.length} đề xuất lặp lại sự kiện đã duyệt ở chương ${chapters}. Hãy loại các đề xuất trùng (bấm "Loại đề xuất" ở từng mục; các thay đổi trạng thái của sự kiện đó bị loại theo).`);
  }
  if (repeats.length) {
    const chapters = [...new Set(repeats.map(p => p.possible_repeat_of_event!.chapter))].sort((a, b) => a - b).join(', ');
    notices.push(`${repeats.length} sự kiện có thể chỉ kể lại sự kiện đã duyệt ở chương ${chapters}. Hãy xem lại; nếu đúng là lặp, loại riêng sự kiện đó.`);
  }
  return { stale, duplicates, repeats, blocked: stale || duplicates.length > 0, notice: notices.length ? notices.join(' ') : null };
}

export type StoryBrainSummary = {
  id: string;
  novel_id: string;
  status: string;
  brain_version: number;
  baseline_revision_id: string | null;
  counts: { entities: number; events: number; pending_proposals: number; open_findings: number };
};

export async function startManuscriptBootstrap(novelId: string, revisions: BootstrapRevisionInput[]) {
  const response = await apiClient.post<ApiEnvelope<{ job_id: string; story_brain_id: string; status: string }>>(
    '/ai/story-brains/bootstrap/from-manuscript',
    {
      novel_id: novelId,
      revisions,
      locale: 'vi-VN',
      options: { extract_world_rules: true, build_embeddings: false, require_review_for_all: true }
    }
  );
  return response.data.data;
}

export async function getBootstrapJob(jobId: string) {
  const response = await apiClient.get<ApiEnvelope<BootstrapJob>>(`/ai/jobs/${jobId}`);
  return response.data.data;
}

export async function resumeBootstrapJob(jobId: string) {
  const response = await apiClient.post<ApiEnvelope<BootstrapJob>>(`/ai/jobs/${jobId}/resume`);
  return response.data.data;
}

export async function getReviewQueue(novelId: string) {
  const response = await apiClient.get<ApiEnvelope<ReviewProposal[]>>(`/ai/story-brains/${novelId}/review-queue`);
  return response.data.data;
}

export async function getStoryBrainSummary(novelId: string) {
  const response = await apiClient.get<ApiEnvelope<StoryBrainSummary>>(`/ai/story-brains/by-novel/${novelId}`);
  return response.data.data;
}

export async function acceptProposalGroup(groupId: string, proposalIds: string[], version: number) {
  const response = await apiClient.post<ApiEnvelope<{ brain_version: number }>>(
    `/ai/proposal-groups/${groupId}/accept`,
    {
      proposal_ids: proposalIds,
      expected_brain_version: version,
      reason: 'Reviewed during manuscript import'
    }
  );
  return response.data.data;
}

export async function rejectProposal(proposalId: string) {
  await apiClient.post(`/ai/proposals/${proposalId}/reject`, {
    reason: 'Rejected during manuscript import'
  });
}

export async function activateBaseline(novelId: string, jobId: string) {
  const response = await apiClient.post<ApiEnvelope<StoryBrainSummary>>(
    `/ai/story-brains/${novelId}/baseline/activate`,
    {
      job_id: jobId
    }
  );
  return response.data.data;
}

export interface ParsedChapterItem {
  id: string;
  sourceIndex: number;
  targetNumber: number;
  title: string;
  content: string;
  wordCount: number;
  isValid: boolean;
  validationMessage?: string;
}

export function normalizeManuscriptText(
  text: string,
  options: {
    normalizePunctuation?: boolean;
    removeExtraBlankLines?: boolean;
    preserveDialogue?: boolean;
  } = {}
): string {
  let res = text;
  if (options.normalizePunctuation) {
    res = res
      .replace(/"([^"]*)"/g, '“$1”')
      .replace(/\.{3,}/g, '…')
      .replace(/ - /g, ' — ');
  }
  if (options.removeExtraBlankLines) {
    res = res.replace(/(\r?\n){3,}/g, '\n\n');
  }
  return res;
}

export function parseManuscriptChapters(
  rawText: string,
  regexPattern: string,
  startingChapterNumber: number = 1
): ParsedChapterItem[] {
  if (!rawText.trim()) return [];

  let regex: RegExp;
  try {
    if (regexPattern.startsWith('/') && regexPattern.lastIndexOf('/') > 0) {
      const lastSlash = regexPattern.lastIndexOf('/');
      const body = regexPattern.slice(1, lastSlash);
      const flags = regexPattern.slice(lastSlash + 1);
      regex = new RegExp(body, flags.includes('g') ? flags : flags + 'g');
    } else {
      regex = new RegExp(regexPattern, 'gim');
    }
  } catch {
    regex = /(?:^|\n)\s*(?:Chương|Hồi|Chapter|Phần)\s+\d+[:\s\.\-—]?.*?(?=\n|$)/gim;
  }

  const matches: Array<{ index: number; fullMatch: string; title: string }> = [];
  let m: RegExpExecArray | null;
  while ((m = regex.exec(rawText)) !== null) {
    matches.push({
      index: m.index,
      fullMatch: m[0],
      title: m[0].trim().replace(/^[\r\n]+|[\r\n]+$/g, '')
    });
    if (regex.lastIndex === m.index) {
      regex.lastIndex++;
    }
  }

  if (matches.length === 0) {
    const trimmed = rawText.trim();
    const wordCount = trimmed ? trimmed.split(/\s+/).filter(Boolean).length : 0;
    return [
      {
        id: 'ch-01',
        sourceIndex: 1,
        targetNumber: startingChapterNumber,
        title: `Chương ${startingChapterNumber}: [Chưa có tên]`,
        content: trimmed,
        wordCount,
        isValid: false,
        validationMessage: 'Không khớp quy tắc tách chương nào'
      }
    ];
  }

  const items: ParsedChapterItem[] = [];
  for (let i = 0; i < matches.length; i++) {
    const current = matches[i];
    const startIndex = current.index + current.fullMatch.length;
    const endIndex = i + 1 < matches.length ? matches[i + 1].index : rawText.length;
    const chapterContent = rawText.slice(startIndex, endIndex).trim();
    const wordCount = chapterContent ? chapterContent.split(/\s+/).filter(Boolean).length : 0;
    const title = current.title.trim();
    const hasMeaningfulTitle =
      title.length > 3 && !title.includes('[Chưa có tên]') && !title.includes('[Không tên]');

    items.push({
      id: `ch-${i + 1}`,
      sourceIndex: i + 1,
      targetNumber: startingChapterNumber + i,
      title,
      content: chapterContent,
      wordCount,
      isValid: hasMeaningfulTitle && wordCount > 0,
      validationMessage: !hasMeaningfulTitle
        ? 'Thiếu tiêu đề chương'
        : wordCount === 0
        ? 'Nội dung chương trống'
        : undefined
    });
  }

  return items;
}

export interface ImportedChapterResult {
  chapter: {
    chapterId: string;
    novelId: string;
    title: string;
    chapterNumber: number;
    wordCount: number;
    isVip: boolean;
    priceCoins: number;
  };
  revision: {
    revisionId: string;
    contentHash: string;
    chapterId: string;
    novelId: string;
    wordCount: number;
  };
}

export class ManuscriptImportError extends Error {
  constructor(message: string, public readonly completed: ImportedChapterResult[], public readonly failedIndex: number, public readonly stage: 'preflight' | 'create' | 'snapshot', public readonly createdChapterId?: string) { super(message); this.name = 'ManuscriptImportError'; }
}

export type ManuscriptImportEligibility = { allowed: true } | { allowed: false; code: string; message: string };

/** AI-P02: asks the server whether every chapter can get its bootstrap snapshot (no active Story Brain baseline). */
export async function getManuscriptImportEligibility(novelId: string): Promise<ManuscriptImportEligibility> {
  const response = await apiClient.get<ApiEnvelope<ManuscriptImportEligibility>>(`/novels/${novelId}/manuscript-import/eligibility`);
  return response.data.data;
}

export async function importChaptersBatch(
  novelId: string,
  chapters: Array<{ title: string; content: string; isVip?: boolean; priceCoins?: number }>,
  onProgress?: (current: number, total: number, stage?: string) => void
): Promise<ImportedChapterResult[]> {
  // AI-P02: refuse before the first chapter is created. Otherwise a novel with an active Story Brain got
  // chapter 1 created and then its snapshot refused, leaving a half-imported manuscript.
  let eligibility: ManuscriptImportEligibility;
  try {
    eligibility = await getManuscriptImportEligibility(novelId);
  } catch (err: any) {
    throw new ManuscriptImportError(`Không kiểm tra được trạng thái Story Brain của truyện, chưa nhập chương nào: ${err?.message || 'lỗi không xác định'}`, [], 0, 'preflight');
  }
  if (!eligibility.allowed) {
    throw new ManuscriptImportError(eligibility.message, [], 0, 'preflight');
  }

  const results: ImportedChapterResult[] = [];
  for (let i = 0; i < chapters.length; i++) {
    const ch = chapters[i];
    const fingerprint = new TextEncoder().encode(JSON.stringify([novelId, i, ch.title, ch.content]));
    const clientRequestId = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', fingerprint)), byte => byte.toString(16).padStart(2, '0')).join('');
    if (onProgress) {
      onProgress(i, chapters.length, `Đang tạo chương ${i + 1}/${chapters.length}: ${ch.title}`);
    }

    // 1. Persist chapter
    let chapterData: any;
    try {
      const response = await apiClient.post<ApiEnvelope<any>>(`/novels/${novelId}/chapters`, {
        title: ch.title,
        content: ch.content,
        clientRequestId,
        isVip: ch.isVip ?? false,
        priceCoins: ch.priceCoins ?? 0
      });
      chapterData = response.data.data;
    } catch (err: any) {
      throw new ManuscriptImportError(`Lỗi khi tạo chương "${ch.title}": ${err?.message || 'Không thể tạo chương'}`, [...results], i, 'create');
    }

    if (onProgress) {
      onProgress(i, chapters.length, `Đang tạo snapshot revision cho chương: ${ch.title}`);
    }

    // 2. Create canonical immutable revision snapshot
    let revisionData: any;
    try {
      const snapResponse = await apiClient.post<ApiEnvelope<any>>(
        `/chapters/${chapterData.chapterId}/revisions/snapshot`,
        { content: ch.content, purpose: 'MANUSCRIPT_BOOTSTRAP' }
      );
      revisionData = snapResponse.data.data;
    } catch (err: any) {
      throw new ManuscriptImportError(`Lỗi khi tạo snapshot revision cho chương "${ch.title}" (${chapterData.chapterId}): ${err?.message || 'Không thể tạo snapshot'}`, [...results], i, 'snapshot', chapterData.chapterId);
    }

    results.push({
      chapter: chapterData,
      revision: revisionData
    });

    if (onProgress) {
      onProgress(i + 1, chapters.length, `Đã hoàn tất chương ${i + 1}/${chapters.length}`);
    }
  }
  return results;
}

const JOB_STATUS_LABELS: Record<string, string> = {
  queued: 'Đang xếp hàng', running: 'Đang phân tích', waiting_entity_review: 'Chờ bạn duyệt chương',
  waiting_review: 'Chờ duyệt đề xuất', completed: 'Hoàn tất', failed: 'Gặp lỗi', cancelled: 'Đã huỷ'
};
const JOB_STAGE_LABELS: Record<string, string> = {
  queued: 'xếp hàng', chapter_analysis: 'phân tích chương', chapter_review: 'duyệt chương',
  review: 'duyệt đề xuất', failed: 'dừng do lỗi', completed: 'hoàn tất'
};
/** Author-facing Vietnamese labels for bootstrap job status and stage (raw values stay in the API). */
export const jobStatusLabel = (status: string) => JOB_STATUS_LABELS[status] ?? status;
export const jobStageLabel = (stage: string) => JOB_STAGE_LABELS[stage] ?? stage;

const ENTITY_TYPE_LABELS: Record<string, string> = { PER: 'nhân vật', LOC: 'địa danh', ORG: 'tổ chức', ITEM: 'vật phẩm', SKILL: 'kỹ năng' };
const PROPOSAL_KIND_LABELS: Record<string, string> = {
  entity: 'thực thể mới', alias: 'tên gọi khác', event: 'sự kiện', world_rule: 'quy tắc thế giới',
  fact: 'dữ kiện', state_transition: 'thay đổi trạng thái', relationship: 'quan hệ'
};
const text = (value: unknown) => (typeof value === 'string' ? value : value === undefined || value === null ? '' : JSON.stringify(value));

/** Q-4: kind of a proposal for counting and labels (world rules are facts with fact_type world_rule). */
export function proposalKind(p: Pick<ReviewProposal, 'proposal_type' | 'payload'>): string {
  return p.proposal_type === 'fact' && p.payload?.fact_type === 'world_rule' ? 'world_rule' : p.proposal_type;
}

/** Q-4: Vietnamese name of a proposal's kind ("quy tắc thế giới", not the raw `world_rule`). */
export function proposalKindLabel(p: Pick<ReviewProposal, 'proposal_type' | 'payload'>): string {
  const kind = proposalKind(p);
  const label = PROPOSAL_KIND_LABELS[kind] ?? kind;
  return label.charAt(0).toLocaleUpperCase('vi') + label.slice(1);
}

/** One readable Vietnamese line per proposal instead of the raw payload. */
export function describeProposal(p: Pick<ReviewProposal, 'proposal_type' | 'payload'>): string {
  const d = (p.payload ?? {}) as Record<string, unknown>;
  switch (proposalKind(p)) {
    case 'entity':
      return `${ENTITY_TYPE_LABELS[text(d.entity_type)] ?? 'thực thể'} mới: ${text(d.canonical_name ?? d.name)}`;
    case 'alias':
      return `Tên gọi khác: “${text(d.alias)}” → ${text(d.entity_name)}`;
    case 'event':
      return `Sự kiện: ${text(d.summary ?? d.title)}`;
    case 'world_rule':
      return `Quy tắc thế giới: ${text(d.fact_value)}`;
    case 'fact':
      return `Dữ kiện: ${text(d.fact_key)} = ${text(d.fact_value)}`;
    case 'state_transition':
      return `Thay đổi trạng thái: ${text(d.attribute_key)} → ${text(d.new_value)}`;
    default:
      return `${p.proposal_type}: ${text(d).slice(0, 120)}`;
  }
}

/** "12 đề xuất: 4 thực thể mới, 1 tên gọi khác, …" for a proposal group. */
export function summarizeProposalGroup(proposals: Array<Pick<ReviewProposal, 'proposal_type' | 'payload'>>): string {
  const counts = new Map<string, number>();
  for (const p of proposals) counts.set(proposalKind(p), (counts.get(proposalKind(p)) ?? 0) + 1);
  const parts = [...counts.entries()].map(([kind, n]) => `${n} ${PROPOSAL_KIND_LABELS[kind] ?? kind}`);
  return `${proposals.length} đề xuất: ${parts.join(', ')}`;
}

/** Author-facing text for a failed bootstrap job; the raw message stays available in the API. */
export function jobErrorLabel(message: string): string {
  if (/RPM_LIMIT|TPM_LIMIT|RPD_LIMIT|CONCURRENCY_LIMIT|PROVIDER_RATE_LIMITED|quota/i.test(message))
    return 'AI đang chạm giới hạn tần suất của gói miễn phí. Đợi khoảng một phút rồi bấm “Thử lại từ chương còn dở”.';
  if (/BUDGET_GUARD_DENIED|FREE_TIER_STATUS_UNVERIFIED|PROVIDER_UNAVAILABLE|PROVIDER_TIMEOUT|upstream_status|503|504/i.test(message))
    return 'AI tạm thời không phản hồi (dịch vụ quá tải hoặc chưa được bật). Các chương đã phân tích vẫn được giữ; bấm “Thử lại từ chương còn dở” sau ít phút.';
  return message;
}

/** User-facing reason the next chapter cannot be analysed yet, or null for other errors. */
export function nextChapterBlockedMessage(error: unknown): string | null {
  const code = (error as { code?: string } | null)?.code;
  if (code === 'BOOTSTRAP_CHAPTER_REVIEW_PENDING')
    return 'Chương này chưa duyệt xong: hãy xác nhận nhân vật (Bộ nhớ → Chờ duyệt, rồi bấm Tiếp tục) và duyệt hết các đề xuất của chương, sau đó phân tích chương tiếp theo.';
  return null;
}

/** User-facing reason a manuscript baseline cannot be activated yet, or null for other errors. */
export function baselineActivationBlockedMessage(error: unknown): string | null {
  const code = (error as { code?: string } | null)?.code;
  if (code === 'BOOTSTRAP_ENTITY_REVIEW_PENDING')
    return 'Chưa thể kích hoạt bộ nhớ: còn chương đang chờ bạn xác nhận nhân vật. Hãy hoàn tất duyệt nhân vật, rồi duyệt các đề xuất sinh ra, sau đó kích hoạt lại.';
  if (code === 'BASELINE_REVIEW_REQUIRED')
    return 'Chưa thể kích hoạt bộ nhớ: còn đề xuất từ các chương đã trích xuất đang chờ duyệt ở tab “Chờ duyệt”.';
  return null;
}
