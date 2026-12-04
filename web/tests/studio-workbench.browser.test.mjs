import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { fileURLToPath } from 'node:url';
import { mkdtemp, readFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { build } from 'esbuild';
import { chromium, expect } from '@playwright/test';
import postcss from 'postcss';
import tailwindcss from 'tailwindcss';
import autoprefixer from 'autoprefixer';

test('Studio workbench: undo, literal replacements, formatting, notes, scenes, exports, offline recovery and isolation', { timeout: 180000 }, async () => {
  const output = await mkdtemp(path.join(os.tmpdir(), 'storycraft-studio-tools-'));
  const styles = await postcss([tailwindcss(), autoprefixer()]).process(await readFile(new URL('../src/styles.css', import.meta.url), 'utf8'), { from: fileURLToPath(new URL('../src/styles.css', import.meta.url)) });
  const bundle = await build({ stdin: { contents: "import '@fontsource/be-vietnam-pro/400.css';import '@fontsource/be-vietnam-pro/600.css';import '@fontsource-variable/material-symbols-outlined/full.css';import './tests/fixtures/author-ide-fixture.tsx';", resolveDir: fileURLToPath(new URL('../', import.meta.url)), loader: 'tsx' }, loader: { '.woff': 'dataurl', '.woff2': 'dataurl' }, bundle: true, write: false, outfile: 'app.js', format: 'iife', jsx: 'automatic', define: { 'import.meta.env.VITE_API_BASE_URL': '"/api/v1"', 'process.env.NODE_ENV': '"test"' } });
  const server = createServer((req, res) => { res.setHeader('Content-Type', req.url === '/app.js' ? 'text/javascript' : req.url === '/app.css' ? 'text/css' : 'text/html;charset=utf-8'); res.end(req.url === '/app.js' ? bundle.outputFiles.find(file => file.path.endsWith('.js')).contents : req.url === '/app.css' ? styles.css + '\n' + bundle.outputFiles.find(file => file.path.endsWith('.css')).text : '<!doctype html><html lang="vi"><head><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/app.css"></head><body class="sc-author-theme"><div id="root"></div><script src="/app.js"></script></body></html>'); });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve)); let browser;
  try {
    browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome', headless: true });
    for (const mobile of [false, true]) {
      const context = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1440, height: 900 }, hasTouch: mobile, reducedMotion: mobile ? 'reduce' : 'no-preference' });
      const page = await context.newPage(), errors = []; page.on('pageerror', error => errors.push(error.message));
      let version = 1, savedContent = 'An gặp Bình. Anam đứng ngoài.\n\n---\n\n**Cảnh hai**\n\nAn nói “Xin chào 🌙”.', conflict = false;
      const initial = savedContent;
      const originalSavedAt = '2026-11-02T03:15:00Z';
      const nextSavedAt = '2026-11-02T05:42:00Z';
      let savedAt = originalSavedAt, malformedAck = false, blockedSave = false;
      let draftWrites = 0, draftReads = 0;
      let snapshotFails = false, snapshotRequests = 0;
      const schedule = { status: 'PENDING', scheduledAt: '2099-01-01T12:00:00Z' };
      const chapter = () => ({ chapterId: 'chapter-1', novelId: 'novel-1', title: 'Chương thử', chapterNumber: 1, status: 'DRAFT', content: savedContent, isVip: false, priceCoins: 0, draftVersion: version, draft: { content: savedContent, title: 'Chương thử', version, updatedAt: savedAt }, publicationSchedule: schedule });
      const otherChapter = { chapterId: 'chapter-2', novelId: 'novel-1', title: 'Chương thứ hai', chapterNumber: 2, status: 'DRAFT', content: 'Nội dung của chương khác.', isVip: false, priceCoins: 0, draftVersion: 1 };
      await page.addInitScript(() => { window.testConfig = { accounts: [{ token: 'fixture-token', userId: 'author-1', novelId: 'novel-1', chapterIds: ['chapter-1','chapter-2'] }] }; });
      await page.route('**/api/v1/**', async route => {
        const url = new URL(route.request().url()), method = route.request().method(); let data = [];
        if (url.pathname.endsWith('/novels/me')) data = [{ novelId: 'novel-1', title: 'Truyện thử' }];
        else if (url.pathname.endsWith('/novels/novel-1/chapters')) data = [chapter(), otherChapter];
        else if (url.pathname.endsWith('/novels/novel-1')) data = { novelId: 'novel-1', title: 'Truyện thử' };
        else if (url.pathname.endsWith('/chapters/chapter-1/schedule') && method === 'DELETE') {
          return route.fulfill({ status: 409, json: { error: { code: 'SCHEDULE_STATE' } } });
        }
        else if (url.pathname.endsWith('/chapters/chapter-1/revisions/snapshot') && method === 'POST') {
          snapshotRequests++;
          if (snapshotFails) return route.fulfill({ status: 503, json: { error: { code: 'SYS_001' } } });
        }
        else if (url.pathname.endsWith('/chapters/chapter-1/revisions')) {
          data = [{ revisionId: 'revision-1', content: 'Bản đã lưu trước đó.', createdAt: originalSavedAt, wordCount: 5 }];
        }
        else if (url.pathname.endsWith('/chapters/chapter-1')) {
          if (method === 'PATCH') {
            const body = route.request().postDataJSON();
            draftWrites++;
            if (blockedSave) return route.fulfill({ status: 503, json: { error: { code: 'SYS_001', message: 'raw system marker' } } });
            if (conflict || body.expectedVersion !== version) return route.fulfill({ status: 409, json: { error: { message: 'Xung đột phiên bản' } } });
            savedContent = body.content;
            savedAt = nextSavedAt;
            version++;
            if (malformedAck) {
              malformedAck = false;
              return route.fulfill({ json: { data: { ...chapter(), draft: null } } });
            }
          } else draftReads++;
          data = chapter();
        }
        else if (url.pathname.endsWith('/chapters/chapter-2')) data = otherChapter;
        await route.fulfill({ json: { data, meta: { totalPages: 1 } } });
      });
      try {
        await page.goto('http://127.0.0.1:' + server.address().port);
        const editor = page.locator('textarea.sc-manuscript');
        const rich = page.getByRole('textbox', { name: 'Nội dung bản thảo', exact: true });
        await expect(editor).toHaveValue(initial);
        await expect(page.locator('.sc-save-time')).toHaveText('· 10:15');
        // Phones keep chapter settings in the "Thêm" sheet (C03/V2-06).
        if (mobile) await page.getByRole('button',{name:'Thêm',exact:true}).click();
        await page.locator('.sc-studio-settings-controls').getByRole('button',{name:'Lịch sử bản thảo',exact:true}).click();
        await expect(page.getByRole('dialog',{name:'Lịch sử bản thảo',exact:true})).toBeVisible();await page.keyboard.press('Escape');
        if (mobile) await page.getByRole('button',{name:'Thêm',exact:true}).click();
        await page.locator('.sc-studio-settings-controls').getByRole('button',{name:'Lên lịch',exact:true}).click();
        const scheduleDialog = page.getByRole('dialog', { name: 'Lên lịch xuất bản chương', exact: true });
        await expect(scheduleDialog).toBeVisible();
        await scheduleDialog.getByLabel('Ngày giờ gửi duyệt').fill('2000-01-01T12:00');
        await expect(scheduleDialog.getByText('Hãy chọn thời gian trong tương lai.', { exact: true })).toBeVisible();
        const cancellation = page.waitForResponse(response => response.request().method() === 'DELETE' && response.url().endsWith('/chapters/chapter-1/schedule'));
        await scheduleDialog.getByRole('button', { name: 'Hủy lịch', exact: true }).click();
        assert.equal((await cancellation).status(), 409);
        await expect(scheduleDialog.getByRole('alert')).toContainText('Trạng thái chương đã thay đổi.');
        await expect(scheduleDialog.getByText(/^Lịch hiện tại:/)).toBeVisible();
        await page.keyboard.press('Escape');
        if (!mobile) { await page.screenshot({path:path.join(output,'compact-desktop.png')});assert.ok(await page.locator('.sc-studio-command-row').evaluate(el => el.getBoundingClientRect().height <= 48));assert.ok(await page.locator('.sc-format-toolbar').evaluate(el => el.getBoundingClientRect().height <= 56)); }
        if (mobile) await page.evaluate(() => window.setTheme('dark'));
        await rich.focus(); await page.keyboard.press('Control+f');
        await expect(page.getByRole('textbox', { name: 'Tìm trong bản thảo', exact: true })).toBeFocused();
        await expect(page.getByRole('textbox', { name: 'Thay bằng', exact: true })).toHaveCount(0);
        await page.getByRole('button', { name: 'Chỉnh sửa', exact: true }).click();await page.getByRole('menuitem', { name: 'Thay thế', exact: true }).click();
        await page.getByRole('textbox', { name: 'Tìm trong bản thảo', exact: true }).fill('An');
        await page.getByRole('checkbox', { name: 'Nguyên từ' }).check();
        await page.getByRole('textbox', { name: 'Thay bằng', exact: true }).fill('$&');
        await page.getByRole('button', { name: 'Thay tất cả (2)', exact: true }).click();
        const replaced = initial.replace('An gặp', () => '$& gặp').replace('An nói', () => '$& nói');
        await expect(editor).toHaveValue(replaced);
        await page.getByRole('button', { name: 'Hoàn tác nội dung', exact: true }).click();await expect(editor).toHaveValue(initial);
        await page.getByRole('button', { name: 'Làm lại nội dung', exact: true }).click();await expect(editor).toHaveValue(replaced);
        await rich.focus();await page.keyboard.press('Control+z');await expect(editor).toHaveValue(initial);
        await page.keyboard.press('Control+Shift+z');await expect(editor).toHaveValue(replaced);
        await page.getByRole('button', { name: 'Đóng công cụ', exact: true }).click();
        await editor.evaluate(el => { el.dispatchEvent(new CustomEvent('studio-select-source', { detail: { start: 0, end: 2 }, cancelable: true })); });
        await page.keyboard.press('Control+b');await expect(editor).toHaveValue('**$&**' + replaced.slice(2));
        await page.keyboard.press('Control+b');await expect(editor).toHaveValue(replaced);
        await page.keyboard.press('Control+b');await expect(editor).toHaveValue('**$&**' + replaced.slice(2));
        await page.getByRole('button', { name: 'Xem', exact: true }).click();await page.getByRole('menuitem', { name: 'Xem bản định dạng', exact: true }).click();
        await expect(page.getByRole('dialog', { name: 'Xem bản định dạng' }).locator('strong').first()).toHaveText('$&');
        await page.keyboard.press('Escape');
        await rich.fill('**Đậm**\n\n<script>window.studioInjected=true</script>');
        await page.getByRole('button', { name: 'Xem', exact: true }).click();await page.getByRole('menuitem', { name: 'Xem bản định dạng', exact: true }).click();
        await expect(page.getByRole('dialog', { name: 'Xem bản định dạng' }).locator('script')).toHaveCount(0);
        assert.equal(await page.evaluate(() => window.studioInjected), undefined);
        await page.keyboard.press('Escape');
        await page.getByRole('button', { name: 'Tệp', exact: true }).click();
        const htmlDownloadEvent = page.waitForEvent('download');await page.getByRole('menuitem', { name: 'Tải bản định dạng HTML', exact: true }).click();
        const htmlText = await readFile(await (await htmlDownloadEvent).path(), 'utf8');
        assert.ok(htmlText.includes('&lt;script&gt;'));assert.ok(!htmlText.includes('<script>'));
        await rich.focus();await page.keyboard.press('Control+z');
        await expect(editor).toHaveValue('**$&**' + replaced.slice(2));
        await page.getByRole('button', { name: 'Xem', exact: true }).click();await page.getByRole('menuitem', { name: 'Cảnh (2)', exact: true }).click();
        await page.locator('.sc-studio-scene-list button').nth(1).click();
        assert.ok(await editor.evaluate(el => el.selectionStart > el.value.indexOf('---')));
        await page.getByRole('button', { name: 'Ghi chú', exact: true }).click();
        await page.getByRole('tab', {name:'Sổ tay chương',exact:true}).click();await page.getByRole('textbox', { name: 'Ghi chú riêng', exact: true }).fill('Nhớ giữ bí mật nhân vật 🌙.');
        await page.getByRole('button', { name: 'Đóng công cụ', exact: true }).click();
        await page.getByRole('button', { name: 'Xem', exact: true }).click();await page.getByRole('menuitem', { name: 'Thống kê & mục tiêu', exact: true }).click();
        await page.getByRole('spinbutton', { name: 'Mục tiêu số từ', exact: true }).fill('2000');
        await expect(page.getByRole('progressbar')).toBeVisible();await page.keyboard.press('Escape');
        await page.getByRole('button', { name: 'Tệp', exact: true }).click();
        const downloadEvent = page.waitForEvent('download');await page.getByRole('menuitem', { name: 'Tải văn bản TXT', exact: true }).click();
        const downloaded = await downloadEvent;
        assert.match(downloaded.suggestedFilename(), /\.txt$/);
        const plainExport = await readFile(await downloaded.path(), 'utf8');
        assert.ok(plainExport.includes('$& gặp Bình.'));assert.ok(plainExport.includes('Cảnh hai'));assert.ok(!plainExport.includes('**'));
        await rich.focus();await page.keyboard.press('Control+s');
        await expect.poll(() => savedContent).toBe('**$&**' + replaced.slice(2));
        await expect.poll(() => page.evaluate(() => localStorage.getItem('storycraft-draft:author-1:chapter-1'))).toBe(null);
        if (mobile) await page.getByTitle('Đóng/Mở thanh danh sách chương', { exact: true }).click();
        await page.locator('.sc-studio-sidebar').getByText('Chương thứ hai', { exact: true }).click();await expect(editor).toHaveValue(otherChapter.content);
        await expect(page.getByRole('button', { name: 'Hoàn tác nội dung', exact: true })).toBeDisabled();
        await page.getByRole('button', { name: 'Ghi chú', exact: true }).click();await page.getByRole('tab', {name:'Sổ tay chương',exact:true}).click();await expect(page.getByRole('textbox', { name: 'Ghi chú riêng', exact: true })).toHaveValue('');
        await page.getByRole('button', { name: 'Đóng công cụ', exact: true }).click();
        if (mobile) await page.getByTitle('Đóng/Mở thanh danh sách chương', {exact:true}).click();
        await page.locator('.sc-studio-sidebar').getByText('Chương thử', { exact: true }).click();await expect(editor).toHaveValue('**$&**' + replaced.slice(2));
        if (mobile) await page.getByTitle('Đóng/Mở thanh danh sách chương', { exact: true }).click();
        await context.setOffline(true);
        await rich.press('Control+a');await rich.press('Control+Backslash');
        await rich.fill('Bản thảo ngoại tuyến 🌙.');
        await expect(page.getByText('Ngoại tuyến · kiểm tra trạng thái lưu trước khi rời trang', { exact: true })).toBeVisible();
        await expect.poll(() => page.evaluate(() => localStorage.getItem('storycraft-draft:author-1:chapter-1'))).toContain('Bản thảo ngoại tuyến');
        await new Promise(resolve => setTimeout(resolve, 1600));await context.setOffline(false);
        await expect.poll(() => savedContent).toBe('Bản thảo ngoại tuyến 🌙.');
        await page.reload();await expect(editor).toHaveValue('Bản thảo ngoại tuyến 🌙.');
        if (mobile) { await page.evaluate(() => window.setTheme('dark'));await expect(page.locator('html')).toHaveAttribute('data-theme','dark'); }
        await expect(page.getByRole('button', { name: 'Hoàn tác nội dung', exact: true })).toBeDisabled();
        await page.getByRole('button', { name: 'Ghi chú', exact: true }).click();await page.getByRole('tab', {name:'Sổ tay chương',exact:true}).click();await expect(page.getByRole('textbox', { name: 'Ghi chú riêng', exact: true })).toHaveValue('Nhớ giữ bí mật nhân vật 🌙.');
        await page.getByRole('button', { name: 'Đóng công cụ', exact: true }).click();
        await page.screenshot({ path: path.join(output, `${mobile ? 'mobile-dark' : 'desktop-light'}-writing.png`) });
        const canonical = editor;
        await rich.fill('An gặp **Bình**.');
        await canonical.evaluate(el => { const start=el.value.indexOf('Bình');el.dispatchEvent(new CustomEvent('studio-select-source',{detail:{start,end:start+4},cancelable:true})); });
        await page.getByRole('button',{name:'Chỉnh sửa',exact:true}).click();await page.getByRole('menuitem',{name:'Đổi vùng chọn thành CHỮ HOA',exact:true}).click();
        await expect(canonical).toHaveValue('An gặp **BÌNH**.');await expect(rich.locator('strong')).toHaveText('BÌNH');await expect(rich).toBeFocused();
        await page.keyboard.press('Control+Backslash');await expect(canonical).toHaveValue('An gặp BÌNH.');await expect(rich.locator('strong')).toHaveCount(0);
        await page.keyboard.press('Control+z');await expect(canonical).toHaveValue('An gặp **BÌNH**.');
        await page.getByRole('button',{name:'Chỉnh sửa',exact:true}).click();await page.getByRole('menuitem',{name:'Đổi vùng chọn thành chữ thường',exact:true}).click();
        await expect(canonical).toHaveValue('An gặp **bình**.');await expect(rich).toBeFocused();
        await page.getByRole('button',{name:'Xem',exact:true}).click();await page.getByRole('menuitem',{name:'Hẹp · dòng ngắn',exact:true}).click();
        await expect(page.locator('.sc-writing-studio')).toHaveAttribute('data-writing-width','narrow');
        if (!mobile) {
          await context.grantPermissions(['clipboard-read','clipboard-write']);
          const openContext = async () => { await canonical.evaluate(el => {const start=el.value.indexOf('bình');el.dispatchEvent(new CustomEvent('studio-select-source',{detail:{start,end:start+4},cancelable:true}));});const box=await page.evaluate(()=>{const r=getSelection().getRangeAt(0).getBoundingClientRect();return {x:r.x+5,y:r.y+5};});await page.mouse.click(box.x,box.y,{button:'right'}); };
          await openContext();await page.getByRole('menuitem',{name:'Sao chép',exact:false}).click();
          assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),'bình');await expect(rich).toBeFocused();
          await openContext();await page.getByRole('menuitem',{name:'Cắt',exact:false}).click();
          await expect(canonical).toHaveValue('An gặp .');await rich.focus();await page.keyboard.press('Control+z');await expect(canonical).toHaveValue('An gặp **bình**.');
          await page.evaluate(()=>navigator.clipboard.writeText('Mai 🌙'));
          await openContext();await page.getByRole('menuitem',{name:'Dán văn bản',exact:false}).click();await expect(canonical).toHaveValue('An gặp **Mai 🌙**.');
        }
        await page.getByRole('button',{name:'Xem',exact:true}).click();await page.getByRole('menuitem',{name:'Vừa · mặc định',exact:true}).click();
        await rich.fill('Một');await page.keyboard.press('End');await page.keyboard.press('Enter');await page.keyboard.insertText('Hai 🌙');
        assert.equal((await canonical.inputValue()).replace(/\n+/g, '\n'), 'Một\nHai 🌙');
        await rich.fill('Đoạn một 🌙.\n\nĐoạn hai cần ghi chú.');
        await canonical.evaluate(el => el.dispatchEvent(new CustomEvent('studio-select-source', { detail: { start: 0, end: 8 }, cancelable: true })));
        // Phones reach the format controls from the "Thêm" sheet (C03/V2-06); tapping one closes the sheet.
        if (mobile) { await page.getByRole('button',{name:'Thêm',exact:true}).tap(); await page.getByTitle('In đậm (**văn bản**)', { exact: true }).tap(); } else await page.getByTitle('In đậm (**văn bản**)', { exact: true }).click();
        await expect(rich.locator('strong')).toHaveText('Đoạn một');
        await expect(canonical).toHaveValue('**Đoạn một** 🌙.\n\nĐoạn hai cần ghi chú.');
        if (mobile) await page.getByRole('button',{name:'Thêm',exact:true}).click();
        await page.getByTitle('In nghiêng (*văn bản*)', { exact: true }).click();
        await expect(rich.locator('em')).toHaveText('Đoạn một');
        await expect(rich.locator('strong em')).toHaveText('Đoạn một');
        await expect(canonical).toHaveValue('***Đoạn một*** 🌙.\n\nĐoạn hai cần ghi chú.');
        await canonical.evaluate(el => { const start = el.value.indexOf('Đoạn hai'); el.dispatchEvent(new CustomEvent('studio-select-source', { detail: { start, end: el.value.length }, cancelable: true })); });
        await page.getByRole('button', { name: 'Ghi chú', exact: true }).click();
        await page.getByRole('button', {name:'Đóng công cụ',exact:true}).click();
        await canonical.evaluate(el => { const start = el.value.indexOf('Đoạn hai'); el.dispatchEvent(new CustomEvent('studio-select-source', { detail: { start, end: el.value.length }, cancelable: true })); });
        if (mobile) await page.keyboard.press('Control+Alt+m');
        else {
          const box = await page.evaluate(() => {const r=getSelection().getRangeAt(0).getBoundingClientRect();return {x:r.x+10,y:r.y+5};});
          await page.mouse.click(box.x,box.y,{button:'right'});
          await expect(page.getByRole('menuitem',{name:'Thêm ghi chú đoạn',exact:false})).toBeVisible();
          await page.screenshot({path:path.join(output,'desktop-context-menu.png')});
          await page.getByRole('menuitem',{name:'Thêm ghi chú đoạn',exact:false}).click();
        }
        await expect(page.getByRole('complementary',{name:'Ghi chú chương',exact:true})).toBeVisible();
        await expect(page.getByRole('textbox',{name:'Nội dung ghi chú đoạn',exact:true})).toBeFocused();
        await page.getByRole('textbox', { name: 'Nội dung ghi chú đoạn', exact: true }).fill('Sửa lời thoại ở đoạn này.');
        await page.getByRole('button', { name: 'Lưu ghi chú đoạn', exact: true }).click();
        await expect(page.getByRole('textbox', { name: 'Sửa ghi chú đoạn', exact: true })).toHaveValue('Sửa lời thoại ở đoạn này.');
        await page.getByRole('searchbox',{name:'Tìm ghi chú',exact:true}).fill('không tồn tại');
        await expect(page.getByRole('textbox',{name:'Sửa ghi chú đoạn',exact:true})).toHaveCount(0);
        await page.getByRole('searchbox',{name:'Tìm ghi chú',exact:true}).fill('');
        await page.getByRole('button',{name:'Đánh dấu đã xử lý',exact:true}).click();
        await page.getByRole('combobox',{name:'Trạng thái ghi chú',exact:true}).selectOption('resolved');
        await page.getByRole('button',{name:'Mở lại',exact:true}).click();
        await page.getByRole('combobox',{name:'Trạng thái ghi chú',exact:true}).selectOption('open');
        await page.getByRole('button', { name: 'Đóng công cụ', exact: true }).click();
        await canonical.evaluate(el => el.dispatchEvent(new CustomEvent('studio-select-source', { detail: { start: 0, end: 0 }, cancelable: true })));
        await page.keyboard.insertText('Mở đầu. ');
        const formattedSaved = await canonical.inputValue();
        await page.keyboard.press('Control+s');await expect.poll(() => savedContent).toBe(formattedSaved);
        await expect.poll(() => page.evaluate(() => localStorage.getItem('storycraft-draft:author-1:chapter-1'))).toBe(null);
        await page.reload();await expect(canonical).toHaveValue(formattedSaved);await expect(rich.locator('strong em')).toContainText('Đoạn một');
        if (mobile) await page.evaluate(() => window.setTheme('dark'));
        await page.getByRole('button', { name: 'Ghi chú', exact: true }).click();await page.getByRole('button', { name: 'Tới đoạn', exact: true }).click();
        assert.equal(await page.evaluate(() => getSelection().toString()), 'Đoạn hai cần ghi chú.');
        await page.keyboard.press('Backspace');
        await expect(page.getByText('Đoạn gốc đã bị thay hoặc xóa; ghi chú được giữ lại.', { exact: true })).toBeVisible();
        await page.screenshot({ path: path.join(output, `${mobile ? 'mobile-dark' : 'desktop-light'}-passage-notes.png`) });
        await page.getByRole('button', { name: 'Đóng công cụ', exact: true }).click();
        await page.getByRole('button', { name: 'Tệp', exact: true }).click();await page.getByRole('menuitem', { name: 'Xuất bản thảo', exact: true }).click();
        await expect(page.getByRole('dialog', { name: 'Xuất bản thảo', exact: true })).toBeVisible();
        await page.getByRole('combobox', { name: 'Định dạng xuất', exact: true }).selectOption('txt');
        const chosenDownload = page.waitForEvent('download');await page.getByRole('button', { name: 'Xuất tệp', exact: true }).click();assert.match((await chosenDownload).suggestedFilename(), /\.txt$/);
        await rich.press('Control+a');await rich.press('Control+Backslash');
        if (!mobile) {
          await expect.poll(() => page.locator('.sc-save-status').getAttribute('data-status')).toBe('saved');
          const readsBefore = draftReads, writesBefore = draftWrites;
          malformedAck = true;
          await rich.fill('Đã gửi nhưng phản hồi lưu thiếu dữ liệu.');
          await rich.focus();await page.keyboard.press('Control+s');
          const saveError = page.getByRole('alert').filter({ hasText: 'Chưa thể lưu bản nháp.' });
          await expect(saveError).toHaveCount(1);
          await expect(page.locator('.sc-save-status')).toHaveAttribute('data-status', 'error');
          await expect(editor).toHaveValue('Đã gửi nhưng phản hồi lưu thiếu dữ liệu.');
          await saveError.getByRole('button', { name: 'Thử lưu lại' }).click();
          await expect(page.locator('.sc-save-status')).toHaveAttribute('data-status', 'saved');
          await expect(page.locator('.sc-save-time')).toHaveText('· 12:42');
          assert.equal(draftReads, readsBefore + 1);
          assert.equal(draftWrites, writesBefore + 1);

          blockedSave = true;
          await page.evaluate(() => {
            const setItem = Storage.prototype.setItem;
            Storage.prototype.setItem = function (key, value) {
              if (key === 'storycraft-draft:author-1:chapter-1') throw new DOMException('Test storage blocked', 'QuotaExceededError');
              return setItem.call(this, key, value);
            };
          });
          await rich.fill('Giữ nội dung khi không có bản dự phòng.');
          await rich.focus();await page.keyboard.press('Control+s');
          await expect(saveError).toContainText('Nội dung vẫn ở trên trang này.');
          await expect(saveError).not.toContainText('Có bản dự phòng trên máy.');
          await expect(page.getByText('raw system marker')).toHaveCount(0);
          await expect(editor).toHaveValue('Giữ nội dung khi không có bản dự phòng.');

          snapshotFails = true;
          await page.locator('.sc-studio-settings-controls').getByRole('button', { name: 'Lịch sử bản thảo', exact: true }).click();
          const history = page.getByRole('dialog', { name: 'Lịch sử bản thảo', exact: true });
          const historyAlerts = history.getByRole('alert');
          await history.getByRole('button', { name: 'Lưu mốc hiện tại' }).click();
          await expect(historyAlerts.filter({ hasText: 'Chưa lưu được mốc bản thảo' })).toBeVisible();
          await expect(historyAlerts.filter({ hasText: 'Chưa thể lưu bản nháp.' })).toHaveCount(1);
          await history.getByRole('radio').check();
          const restore = history.getByRole('button', { name: 'Khôi phục bản đã chọn' });
          await restore.click();
          await expect(historyAlerts.filter({ hasText: 'Chưa khôi phục được bản thảo' })).toBeVisible();
          await expect(historyAlerts.filter({ hasText: 'Chưa lưu được mốc bản thảo' })).toHaveCount(0);
          snapshotFails = false;
          const writesBeforeRestore = draftWrites;
          await restore.click();
          await expect.poll(() => draftWrites).toBeGreaterThan(writesBeforeRestore);
          await expect(restore).toBeEnabled();
          await expect(historyAlerts).toHaveCount(1);
          await expect(historyAlerts).toContainText('Chưa thể lưu bản nháp.');
          assert.equal(snapshotRequests, 3);
          await expect(editor).toHaveValue('Giữ nội dung khi không có bản dự phòng.');
          await page.keyboard.press('Escape');

          blockedSave = false;
          await saveError.getByRole('button', { name: 'Thử lưu lại' }).click();
          await expect(page.locator('.sc-save-status')).toHaveAttribute('data-status', 'saved');
        }
        conflict = true;await rich.fill('Bản đang sửa khi có xung đột');await rich.focus();await page.keyboard.press('Control+s');
        await expect(page.getByRole('alert').filter({ hasText: 'Hãy đối chiếu với bản trên máy chủ' })).toHaveCount(1);
        await expect(editor).toHaveValue('Bản đang sửa khi có xung đột');assert.notEqual(savedContent, 'Bản đang sửa khi có xung đột');
        await page.screenshot({ path: path.join(output, `${mobile ? 'mobile-dark' : 'desktop-light'}-studio.png`) });
        assert.deepEqual(errors, []);
      } catch (error) { await page.screenshot({path:path.join(output,'failure.png')});console.log('Failure state',output,await page.locator('[data-radix-popper-content-wrapper]').evaluateAll(elements=>elements.map(el=>({text:el.textContent,state:el.querySelector('[data-state]')?.getAttribute('data-state'),box:el.getBoundingClientRect().toJSON()}))));throw error; } finally { await context.setOffline(false);await context.close(); }
    }
    console.log('Studio screenshots:', output);
  } finally { await browser?.close();await new Promise(resolve => server.close(resolve)); }
});
