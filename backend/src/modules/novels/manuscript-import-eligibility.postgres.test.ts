import { before, after, beforeEach, afterEach, describe, test } from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import express from 'express';
import jwt from 'jsonwebtoken';
import { getPostgresPool, disconnectPostgres } from '../../core/database/postgres.js';
import { assertTestDatabaseIsolation } from '../../core/database/test-db-guard.js';
import { env } from '../../core/config/env.js';
import { errorMiddleware } from '../../core/middleware/error.middleware.js';
import type { AuthContext } from '../../core/security/auth-context.js';
import {
  ACTIVE_STORY_BRAIN_BOOTSTRAP_CODE,
  createSnapshot,
  getManuscriptImportEligibility
} from './chapter-revisions.service.js';
import { novelsRoutes } from './novels.routes.js';

// AI-P02: importing a manuscript into a novel whose Story Brain is active created chapter 4, then the bootstrap
// snapshot was refused and chapter 5 never came: half an import and an English technical message. The import
// page now asks this endpoint first; it must use exactly the rule the snapshot uses.

describe('Manuscript import eligibility (AI-P02)', { concurrency: false }, () => {
  const pool = getPostgresPool();
  let author: string, otherAuthor: string, novel: string, chapter: string;
  const auth = (): AuthContext => ({ userId: author, role: 'AUTHOR' });

  const activateStoryBrain = async () => {
    await pool.query(
      "insert into narrative.story_brains(id,tenant_id,novel_id,status,brain_version,schema_version) values($1,$2,$3,'active',2,1)",
      [randomUUID(), author, novel]
    );
  };

  before(async () => {
    const name = (await pool.query('select current_database() as name')).rows[0].name;
    assertTestDatabaseIsolation({ pgDatabase: name, mongoDatabase: name });
  });

  beforeEach(async () => {
    author = randomUUID();
    otherAuthor = randomUUID();
    novel = randomUUID();
    chapter = randomUUID();
    for (const user of [author, otherAuthor]) {
      await pool.query(`insert into users(user_id,email,username,role) values($1,$2,$3,'AUTHOR')`, [user, `${user}@test.local`, user]);
    }
    await pool.query(`insert into novels(novel_id,author_id,title,slug,synopsis) values($1::uuid,$2,'Import',$1::text,'Import')`, [novel, author]);
    await pool.query(`insert into chapters(chapter_id,novel_id,title,chapter_number) values($1,$2,'Chương 1',1)`, [chapter, novel]);
  });

  afterEach(async () => {
    await pool.query('delete from narrative.story_brains where novel_id=$1', [novel]);
    await pool.query('delete from novels where novel_id=$1', [novel]);
    await pool.query('delete from users where user_id = any($1::uuid[])', [[author, otherAuthor]]);
  });

  after(disconnectPostgres);

  test('a novel without a Story Brain may import, and its chapters get bootstrap snapshots', async () => {
    assert.deepEqual(await getManuscriptImportEligibility(auth(), novel), { allowed: true });
    const revision = await createSnapshot(auth(), chapter, { content: 'Nội dung chương một.', purpose: 'MANUSCRIPT_BOOTSTRAP' });
    assert.equal(revision.sourceType, 'BOOTSTRAP');
  });

  test('an active Story Brain blocks the import up front, with the same code and Vietnamese message as the snapshot', async () => {
    await activateStoryBrain();

    const eligibility = await getManuscriptImportEligibility(auth(), novel);
    assert.equal(eligibility.allowed, false);
    assert.ok(!eligibility.allowed);
    assert.equal(eligibility.code, ACTIVE_STORY_BRAIN_BOOTSTRAP_CODE);
    assert.match(eligibility.message, /đã kích hoạt Story Brain/);
    assert.match(eligibility.message, /Studio/);

    // The snapshot the import would need is refused with the same author-facing message, not English text.
    await assert.rejects(
      () => createSnapshot(auth(), chapter, { content: 'Nội dung chương bốn.', purpose: 'MANUSCRIPT_BOOTSTRAP' }),
      (error: { httpStatus?: number; code?: string; message?: string }) =>
        error.httpStatus === 409 && error.code === ACTIVE_STORY_BRAIN_BOOTSTRAP_CODE && error.message === eligibility.message
    );
  });

  test('only the novel owner may ask', async () => {
    await assert.rejects(
      () => getManuscriptImportEligibility({ userId: otherAuthor, role: 'AUTHOR' }, novel),
      (error: { httpStatus?: number }) => error.httpStatus === 403
    );
  });

  test('GET /novels/:novelId/manuscript-import/eligibility answers the import page', async () => {
    const app = express();
    app.use(express.json());
    app.use('/novels', novelsRoutes);
    app.use(errorMiddleware);
    const server = app.listen(0, '127.0.0.1');
    await new Promise<void>((resolve) => server.once('listening', resolve));
    const address = server.address();
    assert.ok(address && typeof address !== 'string');
    const get = async (userId: string) => {
      const token = jwt.sign({ sub: userId, role: 'AUTHOR' }, env.JWT_ACCESS_SECRET, { expiresIn: '5m' });
      const response = await fetch(`http://127.0.0.1:${address.port}/novels/${novel}/manuscript-import/eligibility`, {
        headers: { authorization: `Bearer ${token}` }
      });
      return { status: response.status, body: (await response.json()) as { data?: { allowed: boolean; code?: string } } };
    };
    try {
      const before = await get(author);
      assert.equal(before.status, 200, JSON.stringify(before.body));
      assert.deepEqual(before.body.data, { allowed: true });

      await activateStoryBrain();
      const after = await get(author);
      assert.equal(after.status, 200);
      assert.equal(after.body.data?.allowed, false);
      assert.equal(after.body.data?.code, ACTIVE_STORY_BRAIN_BOOTSTRAP_CODE);

      assert.equal((await get(otherAuthor)).status, 403);
    } finally {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });
});
