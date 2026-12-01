import assert from 'node:assert/strict';
import { test } from 'node:test';
import { AxiosError, CanceledError } from 'axios';
import * as web from '../src/shared/api/error-feedback';
import * as mobile from '../../mobile/src/api/error-feedback';

for (const [name, feedback] of [['web', web], ['mobile', mobile]] as const) {
  test(`${name} ignores technical messages, details, and malformed responses`, () => {
    const secret = 'Ngoại lệ SQL SELECT secret FROM users /internal/endpoint';
    for (const body of [
      '<html>stack trace</html>', { error: secret }, { error: { code: [], message: secret } },
      { error: { code: 'NEW_UNKNOWN_ERROR', message: secret, details: { raw: secret } } },
      { error: { code: '__proto__', message: secret } }
    ]) {
      const error = feedback.apiResponseError(500, body);
      assert.equal(error.status, 500);
      assert.equal(feedback.getApiErrorMessage(error), 'Đã xảy ra lỗi hệ thống. Vui lòng thử lại sau.');
    }
    assert.equal(feedback.getApiErrorMessage(new Error(secret), { fallback: 'Chưa lưu được bản thảo.' }), 'Chưa lưu được bản thảo.');
  });

  test(`${name} preserves codes used by callers and uses context to select feedback`, () => {
    const response = (status: number, code: string) => feedback.apiResponseError(status, { error: { code, message: code } });
    assert.equal(feedback.getApiErrorMessage(response(401, 'AUTH_003')), feedback.getApiErrorMessage(response(403, 'AUTH_004')));
    assert.equal(feedback.getApiErrorMessage(response(400, 'AUTH_001'), { operation: 'auth.register' }), 'Địa chỉ email chưa đúng định dạng.');
    assert.notEqual(feedback.getApiErrorMessage(response(429, 'AUTH_EMAIL_RATE_LIMIT'), { operation: 'auth.register' }),
      feedback.getApiErrorMessage(response(429, 'AUTH_EMAIL_RATE_LIMIT'), { operation: 'auth.resend' }));
    assert.equal(response(402, 'PAYMENT_003').code, 'PAYMENT_003');
    assert.equal(feedback.getApiErrorMessage(response(402, 'PAYMENT_003')), 'Số dư xu không đủ.');
    assert.equal(feedback.getApiErrorMessage(response(401, 'AUTH_005')), 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
    for (const [status, text] of [
      [401, 'Vui lòng đăng nhập để tiếp tục.'], [403, 'Bạn không có quyền thực hiện thao tác này.'],
      [404, 'Không tìm thấy nội dung này.'], [409, 'Chưa thể hoàn tất thao tác. Hãy tải lại trước khi thử lại.'],
      [429, 'Bạn đã thao tác nhiều lần. Vui lòng thử lại sau.']
    ] as const) {
      assert.equal(feedback.getApiErrorMessage(response(status, 'NEW_UNKNOWN_ERROR')), text);
    }
  });

  test(`${name} distinguishes intentional cancellation, network and timeout`, () => {
    for (const canceled of [new CanceledError(), new DOMException('stop', 'AbortError')]) {
      assert.equal(feedback.normalizeRequestError(canceled), canceled);
      assert.equal(feedback.getApiErrorMessage(canceled, { operation: 'reader.search' }), null);
    }
    assert.equal(feedback.getApiErrorMessage(feedback.normalizeRequestError(new AxiosError('raw', 'ECONNABORTED'))),
      'Máy chủ phản hồi quá lâu. Vui lòng thử lại.');
    assert.equal(feedback.getApiErrorMessage(feedback.normalizeRequestError(new AxiosError('raw', 'ERR_NETWORK'))),
      'Không thể kết nối đến máy chủ. Vui lòng kiểm tra kết nối mạng.');
  });
}
