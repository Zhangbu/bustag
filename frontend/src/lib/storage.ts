/** Local-storage keys and small helpers shared by hooks and pages. */

export const THEME_STORAGE_KEY = "bustag.theme";
export const PRIVACY_STORAGE_KEY = "bustag.privacy";
export const AUTO_BLUR_STORAGE_KEY = "bustag.auto-blur-on-hide";
const DEFAULT_PASSWORD_KEY = "bustag.default-password";

export function hasDefaultPasswordFlag(): boolean {
  try {
    return localStorage.getItem(DEFAULT_PASSWORD_KEY) === "true";
  } catch {
    return false;
  }
}

export function markDefaultPassword(value: boolean): void {
  try {
    if (value) {
      localStorage.setItem(DEFAULT_PASSWORD_KEY, "true");
    } else {
      localStorage.removeItem(DEFAULT_PASSWORD_KEY);
    }
  } catch {
    /* private mode or quota exceeded */
  }
}
