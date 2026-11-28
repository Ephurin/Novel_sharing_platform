import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import pg from 'pg';
import { MongoClient } from 'mongodb';

const cwd = fileURLToPath(new URL('../', import.meta.url));
const name = `ephurin_test_admin_backend_${Date.now()}`;
const controlUrl =
  process.env.ADMIN_TEST_POSTGRES_URL || 'postgresql://postgres:postgres@localhost:5432/postgres';
const pgUrl = new URL(controlUrl);
pgUrl.pathname = `/${name}`;
const mongoUrl = new URL(process.env.ADMIN_TEST_MONGO_URL || 'mongodb://localhost:27017');
mongoUrl.pathname = `/${name}`;
const control = new pg.Client({ connectionString: controlUrl });
const mongo = new MongoClient(mongoUrl.toString());
const env = {
  ...process.env,
  DOTENV_CONFIG_PATH: path.join(cwd, '.env.example'),
  DATABASE_URL: pgUrl.toString(),
  MONGODB_URI: mongoUrl.toString(),
  EPHURIN_ALLOW_TEST_DB_MUTATIONS: '1',
  EPHURIN_EXPECTED_TEST_DB: name,
  NODE_ENV: 'test',
  // Tests never reach a live LLM provider; fixtures such as writing-drafts refuse to run unless both are 'false'.
  LIVE_FREE_TIER_ENABLED: process.env.LIVE_FREE_TIER_ENABLED ?? 'false',
  LIVE_UPSTREAM_FORWARDING: process.env.LIVE_UPSTREAM_FORWARDING ?? 'false'
};
const tsx = path.join(cwd, 'node_modules/tsx/dist/cli.mjs');
let result = 1;
const run = (args) =>
  spawnSync(process.execPath, [tsx, ...args], { cwd, env, windowsHide: true, stdio: 'inherit' })
    .status ?? 1;

// Some backend tests read the AI service's tables (schema "narrative", e.g. writing-drafts.postgres.test.ts).
// Those come from the ai-service Alembic migrations, applied to the same disposable database when a Python
// with Alembic is available (PYTHON, else python on PATH). Without it the backend suite runs as before.
const aiServiceDir = path.join(cwd, '..', 'ai-service');
const python = process.env.PYTHON || 'python';
const hasAlembic = () =>
  spawnSync(python, ['-c', 'import alembic, psycopg, sqlalchemy'], { cwd: aiServiceDir, windowsHide: true, stdio: 'ignore' })
    .status === 0;
const migrateAiService = () => {
  const aiUrl = new URL(pgUrl);
  aiUrl.protocol = 'postgresql+psycopg:';
  return spawnSync(python, ['-m', 'alembic', 'upgrade', 'head'], {
    cwd: aiServiceDir, windowsHide: true, stdio: 'inherit', env: { ...env, DATABASE_URL: aiUrl.toString() }
  }).status ?? 1;
};
await control.connect();
try {
  await control.query(`create database ${name}`);
  if (run(['src/core/database/migrate.ts']) !== 0) throw new Error('Migration failed');
  if (hasAlembic()) {
    if (migrateAiService() !== 0) throw new Error('AI service migration failed');
  } else {
    console.warn('[isolated-tests] No Python with Alembic: the "narrative" schema is not created; tests that read it will fail.');
  }
  result = run([
    '--test',
    '--test-reporter=tap',
    '--test-concurrency=1',
    ...(process.argv.slice(2).length ? process.argv.slice(2) : ['src/**/*.test.ts'])
  ]);
} finally {
  await mongo.connect();
  await mongo.db().dropDatabase();
  await mongo.close();
  await control.query(`drop database if exists ${name} with (force)`);
  await control.end();
  console.log(JSON.stringify({ isolatedDatabase: name, cleanedUp: true, exitCode: result }));
}
process.exitCode = result;
