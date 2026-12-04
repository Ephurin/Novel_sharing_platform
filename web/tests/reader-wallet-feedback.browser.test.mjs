import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';
import { chromium, expect } from '@playwright/test';

test('VNPay return distinguishes unconfirmed, pending and verified results', { timeout: 60000 }, async () => {
  const server = await preview({ root: fileURLToPath(new URL('../', import.meta.url)), preview: { host: '127.0.0.1', port: 0 } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome' });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(() => localStorage.setItem('ephurin_access_token', 'fixture-token'));
    await page.route('**/api/v1/**', async route => {
      const { pathname, searchParams } = new URL(route.request().url());
      if (pathname.endsWith('/auth/me')) {
        return route.fulfill({ json: { success: true, data: {
          userId: 'reader-1', username: 'reader', email: 'reader@example.invalid', role: 'READER', status: 'ACTIVE'
        } } });
      }

      if (!pathname.endsWith('/wallet/vnpay/return')) return route.fulfill({ json: { success: true, data: [] } });
      const scenario = searchParams.get('vnp_TxnRef');
      if (scenario === 'invalid') {
        return route.fulfill({
          status: 400,
          json: { success: false, error: { code: 'PAYMENT_007', message: 'Internal signature verification failed' } }
        });
      }
      const data = {
        status: scenario === 'complete' ? 'SUCCESS' : scenario === 'pending' ? 'PENDING' : 'FAILED',
        amountCoins: 100,
        responseCode: scenario === 'unknown' ? '__proto__' : '24'
      };
      return route.fulfill({ json: { success: true, data } });
    });

    const result = page.getByTestId('vnpay-return-result');
    const scenarios = [
      ['invalid', 'unconfirmed', 'Chưa xác nhận được kết quả thanh toán. Hãy kiểm tra lịch sử ví trước khi thử lại.'],
      ['unknown', 'failed', 'Hãy kiểm tra lịch sử ví trước khi thử lại.'],
      ['canceled', 'failed', 'Bạn đã huỷ giao dịch trên trang VNPay.'],
      ['pending', 'pending', 'Giao dịch đang chờ xử lý'],
      ['complete', 'success', 'Đã nạp 100 xu vào ví']
    ];
    for (const [scenario, status, message] of scenarios) {
      await page.goto(`${base}/vi/ket-qua-thanh-toan?vnp_TxnRef=${scenario}`);
      await expect(result).toHaveAttribute('data-status', status);
      await expect(result.getByText(message, { exact: true })).toBeVisible();
      await expect(result.getByText(/PAYMENT_007|Internal signature|__proto__/)).toHaveCount(0);
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
});
