import { Activity, CheckCircle2, Clock3, X, XCircle } from "lucide-react";

import type { TaskJob } from "../api/types";
import {
  formatDateTime,
  jobProgress,
  jobStatusClass,
  jobStatusLabel,
  jobTypeLabel,
} from "../lib/utils";
import { ProgressBar } from "./ui";

export function TaskDrawer({
  open,
  onClose,
  jobs,
  connected,
}: {
  open: boolean;
  onClose: () => void;
  jobs: TaskJob[];
  connected: boolean;
}) {
  const ordered = [...jobs].sort((a, b) => {
    const rank = (job: TaskJob) =>
      job.status === "running" ? 0 : job.status === "pending" ? 1 : 2;
    return rank(a) - rank(b) || b.id - a.id;
  });

  return (
    <>
      <div
        className={`fixed inset-0 z-[65] bg-black/60 backdrop-blur-sm transition-opacity ${
          open ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
        onClick={onClose}
      />
      <aside
        className={`fixed right-0 top-0 z-[70] flex h-full w-full max-w-md flex-col border-l border-black/[0.06] bg-white shadow-2xl transition-transform duration-300 dark:border-white/[0.07] dark:bg-[#121216] ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
      >
        <header className="flex items-center justify-between border-b border-black/[0.06] px-4 py-3 dark:border-white/[0.07]">
          <div className="flex items-center gap-2">
            <Activity size={18} className="text-amber-500 dark:text-amber-400" />
            <div>
              <p className="text-sm font-semibold text-zinc-900 dark:text-white">任务中心</p>
              <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
                {connected ? "实时连接已建立" : "正在连接…"}
              </p>
            </div>
          </div>
          <button type="button" className="btn-ghost p-2" onClick={onClose} aria-label="关闭任务抽屉">
            <X size={18} />
          </button>
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {ordered.length === 0 && (
            <div className="flex flex-col items-center gap-2 py-20 text-center text-zinc-500 dark:text-zinc-400">
              <Clock3 size={24} />
              <p className="text-sm">暂无任务</p>
            </div>
          )}
          {ordered.map((job) => {
            const Icon =
              job.status === "completed"
                ? CheckCircle2
                : job.status === "failed"
                  ? XCircle
                  : Activity;
            return (
              <div key={job.id} className="card p-3.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Icon
                      size={16}
                      className={
                        job.status === "failed"
                          ? "text-rose-500 dark:text-rose-400"
                          : job.status === "completed"
                            ? "text-emerald-500 dark:text-emerald-400"
                            : "text-amber-500 dark:text-amber-400"
                      }
                    />
                    <div>
                      <p className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
                        #{job.id} · {jobTypeLabel(job.job_type)}
                      </p>
                      <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
                        {formatDateTime(job.created_at)}
                      </p>
                    </div>
                  </div>
                  <span className={jobStatusClass(job.status)}>
                    {jobStatusLabel(job.status)}
                  </span>
                </div>

                <div className="mt-3 space-y-1.5">
                  <ProgressBar value={job.progress} total={job.total} status={job.status} />
                  <div className="flex justify-between text-[11px] text-zinc-500 dark:text-zinc-400">
                    <span className="truncate">{job.message ?? "—"}</span>
                    <span>
                      {job.progress}/{job.total || "?"}
                    </span>
                  </div>
                </div>

                {job.error && (
                  <p className="mt-2 line-clamp-3 rounded-lg bg-rose-500/10 px-2.5 py-2 text-[11px] text-rose-600 dark:text-rose-300">
                    {job.error}
                  </p>
                )}
              </div>
            );
          })}
        </div>
        <footer className="border-t border-black/[0.06] px-4 py-2 text-center text-[11px] text-zinc-400 dark:border-white/[0.07] dark:text-zinc-500">
          {jobs.length} 个任务 · 进度通过 SSE 实时更新
        </footer>
      </aside>
    </>
  );
}
