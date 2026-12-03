/**
 * Format authentication API/network errors into clear user-facing messages.
 */
export function getAuthErrorMessage(err, fallback = 'Authentication failed. Please try again.') {
  const apiMessage = err?.response?.data?.message;
  if (typeof apiMessage === 'string' && apiMessage.trim()) {
    return apiMessage;
  }

  const status = err?.response?.status;
  if (!err?.response || status >= 500) {
    return 'Authentication service is temporarily unavailable. Please verify your connection or try again in a moment.';
  }

  return fallback;
}
