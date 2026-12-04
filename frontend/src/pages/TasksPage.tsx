import { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  ClipboardList,
  Loader2,
  Play,
  RefreshCw,
  Search,
  Terminal,
} from "lucide-react";

import { useCrawlFanhaos, useRunCrawl, useTasks } from "../api/hooks";
import type { TaskJob } from "../api/types";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  SectionCard,
  Spinner,
  StatCard,
} from "../components/ui";
import {
  errorMessage,
  formatDateTime,
  jobProgress,
  jobStatusClass,
  jobStatusLabel,
  jobTypeLabel,
} from "../lib/utils";

const STATUS_FILTERS = [
  ["all", "全部状态"],
  ["pending", "等待中"],
  ["running", "运行中"],
  ["completed", "已完成"],
  ["failed", "失败"],
] as const;

type StatusFilter = (typeof STATUS_FILTERS)[number][0];

const JOB_TYPES = [
  ["", "全部类型"],
  ["crawl", "爬取"],
  ["local_scan", "本地扫描"],
  ["import_db", "旧库导入"],
  ["train", "模型训练"],
  ["recommend", "推荐重算"],
] as const;

function prettyJson(raw: string | null): string {
  if (!raw) return "";
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

function parseFanhaos(text: string): string[] {
  return Array.from(
    new Set(
      text
        .split(/[\s,，;；]+/)
        .map((value) => value.trim().toUpperCase())
        .filter(Boolean),
    ),
  );
}

export function TasksPage() {
  const [status, setStatus] = useState<StatusFilter>("all");
  const [jobType, setJobType] = useState("");
  const [expanded, setExpanded] = useState<number | null>(null);

  const [startPage, setStartPage] = useState("1");
  const [endPage, setEndPage] = useState("");
  const [maxCount, setMaxCount] = useState("100");
  const [stopAfter, setStopAfter] = useState("0");
  const [fanhaoText, setFanhaoText] = useState("");

  const toast = useToast();
  const tasksQuery = useTasks({
    status: status === "all" ? undefined : status,
    job_type: jobType || undefined,
    limit: 100,
  });
  const runCrawl = useRunCrawl();
  const crawlFanhaos = useCrawlFanhaos();

  const tasks = tasksQuery.data?.items ?? [];
  const running = tasks.filter((job) => job.status === "running").length;
  const pending = tasks.filter((job) => job.status === "pending").length;
  const failed = tasks.filter((job) => job.status === "failed").length;
  const fanhaos = useMemo(() => parseFanhaos(fanhaoText), [fanhaoText]);

  const handleCrawl = async () => {
    const payload: {
      start_page?: number;
      end_page?: number | null;
      max_count?: number | null;
      stop_after_existing?: number | null;
    } = {};
    const start = Number(startPage);
    if (!Number.isFinite(start) || start < 1) {
      toast("起始页需为正整数", { tone: "error" });
      return;
    }
    payload.start_page = start;
    if (endPage.trim()) {
      const end = Number(endPage);
      if (!Number.isFinite(end) || end < start) {
        toast("结束页需不小于起始页", { tone: "error" });
        return;
      }
      payload.end_page = end;
    }
    if (maxCount.trim()) {
      const max = Number(maxCount);
      if (!Number.isFinite(max) || max < 1) {
        toast("最大抓取数需为正整数", { tone: "error" });
        return;
      }
      payload.max_count = max;
    }
    if (stopAfter.trim()) {
      const stop = Number(stopAfter);
      if (!Number.isFinite(stop) || stop < 0) {
        toast("提前停止阈值需为非负整数", { tone: "error" });
        return;
      }
      payload.stop_after_existing = stop;
    }
    try {
      const job = await runCrawl.mutateAsync(payload);
      toast(`爬取任务已提交：#${job.job_id}`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleFanhaos = async () => {
    if (fanhaos.length === 0) {
      toast("请粘贴至少一个番号", { tone: "info" });
      return;
    }
    if (fanhaos.length > 500) {
      toast("单次最多提交 500 个番号", { tone: "error" });
      return;
    }
    try {
      const job = await crawlFanhaos.mutateAsync(fanhaos);
      setFanhaoText("");
      toast(`定向抓取任务已提交：#${job.job_id}（${fanhaos.length} 个番号）`, {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const renderDetail = (job: TaskJob) => (
    <div className="mt-3 space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs dark:border-slate-800 dark:bg-slate-950/50">
      <div className="grid gap-2 sm:grid-cols-3">
        <div>
          <p className="text-slate-400">创建时间</p>
          <p className="text-slate-600 dark:text-slate-300">{formatDateTime(job.created_at)}</p>
        </div>
        <div>
          <p className="text-slate-400">开始时间</p>
          <p className="text-slate-600 dark:text-slate-300">{formatDateTime(job.started_at)}</p>
        </div>
        <div>
          <p className="text-slate-400">结束时间</p>
          <p className="text-slate-600 dark:text-slate-300">{formatDateTime(job.finished_at)}</p>
        </div>
      </div>
      {job.message && (
        <div>
          <p className="text-slate-400">最新消息</p>
          <p className="mt-0.5 text-slate-600 dark:text-slate-300">{job.message}</p>
        </div>
      )}
      {job.error && (
        <div>
          <p className="text-rose-500">错误信息</p>
          <pre className="mt-1 overflow-auto rounded-lg bg-rose-500/10 p-2 font-mono text-[11px] text-rose-600 dark:text-rose-300">
            {job.error}
          </pre>
        </div>
      )}
      {job.result_json && (
        <div>
          <p className="text-slate-400">任务结果</p>
          <pre className="mt-1 max-h-64 overflow-auto rounded-lg bg-slate-900 p-2 font-mono text-[11px] text-slate-200">
            {prettyJson(job.result_json)}
          </pre>
        </div>
      )}
      {!job.message && !job.error && !job.result_json && (
        <p className="text-slate-400">暂无更多详情</p>
      )}
    </div>
  );

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="任务中心"
        description="查看爬取、扫描、训练与推荐任务的实时进度、结果与错误详情。"
        actions={
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void tasksQuery.refetch()}
            disabled={tasksQuery.isFetching}
          >
            <RefreshCw size={15} className={tasksQuery.isFetching ? "animate-spin" : ""} />
            刷新
          </button>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="任务总数" value={tasksQuery.data?.total ?? 0} icon={ClipboardList} />
        <StatCard
          label="运行中"
          value={running}
          icon={Loader2}
          accent="text-indigo-500"
        />
        <StatCard label="等待中" value={pending} icon={Play} accent="text-amber-500" />
        <StatCard label="失败" value={failed} icon={Terminal} accent="text-rose-500" />
      </div>

      <div className="mb-5 grid gap-5 lg:grid-cols-2">
        <SectionCard title="手动爬取" description="按页码区间抓取列表页，可限制数量与提前停止。">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label">起始页</label>
              <input
                className="input"
                type="number"
                min={1}
                value={startPage}
                onChange={(event) => setStartPage(event.target.value)}
              />
            </div>
            <div>
              <label className="label">结束页（可选）</label>
              <input
                className="input"
                type="number"
                min={1}
                placeholder="留空表示直到数量上限"
                value={endPage}
                onChange={(event) => setEndPage(event.target.value)}
              />
            </div>
            <div>
              <label className="label">最大抓取数量</label>
              <input
                className="input"
                type="number"
                min={1}
                value={maxCount}
                onChange={(event) => setMaxCount(event.target.value)}
              />
            </div>
            <div>
              <label className="label">连续已存在停止阈值</label>
              <input
                className="input"
                type="number"
                min={0}
                value={stopAfter}
                onChange={(event) => setStopAfter(event.target.value)}
              />
            </div>
          </div>
          <button
            type="button"
            className="btn-primary mt-4 w-full"
            disabled={runCrawl.isPending}
            onClick={() => void handleCrawl()}
          >
            {runCrawl.isPending ? (
              <Loader2 size={15} className="animate-spin" />
            ) : (
              <Search size={15} />
            )}
            提交爬取任务
          </button>
        </SectionCard>

        <SectionCard
          title="定向抓取番号"
          description="每行一个番号，也支持空格、逗号分隔，自动去重并转大写。"
        >
          <textarea
            className="input min-h-[126px] font-mono text-xs"
            placeholder={"ABC-123\nSSIS-001"}
            value={fanhaoText}
            onChange={(event) => setFanhaoText(event.target.value)}
          />
          <div className="mt-3 flex items-center justify-between gap-3">
            <span className="text-xs text-slate-500 dark:text-slate-400">
              已识别 {fanhaos.length} 个番号
            </span>
            <button
              type="button"
              className="btn-secondary"
              disabled={crawlFanhaos.isPending || fanhaos.length === 0}
              onClick={() => void handleFanhaos()}
            >
              {crawlFanhaos.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Play size={15} />
              )}
              提交定向抓取
            </button>
          </div>
        </SectionCard>
      </div>

      <SectionCard
        title="历史任务"
        description="点击行可展开进度、结果 JSON 与错误详情；页面每 5 秒自动刷新。"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="input w-auto py-1.5 text-xs"
              value={jobType}
              onChange={(event) => setJobType(event.target.value)}
            >
              {JOB_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <div className="flex flex-wrap rounded-xl bg-slate-100 p-1 dark:bg-slate-800/80">
              {STATUS_FILTERS.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                    status === value
                      ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-900 dark:text-indigo-300"
                      : "text-slate-500 dark:text-slate-400"
                  }`}
                  onClick={() => setStatus(value)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        }
      >
        {tasksQuery.isLoading ? (
          <Spinner label="正在加载任务…" />
        ) : tasksQuery.isError ? (
          <EmptyState
            title="任务列表加载失败"
            description={errorMessage(tasksQuery.error)}
            action={
              <button type="button" className="btn-primary" onClick={() => void tasksQuery.refetch()}>
                重试
              </button>
            }
          />
        ) : tasks.length === 0 ? (
          <EmptyState
            icon={ClipboardList}
            title="暂无匹配任务"
            description="提交爬取、训练或导入任务后，进度会显示在这里。"
          />
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {tasks.map((job) => {
              const isOpen = expanded === job.id;
              return (
                <div key={job.id} className="py-3">
                  <button
                    type="button"
                    className="flex w-full flex-col gap-2 text-left sm:flex-row sm:items-center sm:justify-between"
                    onClick={() => setExpanded(isOpen ? null : job.id)}
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <span className="font-mono text-[11px] text-slate-400">#{job.id}</span>
                      <span className="text-sm font-medium text-slate-800 dark:text-slate-100">
                        {jobTypeLabel(job.job_type)}
                      </span>
                      <span className={jobStatusClass(job.status)}>
                        {jobStatusLabel(job.status)}
                      </span>
                      {job.status === "running" && (
                        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-indigo-500" />
                      )}
                    </div>

                    <div className="flex items-center gap-3">
                      <div className="w-32 sm:w-44">
                        <div className="mb-1 flex justify-between text-[10px] text-slate-400">
                          <span>{jobProgress(job)}%</span>
                          <span>
                            {job.progress}/{job.total || "?"}
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
                          <div
                            className={`h-full rounded-full transition-all ${
                              job.status === "failed"
                                ? "bg-rose-500"
                                : job.status === "completed"
                                  ? "bg-emerald-500"
                                  : "bg-indigo-500"
                            }`}
                            style={{ width: `${jobProgress(job)}%` }}
                          />
                        </div>
                      </div>
                      <span className="hidden text-[11px] text-slate-400 md:inline">
                        {formatDateTime(job.created_at)}
                      </span>
                      {isOpen ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                    </div>
                  </button>
                  {isOpen && renderDetail(job)}
                </div>
              );
            })}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
