import test from 'node:test';
import assert from 'node:assert/strict';
import { readerEvidence } from './reader-browser-evidence.mjs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';
import { chromium, expect } from '@playwright/test';
import { mockReadingLocators } from './helpers/reader-locators.mjs';
import { catalogFilterCheckbox, catalogFilterTrigger, openCatalogFilters } from './helpers/reader-filters.mjs';

test('reader catalog: cover cards, unified sorting, selectable filters and scroll navigation', { timeout: 120000 }, async () => {
  const output = await readerEvidence('storycraft-reader-catalog-');
  const server = await preview({ root: fileURLToPath(new URL('../', import.meta.url)), preview: { host: '127.0.0.1', port: 0 } });
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome' });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const image = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="300"><rect width="200" height="300" fill="#775f55"/><circle cx="100" cy="110" r="60" fill="#e9c899"/><text x="100" y="225" text-anchor="middle" fill="white" font-size="20">StoryCraft</text></svg>');
  const recentIso = new Date().toISOString();
  const oldIso = '2025-01-01T00:00:00Z';
  const novels = Array.from({ length: 30 }, (_, index) => ({ novelId: `novel-${index}`, authorId: 'author-1', title: `Hành trình qua những mùa gió ${index + 1}`, coverImageUrl: index === 1 ? null : image, genre: 'Fantasy', tags: ['Magic'], authorName: 'Hidden author', synopsis: 'Hidden synopsis', status: index % 2 ? 'COMPLETED' : 'ONGOING', chaptersCount: 12, viewsCount: 1250, likesCount: 99, updatedAt: oldIso, lastUpdatedAt: index === 0 ? recentIso : oldIso }));
  try {
    for (const width of [1440, 390]) for (const theme of ['light', 'dark']) {
      const context = await browser.newContext({ viewport: { width, height: 900 } });
      const page = await context.newPage();
      const errors = [];
      let searchParams;
      page.on('pageerror', error => errors.push(error.message));
      await page.addInitScript(theme => {
        localStorage.setItem('ephurin_access_token', 'fixture-token');
        localStorage.setItem('storycraft-theme', theme);
      }, theme);
      await page.route('**/api/v1/**', async route => {
        const url = new URL(route.request().url());
        let data = [];
        if (url.pathname.endsWith('/auth/me')) data = { userId: 'reader-1', username: 'reader', email: 'reader@example.invalid', role: 'READER', status: 'ACTIVE' };
        else if (url.pathname.endsWith('/reading/search')) { searchParams = url.searchParams; data = novels; }
        else if (url.pathname.endsWith('/reading/filters')) data = { genres: ['Fantasy', 'Đời thường'], tags: ['Magic', 'Adventure'] };
        else if (url.pathname.endsWith('/reading/novels/novel-0')) data = { ...novels[0], chapters: [] };
        else if (url.pathname.endsWith('/novels/novel-0/statistics')) data = { novelId: 'novel-0', totalWords: 1000, followersCount: 0, ratingAverage: null, ratingsCount: 0, isFollowing: false, myRating: null, myReview: null };
        else if (url.pathname.endsWith('/reading/history/me/novel-0')) data = null;
        await route.fulfill({ json: { success: true, data, meta: { totalPages: 1, totalItems: Array.isArray(data) ? data.length : 1 } } });
      });
      try {
        await mockReadingLocators(page, novels);
        await page.goto(`${base}/reader`);
        await expect(page.getByRole('heading', { name: /DANH SÁCH TRUYỆN/i })).toBeVisible();
        await expect(page.locator('.sc-catalog-title-count')).toHaveText('(30)');
        await expect(page.locator('.sc-catalog-story')).toHaveCount(30);
        const card = page.locator('.sc-catalog-story').first();
        await expect(card.locator('.sc-catalog-new-badge')).toHaveText('Mới');
        await expect(page.locator('.sc-catalog-story').nth(1).locator('.sc-catalog-new-badge')).toHaveCount(0);
        await expect(card).toContainText('12 chương');
        await expect(card).toContainText('1.250 lượt đọc');
        await expect(card).toContainText('Đang ra');
        await expect(card).toContainText('Fantasy');
        await expect(card).toContainText('Xem truyện');
        const cover = await card.locator('.sc-catalog-cover').boundingBox();
        assert.ok(cover.height / cover.width > 1.35);
        await expect(page.locator('#reader-sort')).toHaveCount(1);
        await expect(page.getByLabel('Thứ tự sắp xếp', { exact: true })).toHaveCount(0);
        await page.locator('#reader-sort').selectOption('wordCount:desc');
        await expect.poll(() => `${searchParams?.get('sort')}:${searchParams?.get('order')}`).toBe('wordCount:desc');
        await page.locator('#reader-sort').selectOption('title:asc');
        await expect.poll(() => `${searchParams?.get('sort')}:${searchParams?.get('order')}`).toBe('title:asc');
        await (await catalogFilterCheckbox(page, 'Fantasy')).check();
        await expect.poll(() => searchParams?.get('genres')).toBe('Fantasy');
        await (await catalogFilterCheckbox(page, 'Magic')).check();
        await expect.poll(() => searchParams?.get('tags')).toBe('Magic');
        await (await catalogFilterCheckbox(page, 'Fantasy')).uncheck();
        await expect.poll(() => searchParams?.get('genres')).toBe(null);
        if (width <= 820) {
          await page.keyboard.press('Escape');
          await expect(catalogFilterTrigger(page)).toBeFocused();
        }
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
        await page.screenshot({ path: path.join(output, `${width}-${theme}-catalog.png`) });
        await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name: 'Danh sách truyện', exact: true }).click();
        // Clearing the URL filters refetches the catalog. Wait for its final height
        // before scrolling; a transient skeleton can otherwise clamp scrollY to zero.
        await expect(page.locator('.sc-catalog-story')).toHaveCount(novels.length);
        await expect(page.getByRole('region', { name: 'Kết quả truyện' })).toHaveAttribute('aria-busy', 'false');
        await page.evaluate(() => document.fonts.ready);
        await page.getByRole('heading', { name: /DANH SÁCH TRUYỆN/i }).click();
        await expect.poll(() => page.evaluate(() => document.scrollingElement.scrollHeight - innerHeight)).toBeGreaterThan(700);
        await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
        await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
        await page.mouse.move(width / 2, 700);
        await page.mouse.wheel(0, 700);
        await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(600);
        await expect(page.locator('.sc-navbar')).toHaveClass(/sc-navbar-hidden/);
        await expect.poll(async () => (await page.locator('.sc-navbar').boundingBox()).y).toBeLessThan(0);
        await page.mouse.wheel(0, -200);
        await expect(page.locator('.sc-navbar')).not.toHaveClass(/sc-navbar-hidden/);
        await expect.poll(async () => (await page.locator('.sc-navbar').boundingBox()).y).toBe(0);
        await page.evaluate(() => window.scrollTo(0, 0));
        await card.getByRole('link', { name: `Đọc truyện: ${novels[0].title}`, exact: true }).click();
        await expect(page).toHaveURL(/\/truyen\/novel-0$/);
        await expect(page.locator('.sc-navbar')).not.toHaveClass(/sc-navbar-hidden/);

        await page.goto(`${base}/danh-sach?q=kiem+hiep&sort=title:asc&genre=Fantasy&tag=Magic&status=ONGOING`);
        const filters = await openCatalogFilters(page);
        await expect(filters.getByRole('checkbox', { name: 'Fantasy', exact: true })).toBeChecked();
        await filters.getByRole('button', { name: /Đặt lại bộ lọc/ }).click();
        await expect.poll(() => [...new URL(page.url()).searchParams.entries()].sort()).toEqual([
          ['q', 'kiem hiep'], ['sort', 'title:asc']
        ]);
        await expect.poll(() => searchParams?.get('q')).toBe('kiem hiep');
        await expect.poll(() => `${searchParams?.get('sort')}:${searchParams?.get('order')}`).toBe('title:asc');
        await expect(filters.getByRole('checkbox', { name: 'Fantasy', exact: true })).not.toBeChecked();
        assert.deepEqual(errors, []);
      } finally { await context.close(); }
    }
    console.log(`Reader screenshots: ${output}`);
  } finally {
    await browser.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
});
