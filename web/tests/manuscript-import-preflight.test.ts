import test from 'node:test';
import assert from 'node:assert/strict';
import { apiClient } from '../src/shared/api/api-client';
import { importChaptersBatch, ManuscriptImportError } from '../src/features/manuscript-import/manuscript-import-api';

// AI-P02: the import used to create chapter 4, then fail its bootstrap snapshot because the novel's Story Brain
// was active, leaving chapter 5 never imported. The batch now asks the server first and creates nothing when
// the import cannot finish.

const NOVEL = '11111111-1111-4111-8111-111111111111';
const BLOCKED = 'Truyện này đã kích hoạt Story Brain nên không nhập bản thảo được nữa.';
const chapters = [
  { title: 'Chương 4: Cổng thành', content: 'Kael bước qua cổng.' },
  { title: 'Chương 5: Tàn tro', content: 'Elara chờ ở bến.' }
];

function stubApi(t: test.TestContext, eligibility: () => Promise<unknown>) {
  const posts: string[] = [];
  t.mock.method(apiClient, 'get', async (url: string) => {
    assert.equal(url, `/novels/${NOVEL}/manuscript-import/eligibility`);
    return { data: { data: await eligibility() } };
  });
  t.mock.method(apiClient, 'post', async (url: string) => {
    posts.push(url);
    if (url.endsWith('/chapters')) return { data: { data: { chapterId: `c-${posts.length}`, novelId: NOVEL } } };
    return { data: { data: { revisionId: `r-${posts.length}`, contentHash: 'h' } } };
  });
  return posts;
}

test('an active Story Brain stops the import before any chapter is created', async (t) => {
  const posts = stubApi(t, async () => ({ allowed: false, code: 'CANNOT_BOOTSTRAP_ACTIVE_STORY_BRAIN', message: BLOCKED }));

  await assert.rejects(importChaptersBatch(NOVEL, chapters), (error: unknown) => {
    assert.ok(error instanceof ManuscriptImportError);
    assert.equal(error.stage, 'preflight');
    assert.equal(error.message, BLOCKED);
    assert.deepEqual(error.completed, []);
    return true;
  });
  assert.deepEqual(posts, [], 'no chapter or snapshot request may be sent');
});

test('when the check itself fails, nothing is created and the author is told why', async (t) => {
  const posts = stubApi(t, async () => {
    throw new Error('Network Error');
  });

  await assert.rejects(importChaptersBatch(NOVEL, chapters), (error: unknown) => {
    assert.ok(error instanceof ManuscriptImportError);
    assert.equal(error.stage, 'preflight');
    assert.match(error.message, /chưa nhập chương nào/);
    return true;
  });
  assert.deepEqual(posts, []);
});

test('an eligible novel imports every chapter with its bootstrap snapshot', async (t) => {
  const posts = stubApi(t, async () => ({ allowed: true }));

  const results = await importChaptersBatch(NOVEL, chapters);

  assert.equal(results.length, 2);
  assert.deepEqual(posts, [
    `/novels/${NOVEL}/chapters`,
    '/chapters/c-1/revisions/snapshot',
    `/novels/${NOVEL}/chapters`,
    '/chapters/c-3/revisions/snapshot'
  ]);
});
