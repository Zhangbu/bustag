/** Formatting and display helpers shared across the SPA. */

import type { ExplainReason, TaskJob } from "../api/types";

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === "string" && error) return error;
  return "操作失败，请稍后重试";
}

function parseDate(value: string): Date {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return new Date(`${value}T00:00:00`);
  }
  return new Date(value);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = parseDate(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = parseDate(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatBytes(size: number | null | undefined): string {
  if (size === null || size === undefined || Number.isNaN(size)) return "—";
  if (size < 1024) return `${size} B`;
  const units = ["KB", "MB", "GB", "TB", "PB"];
  let value = size / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[index]}`;
}

export function splitReason(reason: ExplainReason): { text: string } {
  const feature = reason.feature ?? "";
  if (feature.startsWith("rule:")) {
    const [, ruleType, targetType, ...rest] = feature.split(":");
    const value = rest.join(":");
    const ruleLabel = ruleType === "blacklist" ? "黑名单" : "白名单";
    return { text: `${ruleLabel} · ${targetType} · ${value}` };
  }
  if (feature.startsWith("series:")) {
    return { text: `系列 · ${feature.slice("series:".length)}` };
  }
  if (feature === "length_minutes") return { text: "片长" };
  if (feature === "release_year") return { text: "发行年份" };
  return { text: feature };
}

export function reasonTone(reason: ExplainReason): string {
  return reason.weight >= 0
    ? "badge bg-emerald-500/10 text-emerald-700 dark:bg-emerald-400/10 dark:text-emerald-300"
    : "badge bg-rose-500/10 text-rose-700 dark:bg-rose-400/10 dark:text-rose-300";
}

const JOB_STATUS_LABELS: Record<string, string> = {
  pending: "等待中",
  running: "运行中",
  completed: "已完成",
  failed: "失败",
};

const JOB_STATUS_CLASSES: Record<string, string> = {
  pending: "badge bg-zinc-500/10 text-zinc-500 dark:bg-zinc-400/10 dark:text-zinc-400",
  running: "badge bg-amber-500/15 text-amber-600 dark:bg-amber-400/10 dark:text-amber-300",
  completed: "badge bg-emerald-500/15 text-emerald-600 dark:bg-emerald-400/10 dark:text-emerald-300",
  failed: "badge bg-rose-500/15 text-rose-600 dark:bg-rose-400/10 dark:text-rose-300",
};

const JOB_TYPE_LABELS: Record<string, string> = {
  crawl: "爬取",
  local_scan: "本地扫描",
  import_db: "旧库导入",
  train: "模型训练",
  recommend: "推荐重算",
  visual_index: "视觉索引",
};

export function jobStatusLabel(status: string): string {
  return JOB_STATUS_LABELS[status] ?? status;
}

export function jobStatusClass(status: string): string {
  return JOB_STATUS_CLASSES[status] ?? JOB_STATUS_CLASSES.pending;
}

export function jobTypeLabel(jobType: string): string {
  return JOB_TYPE_LABELS[jobType] ?? jobType;
}

export function jobProgress(job: TaskJob): number {
  if (job.status === "completed") return 100;
  if (job.total > 0) {
    return clamp(Math.round((job.progress / job.total) * 100), 0, 100);
  }
  return clamp(Math.round(job.progress), 0, 100);
}
