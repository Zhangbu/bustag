import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { clamp } from "../lib/utils";

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-col gap-2 sm:mb-5 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-zinc-900 dark:text-white sm:text-2xl">
          {title}
        </h1>
        {description && (
          <p className="mt-0.5 max-w-2xl text-sm text-zinc-500 dark:text-zinc-400">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Spinner({ label = "加载中…" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 py-12 text-sm text-zinc-500 dark:text-zinc-400">
      <span className="h-5 w-5 animate-spin rounded-full border-2 border-zinc-300 border-t-amber-500 dark:border-zinc-700 dark:border-t-amber-400" />
      {label}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon?: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="card flex flex-col items-center justify-center gap-3 px-6 py-16 text-center">
      {Icon && (
        <span className="rounded-2xl bg-amber-500/10 p-3 text-amber-500 dark:text-amber-400">
          <Icon size={22} />
        </span>
      )}
      <div>
        <p className="font-semibold text-zinc-800 dark:text-zinc-100">{title}</p>
        {description && (
          <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">{description}</p>
        )}
      </div>
      {action}
    </div>
  );
}

export function StatCard({
  label,
  value,
  valueTitle,
  valueClassName = "",
  hint,
  icon: Icon,
  accent = "text-amber-500 dark:text-amber-400",
}: {
  label: string;
  value: ReactNode;
  valueTitle?: string;
  valueClassName?: string;
  hint?: string;
  icon?: LucideIcon;
  accent?: string;
}) {
  return (
    <div className="card flex items-start justify-between gap-3 p-4">
      <div className="min-w-0 flex-1">
        <p className="text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
          {label}
        </p>
        <p
          className={`mt-2 text-2xl font-bold text-zinc-900 dark:text-white ${valueClassName}`}
          title={valueTitle}
        >
          {value}
        </p>
        {hint && <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">{hint}</p>}
      </div>
      {Icon && (
        <span className={`shrink-0 rounded-xl bg-zinc-100 p-2 dark:bg-white/[0.05] ${accent}`}>
          <Icon size={18} />
        </span>
      )}
    </div>
  );
}

export function ProgressBar({
  value,
  total,
  status,
}: {
  value: number;
  total: number;
  status?: string;
}) {
  const percent = total > 0 ? clamp(Math.round((value / total) * 100), 0, 100) : value > 0 ? 100 : 0;
  const color =
    status === "failed"
      ? "bg-rose-500"
      : status === "completed"
        ? "bg-emerald-500"
        : "bg-amber-500";
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-white/[0.07]">
      <div
        className={`h-full rounded-full transition-all duration-300 ${color}`}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}

export function Pagination({
  page,
  pages,
  total,
  onPage,
}: {
  page: number;
  pages: number;
  total: number;
  onPage: (page: number) => void;
}) {
  if (pages <= 1) {
    return <p className="py-4 text-center text-xs text-zinc-500">共 {total} 条</p>;
  }
  return (
    <div className="flex flex-wrap items-center justify-center gap-3 py-5 text-sm">
      <button
        type="button"
        className="btn-ghost"
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
      >
        上一页
      </button>
      <span className="text-zinc-500 dark:text-zinc-400">
        第 {page} / {pages} 页 · 共 {total} 条
      </span>
      <button
        type="button"
        className="btn-ghost"
        disabled={page >= pages}
        onClick={() => onPage(page + 1)}
      >
        下一页
      </button>
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title?: string;
  children: ReactNode;
  wide?: boolean;
}) {
  if (!open) return null;
  return createPortal(
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      onClick={onClose}
    >
      <div
        className={`card animate-fade-in max-h-[90vh] w-full overflow-auto p-5 ${wide ? "max-w-4xl" : "max-w-lg"}`}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mb-3 flex items-start justify-between gap-4">
          {title ? (
            <h2 className="text-lg font-semibold text-zinc-900 dark:text-white">{title}</h2>
          ) : (
            <span />
          )}
          <button type="button" className="btn-ghost -mr-2 -mt-1 p-2" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function SectionCard({
  title,
  description,
  actions,
  children,
  className = "",
}: {
  title?: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card p-5 ${className}`}>
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && (
              <h2 className="text-base font-semibold text-zinc-900 dark:text-white">{title}</h2>
            )}
            {description && (
              <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">{description}</p>
            )}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}
