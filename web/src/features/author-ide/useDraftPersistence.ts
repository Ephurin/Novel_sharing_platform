import { useEffect, useRef, useState } from 'react';
import { useBlocker } from 'react-router-dom';
import { getChapter, updateChapter } from '../novels/novel-api';
import type { Chapter } from '../novels/novel-types';
import { ApiClientError } from '../../shared/api/api-client';

export type DraftBuffer = { title: string; content: string; isVip: boolean; priceCoins: number };
type SavedDraft = { value: DraftBuffer; version: number; savedAt?: string };
type Backup = { value: DraftBuffer; version: number; savedAt: string };
type Slot = {
  saved: SavedDraft;
  recovery?: Backup;
  backupConfirmed: boolean;
  pending?: DraftBuffer;
  inFlight?: DraftBuffer;
  uncertainWrite?: DraftBuffer;
  running?: Promise<void>;
  timer?: ReturnType<typeof setTimeout>;
  retryAttempt: number;
  conflict?: boolean;
  error?: string;
};

export class DraftSaveError extends Error {}

const conflictMessage = 'Chưa thể lưu bản nháp. Hãy đối chiếu với bản trên máy chủ trước khi lưu lại.';
export const retryDelayMs = (attempt: number) => Math.min(30000, 2000 * 2 ** attempt);

function same(a: DraftBuffer, b: DraftBuffer) {
  return a.title === b.title && a.content === b.content && a.isVip === b.isVip && a.priceCoins === b.priceCoins;
}

function isBuffer(value: unknown): value is DraftBuffer {
  return typeof value === 'object' && value !== null &&
    'title' in value && typeof value.title === 'string' &&
    'content' in value && typeof value.content === 'string' &&
    'isVip' in value && typeof value.isVip === 'boolean' &&
    'priceCoins' in value && Number.isSafeInteger(value.priceCoins);
}

function isVersion(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

function isTimestamp(value: unknown): value is string {
  return typeof value === 'string' && Number.isFinite(Date.parse(value));
}

function readChapterDraft(chapter: Chapter | null | undefined, id: string, requireDraft = false): SavedDraft | undefined {
  if (chapter?.chapterId !== id || (requireDraft && !chapter.draft)) return;
  const draft = chapter.draft;
  const value = {
    title: draft ? draft.title : chapter.title,
    content: draft ? draft.content : chapter.content ?? '',
    isVip: chapter.isVip,
    priceCoins: chapter.priceCoins
  };
  const version = draft ? draft.version : chapter.draftVersion ?? 0;
  if (!isBuffer(value) || !isVersion(version) ||
      (draft && chapter.draftVersion != null && chapter.draftVersion !== version)) return;
  return { value, version, savedAt: isTimestamp(draft?.updatedAt) ? draft.updatedAt : undefined };
}

function readBackup(key: string): Backup | undefined {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(key) ?? 'null');
    if (typeof stored === 'object' && stored !== null &&
        'value' in stored && isBuffer(stored.value) &&
        'version' in stored && isVersion(stored.version) &&
        'savedAt' in stored && isTimestamp(stored.savedAt)) {
      return { value: stored.value, version: stored.version, savedAt: stored.savedAt };
    }
  } catch { /* In-memory draft remains available. */ }
}

function removeBackup(key: string) {
  try { localStorage.removeItem(key); } catch { /* In-memory draft remains available. */ }
}

function clearTimer(slot: Slot) {
  clearTimeout(slot.timer);
  slot.timer = undefined;
}

function isTransient(cause: unknown) {
  return !(cause instanceof ApiClientError) ||
    cause.status === 0 || cause.status === 408 || cause.status === 429 || cause.status >= 500;
}

export function useDraftPersistence(userId: string, chapterId: string) {
  const slots = useRef(new Map<string, Slot>());
  const account = useRef({ userId });
  if (account.current.userId !== userId) {
    for (const slot of slots.current.values()) clearTimer(slot);
    slots.current.clear();
    account.current = { userId };
  }
  const session = account.current;
  const mounted = useRef(true);
  const [, redraw] = useState(0);
  const notify = () => { if (mounted.current && account.current === session) redraw(previous => previous + 1); };
  const key = (id: string) => `storycraft-draft:${userId}:${id}`;
  const isActive = (id: string, slot: Slot) => mounted.current && account.current === session && slots.current.get(id) === slot;

  function acknowledge(id: string, slot: Slot, saved: SavedDraft) {
    slot.saved = saved;
    slot.retryAttempt = 0;
    if (slot.pending && same(slot.pending, saved.value)) slot.pending = undefined;
    const stored = readBackup(key(id));
    if (stored && same(stored.value, saved.value)) removeBackup(key(id));
  }

  async function reconcile(id: string, slot: Slot, attempted: DraftBuffer) {
    const readback = readChapterDraft(await getChapter(id), id);
    if (!isActive(id, slot)) return;
    if (!readback) throw new Error('Invalid draft readback');
    if (readback.version > slot.saved.version && same(readback.value, attempted)) {
      acknowledge(id, slot, readback);
    } else if (readback.version !== slot.saved.version || !same(readback.value, slot.saved.value)) {
      slot.conflict = true;
      throw new DraftSaveError(conflictMessage);
    }
    slot.uncertainWrite = undefined;
  }

  async function drain(id: string): Promise<void> {
    const slot = slots.current.get(id);
    if (!slot || !isActive(id, slot)) return;
    if (slot.running) {
      await slot.running;
      if (slot.pending && isActive(id, slot)) return drain(id);
      return;
    }
    if (slot.conflict) throw new DraftSaveError(conflictMessage);
    clearTimer(slot);
    async function savePending() {
      if (!slot) return;
      while (slot.pending && isActive(id, slot)) {
        slot.error = undefined;
        notify();
        try {
          if (slot.uncertainWrite) await reconcile(id, slot, slot.uncertainWrite);
          if (!isActive(id, slot) || !slot.pending) return;
          const value = slot.pending;
          if (same(value, slot.saved.value)) {
            acknowledge(id, slot, slot.saved);
            return;
          }
          slot.pending = undefined;
          slot.inFlight = value;
          const updated = await updateChapter(id, { ...value, autosave: true, expectedVersion: slot.saved.version });
          if (!isActive(id, slot)) return;
          const saved = readChapterDraft(updated, id, true);
          if (!saved || saved.version <= slot.saved.version || !same(saved.value, value)) {
            throw new Error('Invalid draft acknowledgement');
          }
          acknowledge(id, slot, saved);
        } catch (cause) {
          if (!isActive(id, slot)) return;
          slot.pending ??= slot.inFlight;
          slot.conflict ||= cause instanceof ApiClientError && cause.status === 409;
          const retry = !slot.conflict && isTransient(cause);
          if (retry && slot.inFlight) slot.uncertainWrite = slot.inFlight;
          const delay = retry ? retryDelayMs(slot.retryAttempt++) : 0;
          const next = slot.backupConfirmed ? 'Có bản dự phòng trên máy.' : 'Nội dung vẫn ở trên trang này.';
          slot.error = slot.conflict ? conflictMessage : delay
            ? `Chưa thể lưu bản nháp. ${next} Hệ thống tự thử lưu lại sau ${Math.round(delay / 1000)} giây.`
            : 'Chưa thể lưu bản nháp. Vui lòng thử lại.';
          if (delay) slot.timer = setTimeout(() => { void drain(id).catch(() => {}); }, delay);
          throw new DraftSaveError(slot.error);
        } finally {
          slot.inFlight = undefined;
          notify();
        }
      }
    }
    if (!slot.pending) return;
    slot.running = savePending();
    try { await slot.running; }
    finally { slot.running = undefined; notify(); }
  }

  function initialize(chapter: Chapter, force = false): DraftBuffer {
    if (account.current !== session) throw new DraftSaveError();
    const id = chapter.chapterId;
    const existing = slots.current.get(id);
    if (existing && (!force || existing.running)) {
      return existing.pending ?? existing.inFlight ?? existing.saved.value;
    }
    const saved = readChapterDraft(chapter, id);
    if (!saved) throw new DraftSaveError('Chưa tải được bản nháp. Vui lòng thử lại.');
    if (existing) clearTimer(existing);
    const stored = readBackup(key(id));
    const recovery = stored && !same(stored.value, saved.value) ? stored : undefined;
    slots.current.set(id, { saved, recovery, backupConfirmed: false, retryAttempt: 0 });
    notify();
    return saved.value;
  }

  function queue(value: DraftBuffer) {
    if (account.current !== session) return;
    const slot = slots.current.get(chapterId);
    if (!slot) return;
    clearTimer(slot);
    slot.recovery = undefined;
    if (same(value, slot.saved.value) && !slot.running && !slot.uncertainWrite && !slot.conflict) {
      slot.pending = undefined;
      slot.backupConfirmed = false;
      slot.error = undefined;
      removeBackup(key(chapterId));
    } else {
      slot.pending = { ...value };
      slot.backupConfirmed = false;
      try {
        localStorage.setItem(key(chapterId), JSON.stringify({ value, version: slot.saved.version, savedAt: new Date().toISOString() }));
        slot.backupConfirmed = true;
      } catch { /* Keep the newest change in memory. */ }
      if (!slot.conflict) slot.timer = setTimeout(() => { void drain(chapterId).catch(() => {}); }, 1200);
    }
    notify();
  }

  async function flush() {
    if (account.current !== session) throw new DraftSaveError();
    const pending = [...slots.current.entries()];
    for (const [, slot] of pending) clearTimer(slot);
    await Promise.all(pending.map(([id]) => drain(id)));
    if (account.current !== session || !mounted.current) throw new DraftSaveError();
    return slots.current.get(chapterId)?.saved.version ?? 0;
  }

  function abandon() {
    if (account.current !== session) return;
    for (const slot of slots.current.values()) clearTimer(slot);
    slots.current.clear();
    notify();
  }

  function dismissRecovery() {
    if (account.current !== session) return;
    const slot = slots.current.get(chapterId);
    if (!slot?.recovery) return;
    removeBackup(key(chapterId));
    slot.recovery = undefined;
    notify();
  }

  const hasChanges = (slot: Slot) => Boolean(slot.pending || slot.inFlight || slot.running);
  const dirty = [...slots.current.values()].some(hasChanges);
  const current = slots.current.get(chapterId);
  const activeDirty = Boolean(current && hasChanges(current));
  const error = current?.error ?? (activeDirty && !current?.backupConfirmed
    ? 'Chưa tạo được bản dự phòng trên máy. Hãy giữ trang mở cho đến khi lưu thành công.'
    : [...slots.current.values()].find(slot => slot.error)?.error ?? '');
  const status: 'error' | 'saving' | 'saved' | 'idle' = current?.error ? 'error' : activeDirty ? 'saving' : current ? 'saved' : 'idle';
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && currentLocation.pathname + currentLocation.search !== nextLocation.pathname + nextLocation.search);

  useEffect(() => {
    mounted.current = true;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if ([...slots.current.values()].some(hasChanges)) { event.preventDefault(); event.returnValue = ''; }
    };
    window.addEventListener('beforeunload', beforeUnload);
    return () => {
      mounted.current = false;
      for (const slot of slots.current.values()) clearTimer(slot);
      window.removeEventListener('beforeunload', beforeUnload);
    };
  }, []);

  useEffect(() => {
    const resume = () => {
      if (account.current !== session) return;
      for (const [id, slot] of slots.current) {
        if (slot.pending && !slot.conflict && !slot.running) void drain(id).catch(() => {});
      }
    };
    window.addEventListener('online', resume);
    return () => window.removeEventListener('online', resume);
  }, [userId]);

  return {
    initialize, queue, flush, status, error, recovery: current?.recovery ?? null,
    savedAt: current?.saved.savedAt, canReload: Boolean(current?.error),
    backupConfirmed: dirty && [...slots.current.values()].every(slot => !hasChanges(slot) || slot.backupConfirmed),
    dismissRecovery, abandon, blocker, dirty, activeDirty
  };
}
