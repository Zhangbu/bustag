import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { CheckCircle2, Info, X, XCircle } from "lucide-react";

type ToastTone = "success" | "error" | "info";

export interface ToastAction {
  label: string;
  onClick: () => void | Promise<void>;
}

export interface ToastOptions {
  tone?: ToastTone;
  duration?: number;
  action?: ToastAction;
}

interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
  action?: ToastAction;
  duration: number;
}

type PushToast = (message: string, options?: ToastOptions) => number;

const ToastContext = createContext<PushToast | null>(null);

const toneClasses: Record<ToastTone, string> = {
  success: "border-emerald-400/30 bg-[#121216]/95 text-zinc-100",
  error: "border-rose-400/30 bg-[#121216]/95 text-zinc-100",
  info: "border-white/[0.12] bg-[#121216]/95 text-zinc-100",
};

const toneIconClasses: Record<ToastTone, string> = {
  success: "text-emerald-400",
  error: "text-rose-400",
  info: "text-amber-400",
};

const icons = {
  success: CheckCircle2,
  error: XCircle,
  info: Info,
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextId = useRef(1);
  const timers = useRef(new Map<number, number>());

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
    const timer = timers.current.get(id);
    if (timer) {
      window.clearTimeout(timer);
      timers.current.delete(id);
    }
  }, []);

  const push = useCallback<PushToast>((message, options = {}) => {
    const id = nextId.current++;
    const item: ToastItem = {
      id,
      message,
      tone: options.tone ?? "info",
      action: options.action,
      duration: options.duration ?? (options.action ? 8000 : 4200),
    };
    setToasts((current) => [...current.slice(-3), item]);
    if (item.duration > 0) {
      const timer = window.setTimeout(() => dismiss(id), item.duration);
      timers.current.set(id, timer);
    }
    return id;
  }, [dismiss]);

  useEffect(() => {
    const storedTimers = timers.current;
    return () => {
      for (const timer of storedTimers.values()) window.clearTimeout(timer);
      storedTimers.clear();
    };
  }, []);

  const value = useMemo(() => push, [push]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-5 z-[80] flex flex-col items-center gap-2 px-4">
        {toasts.map((toast) => {
          const Icon = icons[toast.tone];
          return (
            <div
              key={toast.id}
              className={`animate-toast-in pointer-events-auto flex w-full max-w-xl items-center gap-3 rounded-2xl border px-4 py-3 text-sm shadow-2xl shadow-black/40 backdrop-blur-xl ${toneClasses[toast.tone]}`}
            >
              <Icon size={18} className={`shrink-0 ${toneIconClasses[toast.tone]}`} />
              <span className="min-w-0 flex-1 break-words">{toast.message}</span>
              {toast.action && (
                <button
                  type="button"
                  className="shrink-0 rounded-lg bg-amber-500/20 px-2.5 py-1 text-xs font-semibold text-amber-300 hover:bg-amber-500/30"
                  onClick={() => {
                    void Promise.resolve(toast.action?.onClick());
                    dismiss(toast.id);
                  }}
                >
                  {toast.action.label}
                </button>
              )}
              <button
                type="button"
                aria-label="关闭"
                className="shrink-0 rounded-lg p-1 opacity-70 hover:bg-white/10 hover:opacity-100"
                onClick={() => dismiss(toast.id)}
              >
                <X size={15} />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): PushToast {
  const context = useContext(ToastContext);
  if (!context) throw new Error("useToast must be used inside ToastProvider");
  return context;
}
