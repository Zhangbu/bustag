import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { AUTO_BLUR_STORAGE_KEY, PRIVACY_STORAGE_KEY } from "../lib/storage";

export interface PrivacyState {
  privacy: boolean;
  boss: boolean;
  autoBlurOnHide: boolean;
  togglePrivacy: () => void;
  setPrivacy: (value: boolean) => void;
  toggleAutoBlurOnHide: () => void;
  toggleBoss: () => void;
  dismissBoss: () => void;
}

const PrivacyContext = createContext<PrivacyState | null>(null);

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    target.isContentEditable
  );
}

function readInitialPrivacy(): boolean {
  try {
    const stored = localStorage.getItem(PRIVACY_STORAGE_KEY);
    return stored === null ? true : stored === "true";
  } catch {
    return true;
  }
}

function isMobileViewport(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(max-width: 767px)").matches;
}

function readInitialAutoBlur(): boolean {
  try {
    const stored = localStorage.getItem(AUTO_BLUR_STORAGE_KEY);
    if (stored !== null) return stored === "true";
  } catch {
    /* ignore */
  }
  return isMobileViewport();
}

export function usePrivacyMode(): PrivacyState {
  const [privacy, setPrivacyState] = useState<boolean>(readInitialPrivacy);
  const [boss, setBoss] = useState(false);
  const [autoBlurOnHide, setAutoBlurOnHide] = useState<boolean>(readInitialAutoBlur);

  useEffect(() => {
    try {
      localStorage.setItem(PRIVACY_STORAGE_KEY, String(privacy));
    } catch {
      /* ignore */
    }
  }, [privacy]);

  useEffect(() => {
    try {
      localStorage.setItem(AUTO_BLUR_STORAGE_KEY, String(autoBlurOnHide));
    } catch {
      /* ignore */
    }
  }, [autoBlurOnHide]);

  const setPrivacy = useCallback((value: boolean) => setPrivacyState(value), []);
  const togglePrivacy = useCallback(() => setPrivacyState((value) => !value), []);
  const toggleAutoBlurOnHide = useCallback(() => setAutoBlurOnHide((value) => !value), []);
  const toggleBoss = useCallback(() => setBoss((value) => !value), []);
  const dismissBoss = useCallback(() => setBoss(false), []);

  // Mobile privacy guard: blur as soon as the app is backgrounded (switching
  // to WeChat, locking the screen, or navigating away) so it is already
  // protected when the user returns.
  useEffect(() => {
    if (!autoBlurOnHide) return;
    const handleVisibility = () => {
      if (document.visibilityState === "hidden") {
        setPrivacyState(true);
      }
    };
    const handlePageHide = () => {
      setPrivacyState(true);
    };
    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("pagehide", handlePageHide);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("pagehide", handlePageHide);
    };
  }, [autoBlurOnHide]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (isEditableTarget(event.target)) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === "p") {
        event.preventDefault();
        setPrivacyState((value) => !value);
      } else if (key === "b") {
        event.preventDefault();
        setBoss((value) => !value);
      } else if (event.key === "Escape" && boss) {
        event.preventDefault();
        setBoss(false);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [boss]);

  return useMemo(
    () => ({
      privacy,
      boss,
      autoBlurOnHide,
      togglePrivacy,
      setPrivacy,
      toggleAutoBlurOnHide,
      toggleBoss,
      dismissBoss,
    }),
    [
      privacy,
      boss,
      autoBlurOnHide,
      togglePrivacy,
      setPrivacy,
      toggleAutoBlurOnHide,
      toggleBoss,
      dismissBoss,
    ],
  );
}

export function PrivacyProvider({ children }: { children: ReactNode }) {
  const value = usePrivacyMode();
  return <PrivacyContext.Provider value={value}>{children}</PrivacyContext.Provider>;
}

export function usePrivacy(): PrivacyState {
  const context = useContext(PrivacyContext);
  if (!context) {
    throw new Error("usePrivacy must be used inside PrivacyProvider");
  }
  return context;
}
