"""Labels never read values of editable fields."""

SAFE_LABEL_JS = r"""
const safeLabel = (el) => {
  const editable = el.matches('input,textarea,select,[contenteditable]:not([contenteditable=false])');
  const name = el.getAttribute('aria-label') || el.getAttribute('placeholder') ||
      el.getAttribute('title') || el.getAttribute('alt') || '';
  if (editable) return name || (el.type === 'password' ? '[protected]' : '[field]');
  return el.innerText || name || '';
};
"""
