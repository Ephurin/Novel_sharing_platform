import { useAuthStore } from '../auth/useAuthStore';
import { AnimatedDisclosure } from '../../shared/components/AnimatedDisclosure';
import { type ReactNode, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  Collapse,
  Divider,
  Group,
  Pagination,
  Paper,
  Radio,
  SegmentedControl,
  Select,
  Stack,
  Text,
  TextInput,
  Textarea,
  ThemeIcon
} from '@mantine/core';
import { IconAlertTriangle, IconCheck, IconRefresh, IconUserCheck, IconX } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import {
  type Decision,
  type EntityReview,
  type EntityType,
  type GuidanceData,
  type GuidanceEntry,
  type KnownEntity,
  getEntityGuidance,
  getEntityReviews,
  knownIdentity,
  memoryPost,
  newIdentity,
  reanalyseSavedChapter,
  refreshEntityReview,
  rejectOccurrence,
  saveEntityGuidance,
  saveEntityReview,
  continueEntityReview,
  acceptMachineSuggestions,
  shortNameHints,
  groupLabelFor,
} from './author-memory-api';
import {
  type SurfaceGroup,
  GROUPED_VIEW_THRESHOLD,
  applyToGroup,
  conflictingOccurrences,
  aliasEvidence,
  groupBySurface,
  isResolved,
  needsAliasEvidence,
  summarizeGroup
} from './entity-review-groups';
import { ApiClientError, getApiErrorMessage } from '../../shared/api/api-client';
import { useStoryCraftAutoAnimate } from '../../shared/hooks/useStoryCraftAutoAnimate';
import { entityOptionLabel, entityTypeLabel } from './event-labels';

const ENTITY_TYPES: EntityType[] = ['PER', 'LOC', 'ORG', 'ITEM', 'SKILL'];
// UI walkthrough (UI-5): show "Nhân vật", "Địa điểm"… while the stored value stays PER, LOC…
const ENTITY_TYPE_OPTIONS = ENTITY_TYPES.map(value => ({ value, label: entityTypeLabel(value) }));
const VERDICT_LABELS: Record<string, string> = { entity: 'Tên riêng', not_entity: 'Không phải tên riêng' };
const verdictLabel = (verdict: string) => VERDICT_LABELS[verdict] ?? 'Chưa chắc';
const STATUS_OPTIONS: Array<'Alive' | 'Dead' | 'Unknown'> = ['Alive', 'Dead', 'Unknown'];

const HUMAN_FIELDS: Array<keyof Decision> = [
  'verdict', 'canonical_entity_id', 'provisional_identity_key', 'canonical_name',
  'entity_type', 'initial_status', 'identity_quote', 'status_quote'
];
const sameHumanDecision = (a: Decision, b: Decision) => HUMAN_FIELDS.every(key => a[key] === b[key]);
const sameIdentity = (a: Decision, b: Decision) =>
  a.verdict === b.verdict && a.canonical_entity_id === b.canonical_entity_id &&
  a.provisional_identity_key === b.provisional_identity_key;

export function EntityExtractionReview({
  novelId,
  disabled,
  perform,
  onContinued
}: {
  novelId: string;
  disabled: boolean;
  perform: (fn: () => Promise<unknown>) => void;
  onContinued: () => Promise<unknown>;
}) {
  const accountScope = useAuthStore(state => state.user?.userId ?? 'guest');
  const guidance = useQuery<GuidanceData>({
    queryKey: ['entity-guidance', novelId, accountScope],
    queryFn: () => getEntityGuidance(novelId),
    enabled: Boolean(novelId)
  });

  const reviews = useQuery<EntityReview[]>({
    queryKey: ['entity-reviews', novelId, accountScope],
    queryFn: () => getEntityReviews(novelId),
    enabled: Boolean(novelId),
    refetchInterval: 3000
  });

  const [names, setNames] = useState('');
  const [continueNotice, setContinueNotice] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [declaredName, setDeclaredName] = useState('');
  const [declaredType, setDeclaredType] = useState<EntityType | null>('PER');
  const checkpointsListRef = useStoryCraftAutoAnimate<HTMLDivElement>();

  useEffect(() => {
    setDirty(false);
    setNames('');
    setDeclaredName('');
  }, [novelId]);

  useEffect(() => {
    if (!dirty && guidance.data) {
      setNames(
        guidance.data.entries
          .filter(e => e.kind === 'hint')
          .map(e => e.name)
          .join('\n')
      );
    }
  }, [guidance.data, dirty]);

  const refreshAll = async () => {
    await Promise.all([guidance.refetch(), reviews.refetch()]);
  };

  return (
    <Stack gap="md">
      {guidance.data && !guidance.data.chapter_review_enabled && (
        <Alert color="orange" title="Cấu hình trích xuất">
          Bước duyệt tên trước khi trích xuất sự kiện chưa bật trên máy chủ này. Danh sách vẫn được lưu,
          nhưng chưa áp dụng cho việc phân tích chương.
        </Alert>
      )}

      {(guidance.error || reviews.error) && (
        <Alert color="red" title="Lỗi tải dữ liệu">
          {getApiErrorMessage(guidance.error ?? reviews.error)}
        </Alert>
      )}

      {/* ──────────────────────────────────────────
          Section 2: Checkpoint Review List
         ────────────────────────────────────────── */}
      <Stack key={novelId} ref={checkpointsListRef} gap="xs">
        <Text fw={600} size="sm">
          Duyệt tên nhân vật và địa danh — trước khi duyệt đề xuất cho bộ nhớ truyện
        </Text>

        <Text size="xs" c="dimmed">
          Ở bước này bạn xác nhận mỗi tên trong chương là ai hoặc ở đâu. Sau khi chốt danh sách, AI mới trích xuất
          sự kiện và dữ kiện, rồi bạn duyệt chúng ở bước sau.
        </Text>
        {continueNotice && <Alert color="orange" withCloseButton onClose={() => setContinueNotice(null)} data-testid="entity-dropped-events">{continueNotice}</Alert>}
        {reviews.data && reviews.data.length > 0 ? (
          reviews.data.map(review => (
            <EntityCheckpoint
              key={`${novelId}:${review.analysis_run_id}`}
              review={review}
              novelId={novelId}
              guidanceVersion={guidance.data?.version}
              disabled={disabled || dirty}
              perform={perform}
              onNotice={setContinueNotice}
              onContinued={async () => {
                await refreshAll();
                await onContinued();
              }}
            />
          ))
        ) : (
          <Paper p="md" withBorder radius="md">
            <Text size="sm" c="dimmed" ta="center">
              Chưa có chương nào chờ duyệt tên.
            </Text>
          </Paper>
        )}
      </Stack>

      {/* ──────────────────────────────────────────
          Section 1: Guidance & Author Entity Declarations
         ────────────────────────────────────────── */}
      <Paper p="sm" withBorder radius="md" bg="var(--sc-surface-subtle)">
        <Stack gap="xs">
          <Text fw={600} size="sm">
            Tùy chọn: danh sách tên cần chú ý và khai báo thế giới
          </Text>
          <Text size="xs" c="dimmed">
            Gợi ý nhận diện khi phân tích chương. Tên trong danh sách hướng dẫn AI tìm kiếm,
            không tự động khẳng định nhân vật đã xuất hiện trong truyện.
          </Text>

          <Textarea
            label="Tên cần chú ý (mỗi dòng một tên)"
            placeholder={"Ví dụ:\nMinh\nThái\nLâm Phong"}
            value={names}
            onChange={e => {
              setNames(e.currentTarget.value);
              setDirty(true);
            }}
            autosize
            minRows={2}
            disabled={disabled}
          />

          <Group justify="flex-end">
            <Button
              size="xs"
              variant="light"
              disabled={disabled || !guidance.data}
              onClick={() =>
                perform(async () => {
                  const previous = new Map(guidance.data!.entries.map(e => [e.name, e]));
                  const entries: GuidanceEntry[] = names
                    .split('\n')
                    .map(n => n.trim())
                    .filter(Boolean)
                    .map(name => previous.get(name) ?? { name, kind: 'hint' });
                  entries.push(...guidance.data!.entries.filter(e => e.kind === 'declared'));

                  await saveEntityGuidance(novelId, {
                    expected_version: guidance.data!.version,
                    entries
                  });
                  setDirty(false);
                  await refreshAll();
                })
              }
            >
              Lưu danh sách tăng cường
            </Button>
          </Group>

          <Divider my="xs" />

          <AnimatedDisclosure
            summaryClassName="text-meta font-semibold text-stone-700"
            summary="Khai báo thực thể thế giới (chưa xuất hiện trong chương)"
          >
            <Stack gap="xs" pt="xs">
              <Text size="xs" c="dimmed">
                Tạo đề xuất duyệt độc lập mà không khẳng định thực thể đã xuất hiện trong chương đang mở.
              </Text>
              <Group align="flex-end" wrap="wrap">
                <TextInput
                  style={{ flex: 1, minWidth: 180 }}
                  size="xs"
                  label="Tên thực thể"
                  placeholder="Ví dụ: Vạn Tiên Tông"
                  value={declaredName}
                  onChange={e => setDeclaredName(e.currentTarget.value)}
                  disabled={disabled}
                />
                <Select
                  style={{ width: 120 }}
                  size="xs"
                  label="Loại"
                  data={ENTITY_TYPE_OPTIONS}
                  value={declaredType}
                  onChange={v => setDeclaredType(v as EntityType)}
                  disabled={disabled}
                />
                <Button
                  size="xs"
                  disabled={disabled || !declaredName.trim() || !declaredType}
                  onClick={() =>
                    perform(async () => {
                      await memoryPost(`/ai/story-brains/${novelId}/author-entities`, {
                        name: declaredName.trim(),
                        entity_type: declaredType
                      });
                      setDeclaredName('');
                      await refreshAll();
                    })
                  }
                >
                  Khai báo thực thể
                </Button>
              </Group>
            </Stack>
          </AnimatedDisclosure>
        </Stack>
      </Paper>
    </Stack>
  );
}

// ──────────────────────────────────────────────
// Checkpoint Occurrence Review Component
// ──────────────────────────────────────────────

function EntityCheckpoint({
  review,
  novelId,
  guidanceVersion,
  disabled,
  perform,
  onContinued,
  onNotice
}: {
  review: EntityReview;
  novelId: string;
  guidanceVersion?: number;
  disabled: boolean;
  perform: (fn: () => Promise<unknown>) => void;
  onContinued: () => Promise<unknown>;
  onNotice: (message: string | null) => void;
}) {
  const candidates = review.candidates ?? [];
  const machineDecisions = review.decisions ?? [];
  const reviewedDecisions = review.reviewed_decisions ?? [];
  const knownEntities = review.known_entities ?? [];
  const pendingIds = new Set(review.pending_candidate_ids ?? candidates.map(c => c.candidate_id));

  // Extract author provisional groups from server reviewed decisions
  const initialGroups = Array.from(
    new Set(
      reviewedDecisions
        .map(d => d.provisional_identity_key)
        .filter(Boolean)
        .map(k => (review.provisional_identity_scope ? k.replace(`${review.provisional_identity_scope}/`, '') : k))
        .filter(k => /^[A-Za-z0-9_-]{1,64}$/.test(k))
    )
  );

  const [authorGroups, setAuthorGroups] = useState<string[]>(initialGroups);
  const [newGroupInput, setNewGroupInput] = useState('');
  const [newGroupError, setNewGroupError] = useState('');

  // Track candidate IDs that the author has locally modified
  const [dirtyCandidateIds, setDirtyCandidateIds] = useState<Set<string>>(() => new Set());
  const dirtyCandidateIdsRef = useRef<Set<string>>(dirtyCandidateIds);
  useEffect(() => {
    dirtyCandidateIdsRef.current = dirtyCandidateIds;
  }, [dirtyCandidateIds]);

  // Local human choices state: preserved across version updates
  const [choices, setChoices] = useState<Record<string, Decision>>(() => {
    return Object.fromEntries(reviewedDecisions.map(d => [d.candidate_id, d]));
  });

  const choicesRef = useRef(choices);
  useEffect(() => { choicesRef.current = choices; }, [choices]);

  // Track conflict errors and version conflict notifications
  const [conflictMessage, setConflictMessage] = useState<string | null>(null);

  // Filter state for occurrences: 'all' | 'pending' | 'resolved'
  const [filterMode, setFilterMode] = useState<'all' | 'pending' | 'resolved'>('all');
  const [activePage, setActivePage] = useState(1);
  // Issue 5 (long-run live test): one review item per mention. Large checkpoints open grouped by name.
  const [viewMode, setViewMode] = useState<'grouped' | 'occurrences'>(
    () => candidates.length > GROUPED_VIEW_THRESHOLD ? 'grouped' : 'occurrences');
  const pageSize = viewMode === 'grouped' ? 8 : 5;
  const occurrenceCardsRef = useStoryCraftAutoAnimate<HTMLDivElement>();

  // Stale guidance check
  const staleGuidance = guidanceVersion !== undefined && guidanceVersion !== review.guidance_version;

  // Reconcile server snapshots without overwriting local author drafts. Keep state updaters pure.
  useEffect(() => {
    const previous = choicesRef.current;
    const next = { ...previous };
    let hasConflict = false;
    for (const serverDecision of reviewedDecisions) {
      const id = serverDecision.candidate_id;
      if (!dirtyCandidateIdsRef.current.has(id)) next[id] = serverDecision;
      else if (previous[id] && !sameHumanDecision(previous[id], serverDecision)) hasConflict = true;
    }
    const currentIds = new Set(candidates.map(c => c.candidate_id));
    for (const id of Object.keys(next)) if (!currentIds.has(id)) delete next[id];
    setChoices(next);
    if (hasConflict) setConflictMessage(
      `Phiên bản trên máy chủ đã cập nhật (v${review.review_version}). Các lựa chọn chưa lưu của bạn vẫn được giữ nguyên. Vui lòng kiểm tra lại trước khi lưu.`
    );
    setAuthorGroups(previousGroups => Array.from(new Set([...previousGroups, ...initialGroups])));
  }, [review.review_version, review.analysis_run_id]);

  // Reset local state if checkpoint or novel changes completely (FE-05 isolation)
  useEffect(() => {
    setConflictMessage(null);
    setDirtyCandidateIds(new Set());
    setChoices(Object.fromEntries(reviewedDecisions.map(d => [d.candidate_id, d])));
  }, [review.analysis_run_id, novelId]);

  // Resolved decisions count
  const resolvedCandidates = candidates.filter(c => {
    const d = choices[c.candidate_id];
    return d && (d.verdict === 'entity' || d.verdict === 'not_entity');
  });

  const allCandidatesResolved =
    candidates.length > 0 &&
    candidates.every(c => {
      const d = choices[c.candidate_id];
      return d && (d.verdict === 'entity' || d.verdict === 'not_entity');
    });

  const identityVariants = new Map<string, Set<string>>();
  for (const c of resolvedCandidates) {
    const d = choices[c.candidate_id];
    if (d.verdict !== 'entity') continue;
    const identity = d.canonical_entity_id || d.provisional_identity_key;
    const variants = identityVariants.get(identity) ?? new Set<string>();
    variants.add(JSON.stringify([d.canonical_name, d.entity_type, d.initial_status]));
    identityVariants.set(identity, variants);
  }
  const inconsistentIdentity = Array.from(identityVariants.values()).some(variants => variants.size > 1);

  // F-LIVE-14: what one click can settle, and short names that may belong to a longer one.
  const suggestible = machineDecisions.filter(d => !choices[d.candidate_id] && (d.verdict === 'not_entity' || (d.verdict === 'entity' && d.entity_type)));
  const machineUnresolved = machineDecisions.filter(d => !choices[d.candidate_id] && d.verdict === 'unresolved').length;
  const newIdentityNames = Array.from(new Set(candidates.map(c => choices[c.candidate_id] ?? getMachineDecisionSafe(c.candidate_id))
    .filter((d): d is Decision => Boolean(d) && d!.verdict === 'entity' && !d!.canonical_entity_id && d!.entity_type === 'PER')
    .map(d => d.canonical_name)));
  const nameHints = shortNameHints(newIdentityNames, knownEntities.filter(e => e.entity_type === 'PER').map(e => e.name));
  const acceptAllSuggestions = () => {
    const updates = acceptMachineSuggestions(review, machineDecisions, choices);
    setChoices(previous => ({ ...previous, ...updates }));
    setDirtyCandidateIds(previous => new Set([...previous, ...Object.keys(updates)]));
    const labels = Object.values(updates).map(d => d.provisional_identity_key)
      .filter(Boolean).map(k => k.replace(`${review.provisional_identity_scope}/`, ''));
    setAuthorGroups(previous => Array.from(new Set([...previous, ...labels])));
    setFilterMode('pending');
    setActivePage(1);
  };
  const clearSavedDraft = (submitted: Decision[]) => setDirtyCandidateIds(previous => new Set(
    [...previous].filter(id => !submitted.some(d => d.candidate_id === id &&
      choicesRef.current[id] && sameHumanDecision(d, choicesRef.current[id])))
  ));

  function getMachineDecisionSafe(candidateId: string): Decision | undefined {
    return machineDecisions.find(d => d.candidate_id === candidateId);
  }

  // Find candidate helper
  const getMachineDecision = (candidateId: string): Decision => {
    const found = machineDecisions.find(d => d.candidate_id === candidateId);
    if (found) return found;
    const c = candidates.find(item => item.candidate_id === candidateId);
    return {
      candidate_id: candidateId,
      verdict: 'unresolved',
      canonical_name: c?.surface ?? '',
      canonical_entity_id: '',
      provisional_identity_key: '',
      entity_type: 'PER',
      identity_quote: '',
      initial_status: 'Unknown',
      status_quote: '',
      confidence: 0,
      reason: ''
    };
  };

  // Assign decision for a single candidate (marks candidate dirty)
  const setCandidateDecision = (candidateId: string, decision: Decision) => {
    setDirtyCandidateIds(prev => new Set(prev).add(candidateId));
    setChoices(prev => ({
      ...prev,
      [candidateId]: decision
    }));
  };

  // A surface match is not identity resolution. Preserve every different explicit human identity.
  const bulkTargets = (surface: string, source: Decision) => candidates.filter(c => {
    if (c.surface.toLowerCase() !== surface.toLowerCase()) return false;
    const existing = choices[c.candidate_id];
    return !existing || existing.verdict === 'unresolved' || sameIdentity(existing, source);
  });
  const applyToMatchingSurface = (surface: string, source: Decision, template: (machine: Decision) => Decision) => {
    const targets = bulkTargets(surface, source);
    const updates = Object.fromEntries(targets.map(c => {
      // Bulk changes identity, not the source decision or another occurrence's evidence.
      if (c.candidate_id === source.candidate_id) return [c.candidate_id, source];
      const existing = choices[c.candidate_id];
      const updated = template(existing ?? getMachineDecision(c.candidate_id));
      return [c.candidate_id, existing ? {
        ...updated,
        identity_quote: existing.identity_quote,
        status_quote: existing.status_quote
      } : updated];
    }));
    setChoices(previous => ({ ...previous, ...updates }));
    setDirtyCandidateIds(previous => new Set([...previous, ...targets.map(c => c.candidate_id)]));
  };

  // Add author provisional group
  const handleAddGroup = () => {
    const trimmed = newGroupInput.trim();
    if (!trimmed) return;
    if (!/^[A-Za-z0-9_-]{1,64}$/.test(trimmed)) {
      setNewGroupError('Khóa nhóm chỉ dùng A–Z, a–z, 0–9, gạch ngang hoặc gạch dưới (1–64 ký tự); ví dụ con-van.');
      return;
    }
    setNewGroupError('');
    if (!authorGroups.includes(trimmed)) {
      setAuthorGroups(prev => [...prev, trimmed]);
    }
    setNewGroupInput('');
  };

  // Actions
  const handleSavePartial = () => {
    perform(async () => {
      setConflictMessage(null);
      try {
        const decisionsToSend = candidates
          .map(c => choices[c.candidate_id])
          .filter((d): d is Decision => Boolean(d && (d.verdict === 'entity' || d.verdict === 'not_entity')));

        await saveEntityReview(novelId, review.analysis_run_id, {
          expected_version: review.review_version,
          decisions: decisionsToSend,
          finalize: false
        });
        clearSavedDraft(decisionsToSend);
        await onContinued();
      } catch (err) {
        if (err instanceof ApiClientError && err.status === 409) {
          setConflictMessage(
            'Xung đột phiên bản (409 Conflict): Checkpoint trên máy chủ đã thay đổi. Lựa chọn của bạn vẫn được giữ lại; vui lòng kiểm tra và lưu lại.'
          );
        }
        throw err;
      }
    });
  };

  const handleRefresh = () => {
    perform(async () => {
      setConflictMessage(null);
      try {
        await refreshEntityReview(novelId, review.analysis_run_id, review.review_version);
        // Do NOT clear dirtyCandidateIds (FE-09): preserve author's uncommitted draft choices through refresh
        await onContinued();
      } catch (err) {
        if (err instanceof ApiClientError && err.status === 409) {
          setConflictMessage(
            'Phiên bản kiểm tra không khớp (409 Conflict). Dữ liệu đã được cập nhật từ máy chủ.'
          );
        }
        throw err;
      }
    });
  };

  const handleFreeze = () => {
    perform(async () => {
      setConflictMessage(null);
      try {
        const allDecisions = candidates.map(c => {
          const d = choices[c.candidate_id];
          if (!d || d.verdict === 'unresolved') {
            throw new Error(`Chưa có quyết định cho một lần xuất hiện của "${c.surface}"`);
          }
          return d;
        });

        await saveEntityReview(novelId, review.analysis_run_id, {
          expected_version: review.review_version,
          decisions: allDecisions,
          finalize: true
        });
        clearSavedDraft(allDecisions);
        await onContinued();
      } catch (err) {
        if (err instanceof ApiClientError && err.status === 409) {
          setConflictMessage(
            'Xung đột phiên bản khi đóng băng (409 Conflict). Vui lòng làm mới để lấy phiên bản mới nhất.'
          );
        }
        throw err;
      }
    });
  };

  const handleContinue = () => {
    perform(async () => {
      setConflictMessage(null);
      const result = await continueEntityReview(novelId, review.analysis_run_id);
      // Live retest 2 (R2): events whose evidence could not be matched used to vanish silently.
      onNotice(result.dropped_events
        ? `Có ${result.dropped_events} sự kiện AI tìm thấy nhưng không khớp nguyên văn với chương nên chưa được đề xuất. Bạn có thể tự thêm đề xuất ở tab Trích xuất.`
        : null);
      await onContinued();
    });
  };

  // Filter candidates
  const filteredCandidates = candidates.filter(c => {
    const isResolved = choices[c.candidate_id]?.verdict === 'entity' || choices[c.candidate_id]?.verdict === 'not_entity';
    if (filterMode === 'pending') return !isResolved;
    if (filterMode === 'resolved') return isResolved;
    return true;
  });

  const surfaceGroups = groupBySurface(candidates).filter(g => {
    const resolved = g.candidates.every(c => isResolved(choices[c.candidate_id]));
    if (filterMode === 'pending') return !resolved;
    if (filterMode === 'resolved') return resolved;
    return true;
  });
  const listLength = viewMode === 'grouped' ? surfaceGroups.length : filteredCandidates.length;
  const totalPages = Math.max(1, Math.ceil(listLength / pageSize));
  const pageCandidates = filteredCandidates.slice((activePage - 1) * pageSize, activePage * pageSize);
  const pageGroups = surfaceGroups.slice((activePage - 1) * pageSize, activePage * pageSize);
  const applyGroupUpdates = (updates: Record<string, Decision>) => {
    setChoices(previous => ({ ...previous, ...updates }));
    setDirtyCandidateIds(previous => new Set([...previous, ...Object.keys(updates)]));
  };
  const addAuthorGroup = (label: string) =>
    setAuthorGroups(previous => previous.includes(label) ? previous : [...previous, label]);
  const renderOccurrence = (c: EntityReview['candidates'][number]) => {
    const decision = choices[c.candidate_id];
    return (
      <OccurrenceCard
        key={c.candidate_id}
        candidate={c}
        machine={getMachineDecision(c.candidate_id)}
        decision={decision}
        isPending={pendingIds.has(c.candidate_id)}
        knownEntities={knownEntities}
        authorGroups={authorGroups}
        review={review}
        disabled={disabled || review.status !== 'waiting_entity_review'}
        onChange={d => setCandidateDecision(c.candidate_id, d)}
        bulkCandidates={decision ? bulkTargets(c.surface, decision) : []}
        onApplyToAllSurface={template => decision && applyToMatchingSurface(c.surface, decision, template)}
      />
    );
  };

  return (
    <Card withBorder radius="md" p="md" data-testid={`entity-checkpoint-${review.analysis_run_id}`}>
      <Stack gap="sm">
        {/* Checkpoint Header */}
        <Group justify="space-between" align="flex-start">
          <div>
            <Group gap="xs">
              <Text fw={600} size="sm">
                Bản phân tích {review.analysis_run_id.slice(0, 8)}...
              </Text>
              <Badge
                color={
                  review.status === 'entities_reviewed'
                    ? 'teal'
                    : review.status === 'completed'
                    ? 'green'
                    : 'yellow'
                }
                variant="light"
              >
                {review.status === 'waiting_entity_review'
                  ? 'Chờ duyệt tên'
                  : review.status === 'entities_reviewed'
                  ? 'Đã chốt danh sách tên'
                  : 'Đã hoàn tất'}
              </Badge>
              <Badge variant="outline" color="gray">
                v{review.review_version}
              </Badge>
            </Group>
            <Text size="xs" c="dimmed">
              Tiến độ: {resolvedCandidates.length}/
              {candidates.length} vị trí đã quyết định · Còn {candidates.length - resolvedCandidates.length} vị trí chưa quyết định
            </Text>
          </div>

          <Group gap="xs">
            <Button
              size="xs"
              variant="default"
              leftSection={<IconRefresh size={14} />}
              disabled={disabled}
              onClick={handleRefresh}
              data-testid="btn-refresh-entity-review"
            >
              Làm mới
            </Button>
          </Group>
        </Group>

        {conflictMessage && (
          <Alert
            color="orange"
            icon={<IconAlertTriangle size={16} />}
            title="Xung đột phiên bản"
            withCloseButton
            onClose={() => setConflictMessage(null)}
          >
            {conflictMessage}
          </Alert>
        )}

        {review.registry_brain_version !== undefined && review.registry_brain_version !== review.brain_version && (
          <Alert color="orange" icon={<IconAlertTriangle size={16} />} title="Bộ nhớ đã thay đổi sau lần phân tích này"
            data-testid="entity-review-canon-stale">
            <Stack gap="xs">
              <Text size="sm">
                Bạn đã duyệt chương khác nên lần phân tích này không còn khớp với bộ nhớ hiện tại và không thể lưu.
                Hãy phân tích lại bản lưu mới nhất của chương để tiếp tục.
              </Text>
              <Group>
                <Button size="xs" variant="light" disabled={disabled}
                  onClick={() => perform(async () => {
                    await reanalyseSavedChapter(novelId, review.revision_id);
                    await onContinued();
                  })}>
                  Phân tích lại chương này
                </Button>
              </Group>
            </Stack>
          </Alert>
        )}

        {review.review_error && <Alert color="red" role="alert">Chưa phân tích xong nhân vật. Hãy kiểm tra lại các mục chờ duyệt trước khi tiếp tục.</Alert>}

        {staleGuidance && (
          <Alert color="yellow" icon={<IconAlertTriangle size={16} />}>
            Danh sách tăng cường vừa thay đổi. Hãy bấm &quot;Làm mới&quot; để cập nhật lại
            các gợi ý theo danh sách mới.
          </Alert>
        )}

        {/* Provisional Group Creation Bar */}
        <Paper p="xs" withBorder radius="sm" bg="var(--sc-surface-subtle)">
          <Stack gap="xs">
            <Text size="xs" fw={600}>
              Nhân vật mới trùng tên trong chương này:
            </Text>
            <Group gap="xs">
              {authorGroups.length === 0 ? (
                <Text size="xs" c="dimmed">
                  Chưa có nhóm nào. Nhập tên định danh riêng (ví dụ: &quot;minh-bac-si&quot;,
                  &quot;minh-tai-xe&quot;) để phân biệt các nhân vật trùng tên.
                </Text>
              ) : (
                authorGroups.map(grp => (
                  <Badge key={grp} variant="filled" size="sm">
                    {grp}
                  </Badge>
                ))
              )}
            </Group>

            <Group gap="xs" align="flex-start" wrap="wrap">
              <TextInput
                size="xs"
                placeholder="Tên nhóm mới (ví dụ: minh-bac-si)"
                description="Mã ngắn không dấu để phân biệt hai người trùng tên, ví dụ minh-bac-si. Tên hiển thị không đổi."
                value={newGroupInput}
                onChange={e => setNewGroupInput(e.currentTarget.value)}
                error={newGroupError}
                style={{ width: 240, maxWidth: '100%' }}
                disabled={disabled}
              />
              <Button size="xs" variant="light" onClick={handleAddGroup} disabled={disabled || !newGroupInput.trim()}>
                + Thêm nhóm
              </Button>
            </Group>
          </Stack>
        </Paper>

        {review.status === 'waiting_entity_review' && suggestible.length > 0 && (
          <Alert variant="light" data-testid="entity-accept-all-panel">
            <Stack gap={6}>
              <Text size="sm">
                AI đã có gợi ý cho {suggestible.length} vị trí: nối với nhân vật đã duyệt, tạo nhân vật mới theo tên, hoặc loại từ thường.
                {machineUnresolved > 0 ? ` Còn ${machineUnresolved} vị trí AI chưa chắc, bạn tự quyết định.` : ''}
              </Text>
              <Group gap="xs">
                <Button size="xs" disabled={disabled} onClick={acceptAllSuggestions} data-testid="entity-accept-all">
                  Chấp nhận mọi gợi ý của AI ({suggestible.length})
                </Button>
                <Text size="xs" c="dimmed">Bạn vẫn sửa được từng vị trí trước khi đóng băng.</Text>
              </Group>
            </Stack>
          </Alert>
        )}

        {nameHints.length > 0 && (
          <Alert color="yellow" variant="light" title="Có thể là cùng một người?" data-testid="entity-short-name-hints">
            <Text size="xs">
              {nameHints.map(([s, l]) => `“${s}” ↔ “${l}”`).join(' · ')}. Nếu đúng là cùng người, chọn cùng nhóm hoặc nhân vật đã duyệt cho các vị trí của tên ngắn.
            </Text>
          </Alert>
        )}

        {/* View, Filter & Batch Actions */}
        <Group gap="xs" align="center">
          <Text size="xs" c="dimmed">Xem theo:</Text>
          <SegmentedControl
            size="xs"
            value={viewMode}
            onChange={value => { setViewMode(value as 'grouped' | 'occurrences'); setActivePage(1); }}
            data={[
              { value: 'grouped', label: `Tên (${groupBySurface(candidates).length})` },
              { value: 'occurrences', label: `Từng vị trí (${candidates.length})` }
            ]}
            data-testid="entity-review-view-mode"
          />
        </Group>
        <Group justify="space-between" align="center" wrap="wrap">
          <Group gap="xs" wrap="wrap">
            <Button
              size="xs"
              variant={filterMode === 'all' ? 'filled' : 'subtle'}
              onClick={() => {
                setFilterMode('all');
                setActivePage(1);
              }}
            >
              Tất cả ({candidates.length})
            </Button>
            <Button
              size="xs"
              variant={filterMode === 'pending' ? 'filled' : 'subtle'}
              color="orange"
              onClick={() => {
                setFilterMode('pending');
                setActivePage(1);
              }}
            >
              Chưa duyệt ({candidates.length - resolvedCandidates.length})
            </Button>
            <Button
              size="xs"
              variant={filterMode === 'resolved' ? 'filled' : 'subtle'}
              color="teal"
              onClick={() => {
                setFilterMode('resolved');
                setActivePage(1);
              }}
            >
              Đã duyệt ({resolvedCandidates.length})
            </Button>
          </Group>

          {review.status === 'waiting_entity_review' && (
            <Button
              size="xs"
              variant="subtle"
              disabled={disabled}
              onClick={() => {
                // Explicit author rejection action; preserve it as a dirty draft across refresh.
                const updates = Object.fromEntries(candidates.filter(c =>
                  !choices[c.candidate_id] && getMachineDecision(c.candidate_id).verdict === 'not_entity'
                ).map(c => [c.candidate_id, rejectOccurrence(getMachineDecision(c.candidate_id))]));
                setChoices(previous => ({ ...previous, ...updates }));
                setDirtyCandidateIds(previous => new Set([...previous, ...Object.keys(updates)]));
              }}
            >
              Tự động loại các từ AI chắc chắn không phải tên riêng
            </Button>
          )}
        </Group>

        {/* Occurrence Cards */}
        <Stack ref={occurrenceCardsRef} gap="xs">
          {viewMode === 'grouped' ? (
            pageGroups.length === 0 ? (
              <Text size="xs" c="dimmed" ta="center" py="md">
                Không có tên nào theo bộ lọc này.
              </Text>
            ) : pageGroups.map(group => (
              <SurfaceGroupCard
                key={group.key}
                group={group}
                choices={choices}
                machineFor={getMachineDecision}
                knownEntities={knownEntities}
                authorGroups={authorGroups}
                review={review}
                disabled={disabled || review.status !== 'waiting_entity_review'}
                onApply={applyGroupUpdates}
                onAddGroup={addAuthorGroup}
                renderOccurrence={renderOccurrence}
              />
            ))
          ) : pageCandidates.length === 0 ? (
            <Text size="xs" c="dimmed" ta="center" py="md">
              Không có vị trí trích xuất nào theo bộ lọc này.
            </Text>
          ) : (
            pageCandidates.map(renderOccurrence)
          )}
        </Stack>

        {totalPages > 1 && (
          <Group justify="center" mt="xs">
            <Pagination total={totalPages} value={activePage} onChange={setActivePage} size="xs" />
          </Group>
        )}

        <Divider my="xs" />

        <Paper withBorder p="xs" data-testid="entity-freeze-summary">
          <Text size="sm" fw={600}>Tóm tắt trước khi chốt danh sách</Text>
          {Array.from(new Map(resolvedCandidates.filter(c => choices[c.candidate_id].verdict === 'entity').map(c => {
            const d = choices[c.candidate_id];
            const key = d.canonical_entity_id || d.provisional_identity_key || `reject:${c.candidate_id}`;
            return [JSON.stringify([key, d.canonical_name, d.entity_type, d.initial_status]), d] as const;
          })).values()).map(d => (
            <Text size="xs" key={JSON.stringify([d.canonical_entity_id || d.provisional_identity_key || d.candidate_id, d.canonical_name, d.entity_type, d.initial_status])}>
              {`${d.canonical_name} (${entityTypeLabel(d.entity_type)})${d.canonical_entity_id ? ' · đã có trong bộ nhớ' : ' · mới'}`}
            </Text>
          ))}
          <Text size="xs">Đã loại {resolvedCandidates.filter(c => choices[c.candidate_id].verdict === 'not_entity').length} vị trí không phải thực thể.</Text>
          {inconsistentIdentity && <Alert color="orange" mt="xs">
            Cùng một nhân vật đang có tên, loại hoặc trạng thái khác nhau. Kiểm tra lại từng vị trí trước khi chốt danh sách.
          </Alert>}
          <Text size="xs" mt="xs">
            {review.status === 'entities_reviewed' ? 'Bước tiếp theo: tiếp tục trích xuất sự kiện và dữ kiện, rồi duyệt đề xuất.' :
              !allCandidatesResolved ? 'Bước tiếp theo: quyết định các vị trí còn lại; có thể lưu một phần để tiếp tục sau.' :
              'Bước tiếp theo: kiểm tra tên và loại ở trên, rồi chốt danh sách. Đề xuất cho bộ nhớ truyện được duyệt ở bước sau.'}
          </Text>
        </Paper>

        {/* Review Action Controls */}
        <Group justify="space-between" align="center" wrap="wrap">
          <Group gap="xs" wrap="wrap">
            {review.status === 'waiting_entity_review' && (
              <>
                <Button
                  size="sm"
                  variant="default"
                  disabled={disabled || resolvedCandidates.length === 0}
                  onClick={handleSavePartial}
                >
                  Lưu quyết định một phần ({resolvedCandidates.length}/{candidates.length})
                </Button>

                <Button
                  size="sm"
                  disabled={disabled || !allCandidatesResolved || inconsistentIdentity}
                  onClick={handleFreeze}
                >
                  Chốt danh sách tên
                </Button>
              </>
            )}

            {review.status === 'entities_reviewed' && (
              <Badge color="teal" size="lg" leftSection={<IconCheck size={14} />}>
                Đã chốt ({review.entities?.length ?? 0} tên)
              </Badge>
            )}
          </Group>

          <Button
            size="sm"
            color="green"
            disabled={disabled || review.status !== 'entities_reviewed'}
            onClick={handleContinue}
          >
            3. Tiếp tục trích xuất sự kiện và dữ kiện
          </Button>
        </Group>
      </Stack>
    </Card>
  );
}

// ──────────────────────────────────────────────
// Single Occurrence Card Component
// ──────────────────────────────────────────────

function OccurrenceCard({
  candidate,
  machine,
  decision,
  isPending,
  knownEntities,
  authorGroups,
  review,
  disabled,
  onChange,
  onApplyToAllSurface,
  bulkCandidates
}: {
  candidate: EntityReview['candidates'][0];
  machine: Decision;
  decision?: Decision;
  isPending: boolean;
  knownEntities: KnownEntity[];
  authorGroups: string[];
  review: EntityReview;
  disabled: boolean;
  onChange: (decision: Decision) => void;
  bulkCandidates: EntityReview['candidates'];
  onApplyToAllSurface: (template: (m: Decision) => Decision) => void;
}) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  // The checkpoint draft is the only author-edit buffer, including fields hidden by pagination.
  const canonicalName = decision?.canonical_name ?? candidate.surface;
  const entityType = decision?.entity_type ?? machine.entity_type ?? 'PER';
  const initialStatus = decision?.initial_status ?? 'Unknown';
  const identityQuote = decision?.identity_quote ?? '';
  const statusQuote = decision?.status_quote ?? '';
  const [confirmBatchOpen, setConfirmBatchOpen] = useState(false);

  // Extract selected group or entity
  const selectedKnownId = decision?.canonical_entity_id || '';
  const currentProvisionalGroup = decision?.provisional_identity_key
    ? review.provisional_identity_scope
      ? decision.provisional_identity_key.replace(`${review.provisional_identity_scope}/`, '')
      : decision.provisional_identity_key
    : '';

  // Determine current mode
  const currentMode: 'known' | 'provisional' | 'reject' | 'unresolved' =
    decision?.verdict === 'not_entity'
      ? 'reject'
      : decision?.verdict === 'entity' && decision.canonical_entity_id
      ? 'known'
      : decision?.verdict === 'entity' && decision.provisional_identity_key
      ? 'provisional'
      : 'unresolved';

  // Format known entities for Mantine Select with explicit ID disambiguation
  const knownOptions = knownEntities.map(e => ({
    value: e.entity_id,
    label: entityOptionLabel(e, knownEntities)
  }));

  // Handle Known Entity Selection
  const handleSelectKnown = (entityId: string | null) => {
    if (!entityId) return;
    const target = knownEntities.find(e => e.entity_id === entityId);
    if (!target) return;
    const updated = knownIdentity(machine, target);
    onChange({
      ...updated,
      canonical_name: target.name,
      entity_type: target.entity_type,
      reason: 'Author assigned to existing canonical entity'
    });
  };

  // Handle Provisional Group Selection
  const handleSelectGroup = (groupLabel: string | null) => {
    if (!groupLabel) return;
    const updated = newIdentity(review, machine, groupLabel);
    onChange({
      ...updated,
      canonical_name: canonicalName.trim() || candidate.surface,
      entity_type: entityType,
      initial_status: initialStatus,
      identity_quote: identityQuote,
      status_quote: statusQuote,
      reason: `Author assigned to provisional identity group: ${groupLabel}`
    });
  };

  // Handle Reject
  const handleReject = () => {
    const updated = rejectOccurrence(machine);
    onChange(updated);
  };

  // Sync edits if in provisional mode
  const handleCommitEdits = (patch: Partial<Decision>) => {
    if (!currentProvisionalGroup) return;
    const updated = newIdentity(review, machine, currentProvisionalGroup);
    onChange({
      ...updated,
      canonical_name: canonicalName.trim() || candidate.surface,
      entity_type: entityType,
      initial_status: initialStatus,
      identity_quote: identityQuote,
      status_quote: statusQuote,
      ...patch,
      reason: `Author refined provisional identity: ${currentProvisionalGroup}`
    });
  };

  return (
    <Paper p="xs" withBorder radius="sm" data-testid={`entity-occurrence-${candidate.candidate_id}`}>
      <Stack gap="xs">
        {/* Header row: Surface, Offset, Decision badge */}
        <Group justify="space-between" align="center" wrap="wrap">
          <Group gap="xs" wrap="wrap">
            <Text fw={600} size="sm">
              &ldquo;{candidate.surface}&rdquo;
            </Text>

            {/* Current Decision Pill */}
            {currentMode === 'reject' ? (
              <Badge color="red" size="xs" leftSection={<IconX size={10} />}>
                Đã loại
              </Badge>
            ) : currentMode === 'known' ? (
              <Badge color="teal" size="xs" leftSection={<IconCheck size={10} />}>
                Đã có: {decision?.canonical_name}
              </Badge>
            ) : currentMode === 'provisional' ? (
              <Badge variant="light" size="xs" leftSection={<IconUserCheck size={10} />}>
                Mới: {decision?.canonical_name} ({entityTypeLabel(decision?.entity_type)})
              </Badge>
            ) : (
              <Badge color="gray" size="xs">
                {isPending ? 'Chưa duyệt' : 'Chờ xác nhận'}
              </Badge>
            )}
          </Group>

          {/* Machine Suggestion Summary */}
          <Group gap="xs">
            <Text size="xs" c="dimmed">
              Gợi ý máy (chưa được tác giả duyệt):
            </Text>
            <Badge
              size="xs"
              variant="light"
              color={
                machine.verdict === 'entity'
                  ? 'teal'
                  : machine.verdict === 'not_entity'
                  ? 'gray'
                  : 'yellow'
              }
            >
              {verdictLabel(machine.verdict)} {machine.entity_type ? `(${entityTypeLabel(machine.entity_type)})` : ''}{' '}
              {machine.confidence ? `(${(machine.confidence * 100).toFixed(0)}%)` : ''}
            </Badge>
          </Group>
        </Group>

        {/* Source Context Snippet */}
        <Paper p="xs" bg="var(--sc-surface-subtle)" radius="xs">
          <Text size="xs" style={{ whiteSpace: 'pre-wrap' }}>
            &ldquo;{candidate.context}&rdquo;
          </Text>
        </Paper>

        {/* Human Decision Controls */}
        <Stack gap="xs">
          <Group gap="md" align="flex-end" wrap="wrap">
            {/* 1. Known Entity Selector */}
            <Select
              size="xs"
              label="Là nhân vật hoặc địa danh đã có"
              placeholder="Chọn theo tên..."
              data={knownOptions}
              value={selectedKnownId || null}
              onChange={handleSelectKnown}
              searchable
              clearable
              disabled={disabled || knownEntities.length === 0}
              style={{ flex: 1, minWidth: 180 }}
            />

            {/* 2. Provisional Group Selector */}
            <Select
              size="xs"
              label="Gán nhóm danh tính mới"
              placeholder="Chọn nhóm tạm..."
              data={authorGroups.map(g => ({ value: g, label: g }))}
              value={currentProvisionalGroup || null}
              onChange={handleSelectGroup}
              disabled={disabled || authorGroups.length === 0}
              style={{ width: 180 }}
            />

            {/* 3. Reject Button */}
            <Button
              size="xs"
              variant={currentMode === 'reject' ? 'filled' : 'light'}
              color="red"
              disabled={disabled}
              onClick={handleReject}
            >
              Loại bỏ
            </Button>

            {/* Toggle Detailed Attributes */}
            {currentMode === 'provisional' && (
              <Button size="xs" variant="subtle" onClick={() => setDetailsOpen(prev => !prev)}>
                {detailsOpen ? 'Ẩn chi tiết' : 'Sửa thuộc tính'}
              </Button>
            )}
          </Group>

          {/* Collapsible Attributes for Provisional Identity */}
          <Collapse in={detailsOpen && currentMode === 'provisional'}>
            <Paper p="xs" withBorder radius="sm" mt="xs">
              <Stack gap="xs">
                <Text size="xs" fw={600}>
                  Thuộc tính định danh tạm thời:
                </Text>
                <Group grow wrap="wrap">
                  <TextInput
                    size="xs"
                    label="Tên chuẩn (phải có bằng chứng trong chương)"
                    value={canonicalName}
                    onChange={e => handleCommitEdits({ canonical_name: e.currentTarget.value })}
                    disabled={disabled}
                  />
                  <Select
                    size="xs"
                    label="Loại thực thể"
                    data={ENTITY_TYPE_OPTIONS}
                    value={entityType}
                    onChange={v => { if (v) handleCommitEdits({ entity_type: v as EntityType }); }}
                    disabled={disabled}
                  />
                  <Select
                    size="xs"
                    label="Trạng thái ban đầu"
                    data={STATUS_OPTIONS}
                    value={initialStatus}
                    onChange={v => { if (v) handleCommitEdits({ initial_status: v as 'Alive' | 'Dead' | 'Unknown' }); }}
                    disabled={disabled}
                  />
                </Group>
                <Group grow wrap="wrap">
                  <TextInput
                    size="xs"
                    label="Bằng chứng alias / tên khác"
                    placeholder="Đoạn văn chứng minh..."
                    value={identityQuote}
                    onChange={e => handleCommitEdits({ identity_quote: e.currentTarget.value })}
                    disabled={disabled}
                  />
                  <TextInput
                    size="xs"
                    label="Bằng chứng trạng thái"
                    placeholder="Đoạn văn chứng minh trạng thái..."
                    value={statusQuote}
                    onChange={e => handleCommitEdits({ status_quote: e.currentTarget.value })}
                    disabled={disabled}
                  />
                </Group>
                <Text size="xs" c="dimmed">
                  Thuộc tính đang ở bản nháp. Chọn Lưu quyết định một phần hoặc Chốt danh sách tên để lưu lên máy chủ.
                </Text>
              </Stack>
            </Paper>
          </Collapse>

          {/* Batch Helper Link with Explicit Confirmation (FE-02) */}
          {decision && currentMode !== 'unresolved' && (
            <Stack gap="xs" align="flex-end">
              {!confirmBatchOpen ? (
                <Button
                  variant="transparent"
                  size="compact-xs"
                  color="dimmed"
                  disabled={disabled}
                  onClick={() => setConfirmBatchOpen(true)}
                >
                  Áp dụng quyết định này cho các vị trí phù hợp &ldquo;{candidate.surface}&rdquo;
                </Button>
              ) : (
                <Paper p="xs" withBorder radius="xs" bg="var(--sc-warning-bg)">
                  <Stack gap="xs">
                    <Text size="xs" fw={500} c="var(--sc-warning)">
                      Xác nhận áp dụng cho {bulkCandidates.length} vị trí:
                    </Text>
                    <Text size="xs">
                      Hai nhân vật khác nhau có thể trùng tên mặt chữ &ldquo;{candidate.surface}&rdquo;.
                      Chỉ áp dụng cho vị trí chưa quyết định hoặc đã chọn cùng danh tính. Vị trí đã gán cho người khác hoặc đã loại được giữ nguyên. Các vị trí: {bulkCandidates.map(c => `[${c.start}, ${c.end})`).join(', ')}.
                    </Text>
                    <Group justify="flex-end" gap="xs">
                      <Button size="compact-xs" variant="default" onClick={() => setConfirmBatchOpen(false)}>
                        Hủy
                      </Button>
                      <Button
                        size="compact-xs"
                        color="orange"
                        disabled={disabled || bulkCandidates.length === 0}
                        onClick={() => {
                          setConfirmBatchOpen(false);
                          if (currentMode === 'reject') {
                            onApplyToAllSurface(m => rejectOccurrence(m));
                          } else if (currentMode === 'known') {
                            const target = knownEntities.find(e => e.entity_id === selectedKnownId);
                            if (target) {
                              onApplyToAllSurface(m => knownIdentity(m, target));
                            }
                          } else if (currentMode === 'provisional' && currentProvisionalGroup) {
                            onApplyToAllSurface(m => ({
                              ...newIdentity(review, m, currentProvisionalGroup),
                              canonical_name: canonicalName.trim() || candidate.surface,
                              entity_type: entityType,
                              initial_status: initialStatus
                            }));
                          }
                        }}
                      >
                        Xác nhận gán toàn bộ
                      </Button>
                    </Group>
                  </Stack>
                </Paper>
              )}
            </Stack>
          )}
        </Stack>
      </Stack>
    </Paper>
  );
}

// ──────────────────────────────────────────────
// One card per surface: decide every occurrence of a name at once
// ──────────────────────────────────────────────

function SurfaceGroupCard({
  group,
  choices,
  machineFor,
  knownEntities,
  authorGroups,
  review,
  disabled,
  onApply,
  onAddGroup,
  renderOccurrence
}: {
  group: SurfaceGroup;
  choices: Record<string, Decision>;
  machineFor: (candidateId: string) => Decision;
  knownEntities: KnownEntity[];
  authorGroups: string[];
  review: EntityReview;
  disabled: boolean;
  onApply: (updates: Record<string, Decision>) => void;
  onAddGroup: (label: string) => void;
  renderOccurrence: (candidate: EntityReview['candidates'][number]) => ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  const summary = summarizeGroup(group, choices, machineFor);
  const [newType, setNewType] = useState<EntityType>(summary.suggestedType);
  const [pending, setPending] = useState<{
    updates: Record<string, Decision>; replaced: number; label: string; addGroup?: string;
  } | null>(null);
  const [linkError, setLinkError] = useState<string | null>(null);
  const count = group.candidates.length;
  const shared = summary.shared;
  const scope = review.provisional_identity_scope;
  const sharedGroup = shared?.provisional_identity_key
    ? (scope ? shared.provisional_identity_key.replace(`${scope}/`, '') : shared.provisional_identity_key) : '';

  // A group action replaces an occurrence's different identity only after the author confirms.
  const act = (label: string, template: (machine: Decision) => Decision, addGroup?: string) => {
    const updates = applyToGroup(group, choices, machineFor, template);
    const preview = template(machineFor(group.candidates[0].candidate_id));
    const replaced = conflictingOccurrences(group, choices, preview).length;
    if (replaced > 0) {
      setPending({ updates, replaced, label, addGroup });
      return;
    }
    if (addGroup) onAddGroup(addGroup);
    onApply(updates);
  };

  const asNewIdentity = (label: string) => (m: Decision): Decision => ({
    ...newIdentity(review, m, label),
    canonical_name: group.surface,
    entity_type: newType,
    initial_status: 'Unknown',
    identity_quote: '',
    status_quote: ''
  });

  const knownOptions = knownEntities.map(e => ({
    value: e.entity_id,
    label: entityOptionLabel(e, knownEntities)
  }));

  return (
    <Paper p="xs" withBorder radius="sm" data-testid={`entity-surface-group-${group.key}`}>
      <Stack gap="xs">
        <Group justify="space-between" align="center" wrap="wrap">
          <Group gap="xs" wrap="wrap">
            <Text fw={600} size="sm">&ldquo;{group.surface}&rdquo;</Text>
            <Badge size="xs" variant="outline" color="gray">{count} vị trí</Badge>
            {shared?.verdict === 'not_entity' ? (
              <Badge color="red" size="xs" leftSection={<IconX size={10} />}>Đã loại cả nhóm</Badge>
            ) : shared?.canonical_entity_id ? (
              <Badge color="teal" size="xs" leftSection={<IconCheck size={10} />}>Đã có: {shared.canonical_name}</Badge>
            ) : shared ? (
              <Badge variant="light" size="xs" leftSection={<IconUserCheck size={10} />}>
                Mới: {shared.canonical_name} [{shared.entity_type}] · {sharedGroup}
              </Badge>
            ) : (
              <Badge color={summary.resolved === count ? 'orange' : 'gray'} size="xs">
                {summary.resolved === count ? 'Quyết định khác nhau' : `${summary.resolved}/${count} đã quyết định`}
              </Badge>
            )}
          </Group>
          <Text size="xs" c="dimmed">
            Gợi ý máy: {summary.machine.map(m => `${m.label} ×${m.count}`).join(', ')}
          </Text>
        </Group>

        <Paper p="xs" bg="var(--sc-surface-subtle)" radius="xs">
          <Text size="xs" style={{ whiteSpace: 'pre-wrap' }} lineClamp={3}>
            &ldquo;{group.candidates[0].context}&rdquo;
          </Text>
        </Paper>

        <Group gap="md" align="flex-end" wrap="wrap">
          <Select
            size="xs"
            label="Cả nhóm là nhân vật hoặc địa danh đã có"
            placeholder="Chọn theo tên..."
            data={knownOptions}
            value={shared?.canonical_entity_id || null}
            onChange={id => {
              const target = knownEntities.find(e => e.entity_id === id);
              if (!target) return;
              setLinkError(null);
              if (!needsAliasEvidence(group.surface, target.name)) {
                act(`nối với ${target.name}`, m => knownIdentity(m, target));
                return;
              }
              // A different name is an alias: each occurrence needs a sentence naming both.
              const quotes = new Map(group.candidates.map(c => [c.candidate_id, aliasEvidence(c.context, group.surface, target.name)]));
              const missing = group.candidates.filter(c => !quotes.get(c.candidate_id)).length;
              if (missing) {
                setLinkError(`“${group.surface}” khác tên “${target.name}”, nên cần một câu trong chương nhắc cả hai tên làm bằng chứng. `
                  + `${missing}/${count} vị trí không có câu như vậy ở gần. Hãy tạo thực thể mới, loại nhóm, hoặc mở từng vị trí để quyết định riêng.`);
                return;
              }
              act(`nối với ${target.name}`, m => ({ ...knownIdentity(m, target), identity_quote: quotes.get(m.candidate_id) ?? '' }));
            }}
            searchable
            disabled={disabled || knownEntities.length === 0}
            style={{ flex: 1, minWidth: 200 }}
          />
          <Select
            size="xs"
            label="Loại"
            data={ENTITY_TYPE_OPTIONS}
            value={newType}
            onChange={v => { if (v) setNewType(v as EntityType); }}
            disabled={disabled}
            style={{ width: 90 }}
          />
          <Button
            size="xs"
            variant="light"
            disabled={disabled}
            onClick={() => {
              const label = groupLabelFor(group.surface);
              act(`tạo thực thể mới “${group.surface}”`, asNewIdentity(label), label);
            }}
          >
            Thực thể mới &ldquo;{group.surface}&rdquo;
          </Button>
          {authorGroups.length > 0 && (
            <Select
              size="xs"
              label="Hoặc gán vào nhóm"
              placeholder="Chọn nhóm tạm..."
              data={authorGroups.map(g => ({ value: g, label: g }))}
              value={sharedGroup || null}
              onChange={g => { if (g) act(`gán vào nhóm ${g}`, asNewIdentity(g)); }}
              disabled={disabled}
              style={{ width: 180 }}
            />
          )}
          <Button
            size="xs"
            variant={shared?.verdict === 'not_entity' ? 'filled' : 'light'}
            color="red"
            disabled={disabled}
            onClick={() => act('loại cả nhóm', m => rejectOccurrence(m))}
          >
            Loại cả nhóm
          </Button>
        </Group>

        {linkError && (
          <Alert color="orange" withCloseButton onClose={() => setLinkError(null)} data-testid="entity-group-link-error">
            <Text size="xs">{linkError}</Text>
          </Alert>
        )}
        {pending && (
          <Paper p="xs" withBorder radius="xs" bg="var(--sc-warning-bg)">
            <Stack gap="xs">
              <Text size="xs" fw={500} c="var(--sc-warning)">
                {pending.replaced}/{count} vị trí &ldquo;{group.surface}&rdquo; đang gán cho danh tính khác.
              </Text>
              <Text size="xs">
                Hai nhân vật khác nhau có thể trùng tên. Nếu vẫn {pending.label} cho cả {count} vị trí, các quyết định đó sẽ bị thay.
                Muốn giữ riêng, hãy mở từng vị trí bên dưới.
              </Text>
              <Group justify="flex-end" gap="xs">
                <Button size="compact-xs" variant="default" onClick={() => setPending(null)}>Hủy</Button>
                <Button size="compact-xs" color="orange" disabled={disabled} onClick={() => {
                  if (pending.addGroup) onAddGroup(pending.addGroup);
                  onApply(pending.updates);
                  setPending(null);
                }}>
                  Thay cả {count} vị trí
                </Button>
              </Group>
            </Stack>
          </Paper>
        )}

        <Group justify="flex-end">
          <Button size="compact-xs" variant="subtle" onClick={() => setExpanded(v => !v)}>
            {expanded ? 'Ẩn từng vị trí' : `Xem từng vị trí (${count})`}
          </Button>
        </Group>
        <Collapse in={expanded}>
          <Stack gap="xs">{expanded && group.candidates.map(renderOccurrence)}</Stack>
        </Collapse>
      </Stack>
    </Paper>
  );
}
