import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';
import { chromium, expect } from '@playwright/test';

test('AuthLanding supports password signup, explicit link confirmation, keyboard tabs, theme and login', { timeout: 90000 }, async () => {
  const server = await createServer({
    root: fileURLToPath(new URL('../', import.meta.url)),
    server: { host: '127.0.0.1', port: 0 }
  });
  await server.listen();
  const port = server.httpServer.address().port;
  const base = `http://127.0.0.1:${port}`;
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome' });
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const page = await context.newPage();
    const errors = [];
    let registrationRequests = 0;
    let resendRequests = 0;
    let loginRequests = 0;
    let pending = false;
    const pendingRegistration = {
      registrationId: '6e32f264-731c-445e-9965-5e1ff6a90062', email: 'reader@gmail.com',
      expiresAt: new Date(Date.now() + 3_600_000).toISOString(), resendAfterSeconds: 60, resendsRemaining: 3
    };
    page.on('pageerror', (err) => errors.push(err.message));

    await page.route('**/api/v1/**', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith('/auth/google/challenge')) {
        await route.fulfill({ json: { success: true, data: null } });
        return;
      }
      if (url.pathname.endsWith('/auth/register/pending')) {
        await route.fulfill({ json: { success: true, data: pending ? pendingRegistration : null } });
        return;
      }
      if (url.pathname.endsWith('/auth/register/cancel')) {
        assert.deepEqual(route.request().postDataJSON(), { registrationId: pendingRegistration.registrationId });
        pending = false;
        await route.fulfill({ status: 204 });
        return;
      }
      if (url.pathname.endsWith('/auth/register')) {
        registrationRequests++;
        assert.deepEqual(route.request().postDataJSON(), {
          username: 'reader_test', email: 'reader@gmail.com', password: 'MatKhauAnToan123!'
        });
        if (registrationRequests === 1) {
          await route.fulfill({ status: 503, json: { success: false, error: {
            code: 'AUTH_EMAIL_UNAVAILABLE', message: 'Chưa gửi được email xác nhận. Vui lòng thử lại sau.'
          } } });
          return;
        }
        pending = true;
        await route.fulfill({ status: 202, json: { success: true, data: pendingRegistration } });
        return;
      }
      if (url.pathname.endsWith('/auth/register/resend')) {
        resendRequests++;
        assert.deepEqual(route.request().postDataJSON(), { registrationId: pendingRegistration.registrationId });
        await route.fulfill({ status: 202, json: { success: true, data: pendingRegistration } });
        return;
      }
      if (url.pathname.endsWith('/auth/login')) {
        const body = route.request().postDataJSON();
        assert.equal(body.identifier, 'tacgia@vidu.vn');
        assert.equal(body.password, 'MatKhauAnToan123!');
        loginRequests++;
        if (loginRequests <= 2) {
          const locked = loginRequests === 2;
          await route.fulfill({ status: locked ? 403 : 401, json: { success: false, error: {
            code: locked ? 'AUTH_004' : 'AUTH_003', message: locked ? 'Account locked' : 'Invalid credentials'
          } } });
          return;
        }
        await route.fulfill({
          json: {
            success: true,
            data: {
              accessToken: 'test-token',
              user: { userId: 'u-1', username: 'tacgia', email: 'tacgia@vidu.vn', role: 'AUTHOR', status: 'ACTIVE' }
            }
          }
        });
        return;
      }
      await route.fulfill({ json: { success: true, data: [] } });
    });

    await page.clock.install();
    await page.goto(`${base}/login`);
    await expect(page.locator('.sc-author-theme.auth-shell')).toBeVisible();
    await expect(page.getByText('Ephurin Web')).toHaveCount(0);
    await expect(page.getByText(/OAuth callback/i)).toHaveCount(0);

    // Password must NOT be prefilled with sample credentials
    const passwordInput = page.locator('input[autocomplete="current-password"]');
    await expect(passwordInput).toHaveValue('');

    const loginForm = page.getByRole('tabpanel');
    const signIn = loginForm.getByRole('button', { name: 'Đăng nhập', exact: true });
    const accountField = loginForm.getByLabel('Email hoặc tên đăng nhập', { exact: true });
    await expect(page.getByRole('link', { name: 'Quyết định & khiếu nại' })).toHaveAttribute('href', '/khieu-nai');
    await signIn.click();
    await expect(accountField).toBeFocused();
    await expect(accountField).toHaveAttribute('aria-invalid', 'true');
    await expect(accountField).toHaveAccessibleDescription('Vui lòng nhập email hoặc tên đăng nhập.');
    assert.equal(loginRequests, 0);

    await accountField.fill('tacgia@vidu.vn');
    await passwordInput.fill('MatKhauAnToan123!');
    for (let attempt = 1; attempt <= 2; attempt++) {
      await signIn.click();
      const rejection = 'Tên đăng nhập hoặc mật khẩu chưa đúng.';
      await expect.poll(() => loginRequests).toBe(attempt);
      await expect(loginForm.getByRole('alert').filter({ hasText: rejection })).toHaveCount(1);
      await expect(page.getByRole('link', { name: 'Quyết định & khiếu nại' })).toBeVisible();
    }
    await accountField.fill('');
    await passwordInput.fill('');

    // Keyboard tab switch: Đăng nhập <-> Đăng ký
    const loginTab = page.getByRole('tab', { name: 'Đăng nhập', exact: true });
    const registerTab = page.getByRole('tab', { name: 'Đăng ký', exact: true });
    await loginTab.focus();
    await page.keyboard.press('ArrowRight');
    await expect(registerTab).toHaveAttribute('aria-selected', 'true');
    const form = page.getByRole('tabpanel');
    assert.deepEqual(await form.locator('input').evaluateAll(inputs => inputs.map(input =>
      input.labels[0]?.textContent?.replace(/\s*\*\s*$/, '').trim()
    )), ['Tên đăng nhập', 'Mật khẩu', 'Nhập lại mật khẩu', 'Email']);
    const confirmation = form.getByLabel('Nhập lại mật khẩu', { exact: true });
    await form.getByLabel('Tên đăng nhập', { exact: true }).fill('reader_test');
    await form.locator('input[autocomplete="new-password"]').first().fill('MatKhauAnToan123!');
    await confirmation.fill('MatKhauSai123!');
    await form.getByLabel('Email', { exact: true }).fill('reader@gmail.com');
    const signup = form.getByRole('button', { name: 'Tạo tài khoản', exact: true });
    await signup.click();
    await expect(confirmation).toBeFocused();
    await expect(confirmation).toHaveAttribute('aria-invalid', 'true');
    await expect(form.getByText('Mật khẩu xác nhận chưa khớp.')).toBeVisible();
    assert.equal(registrationRequests, 0);
    await confirmation.fill('MatKhauAnToan123!');
    await signup.click();
    await expect(form.getByRole('alert')).toContainText('Chưa gửi được email xác nhận');
    assert.equal(registrationRequests, 1);
    await form.getByRole('button', { name: 'Thử gửi lại email', exact: true }).click();
    await expect(page.getByRole('link', { name: 'Mở Gmail', exact: true })).toHaveAttribute('href', 'https://mail.google.com/');
    const codeField = page.getByLabel('Mã xác nhận', { exact: true });
    await expect(codeField).toHaveCount(0);
    const resend = page.getByRole('button', { name: /^Gửi lại email/ });
    await expect(resend).toBeDisabled();
    await page.getByRole('button', { name: 'Dùng mã 8 số', exact: true }).click();
    await expect(codeField).toBeVisible();
    await codeField.fill('12345678');
    await page.clock.fastForward(61_000);
    await expect(resend).toBeEnabled();
    await resend.click();
    await expect(page.getByRole('status')).toContainText('Đã gửi lại email xác nhận');
    await expect(codeField).toHaveValue('');
    await expect(resend).toBeDisabled();
    assert.equal(registrationRequests, 2);
    assert.equal(resendRequests, 1);

    await page.reload();
    await expect(page.getByRole('heading', { name: 'Xác nhận email' })).toBeVisible();
    await page.getByRole('button', { name: 'Dùng mã 8 số' }).click();
    await expect(codeField).toBeVisible();
    assert.equal(registrationRequests, 2);
    await page.getByRole('button', { name: 'Hủy để đăng ký lại' }).click();
    await page.getByRole('button', { name: 'Xác nhận hủy phiên' }).click();
    await expect(registerTab).toHaveAttribute('aria-selected', 'true');
    await registerTab.focus();
    await page.keyboard.press('ArrowLeft');
    await expect(loginTab).toHaveAttribute('aria-selected', 'true');

    // Verify Remember me & Forgot password dialog on Login tab
    const rememberBox = page.getByLabel('Ghi nhớ đăng nhập', { exact: true });
    await expect(rememberBox).toBeVisible();
    await rememberBox.check();
    await page.getByRole('button', { name: 'Quên mật khẩu?', exact: true }).click();
    await expect(page.getByRole('dialog')).toContainText('chưa được máy chủ hỗ trợ');
    await page.getByRole('button', { name: 'Đã hiểu', exact: true }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);

    // Fill fields and verify theme switch does not clear form input
    const identifierInput = page.getByLabel('Email hoặc tên đăng nhập', { exact: true });
    await identifierInput.fill('tacgia@vidu.vn');
    await passwordInput.fill('MatKhauAnToan123!');

    await page.getByRole('button', { name: 'Giao diện tối', exact: true }).click();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await expect(identifierInput).toHaveValue('tacgia@vidu.vn');
    await expect(passwordInput).toHaveValue('MatKhauAnToan123!');

    // Check mobile viewport overflow
    await page.setViewportSize({ width: 375, height: 812 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);

    // Submit login using the exact single submit button role; verify remembered identifier without plaintext password
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await expect(page).toHaveURL(/\/sang-tac$/);
    assert.equal(await page.evaluate(() => localStorage.getItem('storycraft_remember_identifier')), 'tacgia@vidu.vn');
    assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes('MatKhauAnToan123!')), false);
    assert.deepEqual(errors, []);
    await context.close();

    const linkContext = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const linkPage = await linkContext.newPage();
    const token = 'x'.repeat(43);
    let verificationRequests = 0;
    await linkPage.route('**/api/v1/**', async (route) => {
      if (new URL(route.request().url()).pathname.endsWith('/auth/register/verify-link')) {
        verificationRequests++;
        assert.equal(route.request().method(), 'POST');
        assert.deepEqual(route.request().postDataJSON(), { token });
        await route.fulfill({ status: 201, json: { success: true, data: {
          accessToken: 'link-session',
          user: { userId: 'u-2', username: 'reader_test', email: 'reader@gmail.com', role: 'READER', status: 'ACTIVE' }
        } } });
        return;
      }
      await route.fulfill({ json: { success: true, data: [] } });
    });
    await linkPage.goto(`${base}/verify-email#token=${token}`);
    await expect(linkPage).toHaveURL(`${base}/xac-thuc-email#token=${token}`);
    await expect(linkPage.getByRole('heading', { name: 'Xác nhận email' })).toBeVisible();
    assert.equal(verificationRequests, 0);
    await linkPage.getByRole('button', { name: 'Xác nhận tài khoản', exact: true }).click();
    await expect(linkPage).toHaveURL(`${base}/`);
    assert.equal(verificationRequests, 1);
    await linkContext.close();

    const googleContext = await browser.newContext();
    await googleContext.addInitScript(() => {
      let finishSignIn;
      window.google = { accounts: { id: {
        initialize: ({ callback }) => { finishSignIn = callback; },
        renderButton: (mount) => {
          const button = document.createElement('button');
          button.textContent = 'Tiếp tục bằng Google';
          button.onclick = () => finishSignIn({ credential: 'first-time-google' });
          mount.appendChild(button);
        }
      } } };
    });
    const googlePage = await googleContext.newPage();
    let googleSignups = 0;
    await googlePage.route('**/api/v1/**', async (route) => {
      const pathname = new URL(route.request().url()).pathname;
      let data = null;
      if (pathname.endsWith('/auth/google/challenge')) data = { clientId: 'test.apps.googleusercontent.com', nonce: 'test-nonce' };
      if (pathname.endsWith('/auth/google')) {
        googleSignups++;
        assert.deepEqual(route.request().postDataJSON(), { credential: 'first-time-google' });
        data = { accessToken: 'google-test-token', user: { userId: 'google-reader', role: 'READER' } };
      }
      await route.fulfill({ json: { success: true, data } });
    });
    await googlePage.goto(`${base}/login`);
    await expect(googlePage.getByText(/Tài khoản tạo bằng Google dùng trên web/)).toHaveCount(0);
    const signInTab = googlePage.getByRole('tab', { name: 'Đăng nhập' });
    await expect(signInTab).toHaveAttribute('aria-selected', 'true');
    await expect(googlePage.getByText('Đăng nhập / Đăng ký với Google')).toBeVisible();
    await googlePage.getByRole('tab', { name: 'Đăng ký' }).click();
    await expect(googlePage.getByText('Đăng nhập / Đăng ký với Google')).toBeVisible();
    await signInTab.click();
    await googlePage.getByRole('button', { name: 'Tiếp tục bằng Google' }).click();
    await expect(googlePage).toHaveURL(`${base}/`);
    assert.equal(googleSignups, 1);
    await googleContext.close();

    const retryContext = await browser.newContext();
    const retryPage = await retryContext.newPage();
    const signed = '?vnp_TxnRef=fixture&vnp_OrderInfo=a%20b%2Bc&vnp_SecureHash=test';
    let returnQuery = '';
    await retryPage.route('**/api/v1/**', async (route) => {
      const url = new URL(route.request().url());
      let data = null;
      if (url.pathname.endsWith('/auth/login')) {
        data = { accessToken: 'wallet-fixture-token', user: { userId: 'wallet-reader', role: 'READER', status: 'ACTIVE' } };
      } else if (url.pathname.endsWith('/wallet/vnpay/return')) {
        returnQuery = url.search;
        data = { status: 'SUCCESS', amountCoins: 100 };
      }
      await route.fulfill({ json: { success: true, data } });
    });
    await retryPage.goto(base + '/wallet/vnpay-return' + signed);
    await expect(retryPage).toHaveURL(base + '/dang-nhap');
    await retryPage.locator('input[autocomplete="username"]').fill('wallet-reader');
    await retryPage.locator('input[autocomplete="current-password"]').fill('FixturePassword123!');
    await retryPage.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await expect(retryPage).toHaveURL(base + '/vi/ket-qua-thanh-toan' + signed);
    await expect(retryPage.getByTestId('vnpay-return-result')).toHaveAttribute('data-status', 'success');
    assert.equal(returnQuery, signed);
    await retryContext.close();
  } finally {
    await browser.close();
    await server.close();
  }
});


test('Session restore keeps a credential through a temporary or malformed response and clears a confirmed expired session', { timeout: 90000 }, async () => {
  const server = await createServer({
    root: fileURLToPath(new URL('../', import.meta.url)),
    server: { host: '127.0.0.1', port: 0 }
  });
  await server.listen();
  const base = 'http://127.0.0.1:' + server.httpServer.address().port;
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome' });
  try {
    const page = await browser.newPage();
    const token = 'stored-session';
    await page.addInitScript((value) => localStorage.setItem('ephurin_access_token', value), token);
    let attempts = 0;
    await page.route('**/api/v1/**', async (route) => {
      const url = new URL(route.request().url());
      if (!url.pathname.endsWith('/auth/me')) {
        await route.fulfill({ json: { success: true, data: null } });
        return;
      }
      assert.equal(route.request().headers().authorization, 'Bearer ' + token);
      attempts++;
      const reply = attempts === 1
        ? { status: 503, json: { success: false, error: { code: 'SYS_001', message: 'stacktrace internal host' } } }
        : attempts === 2 ? { status: 200, json: { success: true, data: { role: 'ADMIN' } } }
          : { status: 401, json: { success: false, error: { code: 'AUTH_005', message: 'Access token expired' } } };
      await route.fulfill(reply);
    });

    await page.goto(base + '/thu-vien');
    const retry = page.getByRole('button', { name: 'Thử lại', exact: true });
    for (const attempt of [1, 2]) {
      await expect(retry).toBeVisible();
      assert.equal(attempts, attempt);
      await expect(page.getByRole('heading', { name: 'Thư viện của tôi' })).toHaveCount(0);
      assert.equal(await page.evaluate(() => localStorage.getItem('ephurin_access_token')), token);
      await retry.click();
    }
    await expect(page.getByRole('alert')).toContainText('Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
    assert.equal(await page.evaluate(() => localStorage.getItem('ephurin_access_token')), null);
    assert.equal(attempts, 3);
  } finally {
    await browser.close();
    await server.close();
  }
});

test('Session restore lets a guest browse or sign in again even if a pending retry responds later', { timeout: 60000 }, async () => {
  const server = await createServer({
    root: fileURLToPath(new URL('../', import.meta.url)),
    server: { host: '127.0.0.1', port: 0 }
  });
  await server.listen();
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const browser = await chromium.launch({ headless: true, channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome' });
  const releaseRetry = Promise.withResolvers();
  try {
    const oldUser = { userId: 'old-user', email: 'old@example.test', username: 'old-user', role: 'AUTHOR', status: 'ACTIVE' };
    const newUser = { userId: 'new-user', email: 'new@example.test', username: 'new-user', role: 'READER', status: 'ACTIVE' };
    const denied = { status: 403, json: { success: false, error: { code: 'ADMIN_ENTITLEMENT_MISSING', message: 'Internal entitlement detail' } } };
    const protectedPage = await browser.newPage();
    await protectedPage.addInitScript(() => localStorage.setItem('ephurin_access_token', 'old-token'));
    const retryStarted = Promise.withResolvers();
    let authRequests = 0;
    await protectedPage.route('**/api/v1/**', async (route) => {
      const pathname = new URL(route.request().url()).pathname;
      if (pathname.endsWith('/auth/me')) {
        if (++authRequests === 1) return route.fulfill(denied);
        retryStarted.resolve();
        await releaseRetry.promise;
        return route.fulfill({ json: { success: true, data: oldUser } });
      }
      if (pathname.endsWith('/auth/login')) {
        return route.fulfill({ json: { success: true, data: { accessToken: 'new-token', user: newUser } } });
      }
      await route.fulfill({ json: { success: true, data: [] } });
    });
    await protectedPage.goto(base + '/thu-vien');
    await expect(protectedPage.getByRole('alert')).toBeVisible();
    assert.equal(await protectedPage.evaluate(() => localStorage.getItem('ephurin_access_token')), 'old-token');
    await protectedPage.getByRole('button', { name: 'Thử lại', exact: true }).click();
    await retryStarted.promise;
    const abortedRetry = protectedPage.waitForEvent('requestfailed', request => request.url().endsWith('/auth/me'));
    await protectedPage.getByRole('button', { name: 'Đăng nhập lại', exact: true }).click();
    await abortedRetry;
    await expect(protectedPage).toHaveURL(/\/dang-nhap$/);
    assert.equal(await protectedPage.evaluate(() => localStorage.getItem('ephurin_access_token')), null);
    await protectedPage.getByLabel('Email hoặc tên đăng nhập', { exact: true }).fill(newUser.email);
    await protectedPage.locator('input[autocomplete=current-password]').fill('NewStoryCraft123!');
    await protectedPage.getByRole('tabpanel').getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await expect(protectedPage).toHaveURL(base + '/thu-vien');
    releaseRetry.resolve();
    await expect(protectedPage.getByRole('heading', { name: 'Thư viện của tôi' })).toBeVisible();
    await expect(protectedPage.getByRole('button', { name: 'Tài khoản new-user', exact: true })).toBeVisible();
    assert.equal(await protectedPage.evaluate(() =>
      localStorage.getItem('ephurin_access_token') ?? sessionStorage.getItem('ephurin_access_token')
    ), 'new-token');

    const guestPage = await browser.newPage();
    await guestPage.addInitScript(() => localStorage.setItem('ephurin_access_token', 'old-token'));
    await guestPage.route('**/api/v1/**', (route) => route.fulfill(
      route.request().url().endsWith('/auth/me') ? denied : { json: { success: true, data: [] } }
    ));
    await guestPage.goto(base + '/');
    await expect(guestPage.getByRole('alert')).toBeVisible();
    await guestPage.getByRole('button', { name: 'Tiếp tục với tư cách khách', exact: true }).click();
    await expect(guestPage.getByRole('link', { name: /Đăng nhập/ }).first()).toBeVisible();
    assert.equal(await guestPage.evaluate(() => localStorage.getItem('ephurin_access_token')), null);
  } finally {
    releaseRetry.resolve();
    await browser.close();
    await server.close();
  }
});
