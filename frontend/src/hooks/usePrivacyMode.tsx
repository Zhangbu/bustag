import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { PRIVACY_STORAGE_KEY } from "../lib/storage";

export interface PrivacyState {
  privacy: boolean;
  boss: boolean;
  togglePrivacy: () => void;
  setPrivacy: (value: boolean) => void;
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

export function usePrivacyMode(): PrivacyState {
  const [privacy, setPrivacyState] = useState<boolean>(readInitialPrivacy);
  const [boss, setBoss] = useState(false);

  useEffect(() => {
    try {
      localStorage.setItem(PRIVACY_STORAGE_KEY, String(privacy));
    } catch {
      /* ignore */
    }
  }, [privacy]);

  const setPrivacy = useCallback((value: boolean) => setPrivacyState(value), []);
  const togglePrivacy = useCallback(() => setPrivacyState((value) => !value), []);
  const toggleBoss = useCallback(() => setBoss((value) => !value), []);
  const dismissBoss = useCallback(() => setBoss(false), []);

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
      togglePrivacy,
      setPrivacy,
      toggleBoss,
      dismissBoss,
    }),
    [privacy, boss, togglePrivacy, setPrivacy, toggleBoss, dismissBoss],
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
