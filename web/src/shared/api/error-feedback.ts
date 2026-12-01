import axios from 'axios';

export class ApiClientError extends Error {
  constructor(input: { message: string; code: string; status: number; details?: unknown }) {
    super(input.message);
    this.name = 'ApiClientError';
    this.code = input.code;
    this.status = input.status;
    this.details = input.details;
  }

  readonly code: string;
  readonly status: number;
  readonly details?: unknown;
}

function property(value: unknown, key: string): unknown {
  if (typeof value !== 'object' || value === null || !Object.hasOwn(value, key)) return undefined;
  return Object.getOwnPropertyDescriptor(value, key)?.value;
}

export function apiResponseError(status: number, body: unknown, diagnostic = 'Invalid API response') {
  const envelopeError = property(body, 'error');
  const code = property(envelopeError, 'code');
  const message = property(envelopeError, 'message');
  return new ApiClientError({
    status,
    code: typeof code === 'string' && code ? code : `HTTP_${status}`,
    message: typeof message === 'string' ? message : diagnostic,
    details: property(envelopeError, 'details')
  });
}

export function isCanceledRequest(error: unknown): boolean {
  return axios.isCancel(error) || (axios.isAxiosError(error) && error.code === 'ERR_CANCELED')
    || (error instanceof Error && error.name === 'AbortError');
}

export function normalizeRequestError(error: unknown): unknown {
  if (isCanceledRequest(error) || !axios.isAxiosError<unknown>(error)) return error;
  if (error.response) return apiResponseError(error.response.status, error.response.data, error.message);
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return new ApiClientError({ status: 0, code: 'REQUEST_TIMEOUT', message: error.message });
  }
  if (error.code === 'ERR_NETWORK' || error.request) {
    return new ApiClientError({ status: 0, code: 'NETWORK_ERROR', message: error.message });
  }
  return error;
}

const systemError = 'Đã xảy ra lỗi hệ thống. Vui lòng thử lại sau.';
const loginRejected = 'Chưa thể đăng nhập. Hãy kiểm tra tài khoản và mật khẩu.';
const registrationRejected = 'Chưa thể tiếp tục đăng ký. Hãy kiểm tra thông tin hoặc thử đăng nhập.';
const googleRejected = 'Chưa thể đăng nhập bằng Google. Hãy thử lại hoặc dùng cách đăng nhập khác.';
const accessDenied = 'Bạn không có quyền thực hiện thao tác này.';
const providerUnavailable = 'Dịch vụ AI tạm thời không phản hồi. Bạn có thể tiếp tục viết và thử lại sau.';

const commonMessages: Readonly<Record<string, string>> = {
  AUTH_003: loginRejected,
  AUTH_004: loginRejected,
  AUTH_005: 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
  AUTH_006: 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
  AUTH_008: accessDenied,
  AUTH_009: 'Quyền truy cập đã thay đổi. Vui lòng đăng nhập lại.',
  AUTH_ACCOUNT_INACTIVE: 'Tài khoản của bạn hiện không hoạt động. Bạn có thể xem quyết định và gửi khiếu nại trên StoryCraft.',
  AUTH_EMAIL_CODE: 'Mã không đúng hoặc đã hết hiệu lực. Hãy kiểm tra lại hoặc yêu cầu mã mới.',
  AUTH_EMAIL_LINK: 'Liên kết xác thực không còn hiệu lực. Hãy nhập mã 8 số hoặc yêu cầu email mới.',
  AUTH_EMAIL_RECOVERY: 'Liên kết khôi phục không còn hiệu lực. Hãy mở email mới nhất.',
  AUTH_EMAIL_REGISTRATION_EXPIRED: 'Phiên đăng ký đã hết hạn. Hãy đăng ký lại hoặc mở liên kết khôi phục trong email.',
  AUTH_EMAIL_DELIVERY_LIMIT: 'Đã đạt giới hạn gửi email. Hãy dùng email đã nhận hoặc thử lại sau.',
  AUTH_EMAIL_RESEND_LIMIT: 'Đã hết lượt gửi lại. Hãy dùng email đã nhận hoặc đăng ký lại.',
  AUTH_EMAIL_UNAVAILABLE: 'Chưa gửi được email xác nhận. Vui lòng thử lại sau.',
  AUTH_EMAIL_BUSY: 'Hệ thống chưa thể gửi email xác nhận. Vui lòng thử lại sau.',
  AUTH_GOOGLE_CHALLENGE: 'Phiên đăng nhập Google đã hết hạn. Hãy thử lại.',
  AUTH_GOOGLE_CREDENTIAL: googleRejected,
  AUTH_GOOGLE_EMAIL: 'Hãy chọn tài khoản Google có địa chỉ email đã xác minh.',
  AUTH_GOOGLE_EMAIL_DOMAIN: 'Hãy chọn tài khoản Google có địa chỉ Gmail.',
  AUTH_GOOGLE_LINK_PASSWORD: 'Mật khẩu StoryCraft chưa đúng.',
  AUTH_GOOGLE_INACTIVE: googleRejected,
  AUTH_GOOGLE_LINK_CONFLICT: googleRejected,
  AUTH_GOOGLE_ORIGIN: googleRejected,
  AUTH_GOOGLE_DISABLED: 'Đăng nhập bằng Google hiện chưa khả dụng. Hãy dùng cách đăng nhập khác.',
  USER_004: 'Tên đăng nhập này chưa dùng được. Hãy chọn tên khác.',
  USER_005: registrationRejected,
  PAYMENT_002: 'Chương này cần mở khóa bằng xu.',
  PAYMENT_003: 'Số dư xu không đủ.',
  PAYMENT_009: 'Cổng thanh toán hiện chưa khả dụng. Vui lòng thử lại sau.',
  COMMENT_PRIVATE_TEXT_ONLY: 'Góp ý riêng chỉ hỗ trợ văn bản.',
  COMMENT_ANCHOR_REQUIRED: 'Hãy chọn đoạn truyện cần góp ý.',
  PRIVATE_COMMENTS_DISABLED: 'Góp ý riêng hiện chưa khả dụng.',
  GIF_UPLOAD_DISABLED: 'Chưa thể tải GIF cá nhân. Hãy chọn GIF từ kho có sẵn.',
  DISCUSSION_CONFLICT: 'Chủ đề hoặc bình luận đã thay đổi. Hãy tải lại trước khi thử lại.',
  DISCUSSION_SELF_REPORT: 'Bạn không thể báo cáo nội dung của chính mình.',
  REPORT_001: 'Bạn đã gửi báo cáo về nội dung này. Báo cáo đang được xem xét.',
  REPORT_RETRY: 'Trạng thái báo cáo đã thay đổi. Vui lòng gửi lại.',
  MEDIA_TOO_LARGE: 'Dữ liệu tải lên vượt quá dung lượng cho phép.',
  MEDIA_INVALID: 'Ảnh không hợp lệ. Hãy chọn một ảnh PNG, JPEG hoặc WebP.',
  MEDIA_RATE_LIMIT: 'Bạn đã tải ảnh nhiều lần. Vui lòng thử lại sau.',
  ADMIN_002: 'Hồ sơ đã được xử lý. Hãy tải lại để xem quyết định.',
  ADMIN_003: 'Vui lòng nhập lý do.',
  ADMIN_REASON: 'Vui lòng nhập lý do.',
  ADMIN_SELF: 'Bạn không thể thay đổi quyền của chính mình.',
  ADMIN_LAST: 'Cần giữ ít nhất một quản trị viên đang hoạt động.',
  CONTENT_REVIEW_STALE: 'Nội dung đã thay đổi. Hãy tải lại để xem bản mới nhất.',
  APPEAL_EXISTS: 'Bạn đã gửi khiếu nại cho quyết định này.',
  APPEAL_DECISION: 'Quyết định đã thay đổi hoặc chưa thể khiếu nại. Hãy tải lại danh sách quyết định.',
  APPEAL_GOOGLE_ACCOUNT: 'Chưa xác minh được bằng Google. Hãy thử lại hoặc dùng cách xác minh khác.',
  SELECTION_DUPLICATE: 'Bạn đã đề cử tác phẩm này.',
  SELECTION_INELIGIBLE: 'Tác phẩm chưa đủ điều kiện tuyển chọn.',
  SELECTION_STALE: 'Hồ sơ đã thay đổi. Hãy tải lại để xem thông tin mới nhất.',
  RECONSIDERATION_STALE: 'Hồ sơ đã thay đổi. Hãy tải lại để xem thông tin mới nhất.',
  SCHEDULE_DATE: 'Hãy chọn thời gian trong tương lai.',
  SCHEDULE_NOVEL: 'Hãy xuất bản tác phẩm trước khi đặt lịch đăng chương.',
  SCHEDULE_EMPTY: 'Hãy thêm nội dung chương trước khi đặt lịch.',
  IMPORT_CONFLICT: 'Chương đã thay đổi từ lần nhập trước. Hãy kiểm tra danh sách chương trước khi tiếp tục.',
  ESCALATION_RESOLVED: 'Hồ sơ chuyển cấp đã được xử lý. Hãy tải lại để xem quyết định.',
  MOD_PRIVILEGED_TARGET: 'Bạn không có quyền xử lý trực tiếp hồ sơ này.',
  MOD_LOCK_ADMIN: 'Bạn không có quyền khóa tài khoản quản trị viên.',
  AI_001: providerUnavailable,
  AI_RATE_LIMITED: 'AI đang xử lý nhiều yêu cầu. Bạn có thể tiếp tục viết và thử lại sau.',
  AI_PROVIDER_UNAVAILABLE: providerUnavailable,
  BRAINSTORM_PROVIDER_UNAVAILABLE: providerUnavailable,
  AI_SERVICE_502: providerUnavailable,
  AI_SERVICE_UNAVAILABLE: providerUnavailable,
  M0_NOT_ACTIVE: 'Hãy duyệt và kích hoạt thiết lập thế giới của truyện trước khi dùng mục này.',
  IDEA_BOOTSTRAP_RETRY_UNSUPPORTED: 'Không thể thử lại tác vụ tạo ý tưởng này. Hãy bắt đầu một tác vụ mới.',
  BRAIN_VERSION_CONFLICT: 'Bộ nhớ truyện đã thay đổi. Hãy tải lại và đối chiếu trước khi gửi lại.',
  SETUP_OPTIMISTIC_LOCK_CONFLICT: 'Thiết lập đã thay đổi. Hãy tải bản đã lưu để đối chiếu.',
  SETUP_VERSION_CONFLICT: 'Thiết lập đã thay đổi. Hãy tải bản đã lưu để đối chiếu.',
  STALE_BRAIN_VERSION: 'Bộ nhớ truyện đã thay đổi. Hãy tải lại và tạo lại đề xuất.',
  CHECKPOINT_CONFLICT: 'Dữ liệu đã thay đổi. Hãy tải lại để đối chiếu trước khi gửi lại.',
  INVALID_EVIDENCE: 'Chưa thể xác nhận dẫn chứng. Hãy kiểm tra và chọn lại đoạn trích.',
  INVALID_PROJECTION: 'Chưa thể áp dụng đề xuất. Hãy kiểm tra lại nội dung đề xuất.'
};

const operationMessages: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  'auth.register': {
    AUTH_001: 'Địa chỉ email chưa đúng định dạng.',
    AUTH_EMAIL_DOMAIN: 'Vui lòng dùng địa chỉ Gmail.',
    AUTH_EMAIL_RATE_LIMIT: 'Hãy tiếp tục phiên đăng ký trước hoặc mở liên kết khôi phục trong email đã nhận.'
  },
  'auth.resend': {
    AUTH_EMAIL_RATE_LIMIT: 'Hãy chờ trước khi yêu cầu gửi lại email.',
    AUTH_EMAIL_BROWSER: 'Hãy yêu cầu gửi lại email từ phiên đã đăng ký.'
  },
  'auth.verifyLink': {
    AUTH_EMAIL_BROWSER: 'Hãy mở liên kết trong trình duyệt đã đăng ký hoặc nhập mã 8 số.'
  },
  'auth.recover': {
    AUTH_EMAIL_BROWSER: 'Hãy mở lại liên kết khôi phục trong email mới nhất.'
  },
  'auth.cancelRegistration': {
    AUTH_EMAIL_BROWSER: 'Hãy hủy từ phiên đã đăng ký.'
  },
  'auth.session': {
    AUTH_002: 'Phiên đăng nhập không còn hiệu lực. Vui lòng đăng nhập lại.'
  },
  'auth.changePassword': {
    AUTH_003: 'Mật khẩu hiện tại chưa đúng.'
  },
  'appeal.verify': {
    AUTH_001: 'Chưa xác minh được thông tin. Hãy kiểm tra và thử lại.'
  },
  'wallet.verifyPayment': {
    PAYMENT_004: 'Chưa xác nhận được kết quả thanh toán. Hãy kiểm tra lịch sử ví trước khi thử lại.',
    PAYMENT_007: 'Chưa xác nhận được kết quả thanh toán. Hãy kiểm tra lịch sử ví trước khi thử lại.',
    PAYMENT_008: 'Chưa xác nhận được kết quả thanh toán. Hãy kiểm tra lịch sử ví trước khi thử lại.'
  },
  'media.upload': {
    MEDIA_TOO_LARGE: 'Ảnh vượt quá dung lượng cho phép.'
  },
  'chapter.schedule': {
    DRAFT_CONFLICT: 'Bản nháp đã thay đổi. Hãy tải lại chương trước khi đặt lịch.',
    SCHEDULE_STATE: 'Trạng thái chương đã thay đổi. Hãy tải lại trước khi thao tác.'
  }
};

type MessageOptions = { operation?: string; fallback?: string };

function lookup<T>(entries: Readonly<Record<string, T>>, key: string) {
  return Object.hasOwn(entries, key) ? entries[key] : undefined;
}

export function getApiErrorMessage(error: unknown): string;
export function getApiErrorMessage(error: unknown, options: MessageOptions): string | null;
export function getApiErrorMessage(error: unknown, options?: MessageOptions): string | null {
  if (isCanceledRequest(error)) return options ? null : '';
  if (!(error instanceof ApiClientError)) return options?.fallback ?? systemError;

  const { code, status, details } = error;
  const reason = property(details, 'reason');
  if (code === 'INVALID_EVIDENCE' && reason === 'alias_quote_required') {
    return 'Hãy chọn lại câu trích có cả hai tên, hoặc tạo một nhân vật mới.';
  }
  if (code === 'INVALID_PROJECTION' && reason === 'duplicate_event') {
    return 'Sự kiện này đã có trong bộ nhớ. Hãy từ chối đề xuất trùng.';
  }

  const operation = options?.operation ? lookup(operationMessages, options.operation) : undefined;
  const mapped = (operation && lookup(operation, code)) ?? lookup(commonMessages, code);
  if (mapped) return mapped;

  if (code === 'REQUEST_TIMEOUT' || status === 408 || status === 504) {
    return 'Máy chủ phản hồi quá lâu. Vui lòng thử lại.';
  }
  if (code === 'NETWORK_ERROR') return 'Không thể kết nối đến máy chủ. Vui lòng kiểm tra kết nối mạng.';
  if (status === 401) return options?.fallback ?? 'Vui lòng đăng nhập để tiếp tục.';
  if (status === 403) return accessDenied;
  if (status === 404) return options?.fallback ?? 'Không tìm thấy nội dung này.';
  if (status === 409) return options?.fallback ?? 'Chưa thể hoàn tất thao tác. Hãy tải lại trước khi thử lại.';
  if (status === 429) return 'Bạn đã thao tác nhiều lần. Vui lòng thử lại sau.';
  return options?.fallback ?? systemError;
}
