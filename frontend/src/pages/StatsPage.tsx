import { useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart3,
  CalendarPlus,
  FileText,
  Heart,
  HeartOff,
  Layers,
  Loader2,
  RefreshCw,
  Sparkles,
  Star,
  Tags,
  ThumbsUp,
  Trash2,
  TrendingUp,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  useAIReports,
  useDeleteAIReport,
  useOverview,
  usePreferences,
  useTasteReport,
} from "../api/hooks";
import type { AIReportRead, TagCount } from "../api/types";
import { MarkdownReport } from "../components/MarkdownReport";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  SectionCard,
  Spinner,
  StatCard,
} from "../components/ui";
import { errorMessage, formatDateTime } from "../lib/utils";

const TOOLTIP_STYLE = {
  backgroundColor: "#0f172a",
  border: "1px solid #334155",
  borderRadius: 12,
  color: "#e2e8f0",
  fontSize: 12,
};

function TopBarChart({
  title,
  items,
  color,
}: {
  title: string;
  items: TagCount[];
  color: string;
}) {
  const rows = [...items].reverse();
  if (rows.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-400 dark:border-slate-800">
        暂无数据
      </div>
    );
  }
  return (
    <div className="h-56 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 18, left: 4, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#33415533" horizontal={false} />
          <XAxis type="number" allowDecimals={false} tick={{ fontSize: 10, fill: "#94a3b8" }} />
          <YAxis
            type="category"
            dataKey="value"
            width={92}
            tick={{ fontSize: 10, fill: "#94a3b8" }}
          />
          <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(value) => [`${value} 部`, title]} />
          <Bar dataKey="count" fill={color} radius={[0, 6, 6, 0]} barSize={12} name={title} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function StatsPage() {
  const overview = useOverview();
  const preferences = usePreferences();
  const reports = useAIReports();
  const tasteReport = useTasteReport();
  const deleteReport = useDeleteAIReport();
  const toast = useToast();
  const [group, setGroup] = useState<"liked" | "disliked">("liked");
  const [selectedReportId, setSelectedReportId] = useState<number | null>(null);
  const [latestReport, setLatestReport] = useState<AIReportRead | null>(null);
  const [forceLocal, setForceLocal] = useState(false);

  const reportList = reports.data?.items ?? [];
  const activeReport =
    reportList.find((report) => report.id === selectedReportId) ??
    (latestReport && latestReport.id === selectedReportId ? latestReport : null) ??
    reportList[0] ??
    latestReport;

  const handleGenerateReport = async () => {
    try {
      const report = await tasteReport.mutateAsync(forceLocal);
      setLatestReport(report);
      setSelectedReportId(report.id);
      toast(
        report.provider === "llm"
          ? "AI 口味报告已生成"
          : "已生成本地结构化口味报告（未配置大模型或调用失败）",
        { tone: "success" },
      );
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleDeleteReport = async (report: AIReportRead) => {
    try {
      await deleteReport.mutateAsync(report.id);
      if (selectedReportId === report.id) setSelectedReportId(null);
      if (latestReport?.id === report.id) setLatestReport(null);
      toast("报告已删除", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const refresh = () => {
    void overview.refetch();
    void preferences.refetch();
  };

  const trendMap = new Map<string, { date: string; items: number; recommendations: number }>();
  for (const point of preferences.data?.trend.items ?? []) {
    trendMap.set(point.date, {
      date: point.date,
      items: point.count,
      recommendations: 0,
    });
  }
  for (const point of preferences.data?.trend.recommendations ?? []) {
    const existing = trendMap.get(point.date);
    if (existing) existing.recommendations = point.count;
    else
      trendMap.set(point.date, {
        date: point.date,
        items: 0,
        recommendations: point.count,
      });
  }
  const trend = [...trendMap.values()].sort((a, b) => a.date.localeCompare(b.date));

  const activeGroup = group === "liked" ? preferences.data?.liked : preferences.data?.disliked;
  const seriesGroup =
    group === "liked"
      ? preferences.data?.series_prefixes.liked
      : preferences.data?.series_prefixes.disliked;

  const loading = overview.isLoading || preferences.isLoading;
  const failed = overview.isError || preferences.isError;

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="偏好画像"
        description="从收藏趋势到演员、题材、厂商偏好，直观了解你的口味结构。"
        actions={
          <button type="button" className="btn-ghost" onClick={refresh}>
            <RefreshCw size={15} className={overview.isFetching || preferences.isFetching ? "animate-spin" : ""} />
            刷新
          </button>
        }
      />

      {loading ? (
        <Spinner label="正在汇总统计…" />
      ) : failed ? (
        <EmptyState
          title="统计数据加载失败"
          description={errorMessage(overview.error ?? preferences.error)}
          action={
            <button type="button" className="btn-primary" onClick={refresh}>
              重试
            </button>
          }
        />
      ) : (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
            <StatCard
              label="作品总数"
              value={overview.data?.total_items ?? 0}
              icon={Layers}
              accent="text-sky-500"
            />
            <StatCard
              label="已打标"
              value={overview.data?.rated_items ?? 0}
              icon={Tags}
              accent="text-indigo-500"
            />
            <StatCard
              label="喜欢"
              value={overview.data?.liked_items ?? 0}
              icon={Heart}
              accent="text-emerald-500"
            />
            <StatCard
              label="不喜欢"
              value={overview.data?.disliked_items ?? 0}
              icon={HeartOff}
              accent="text-rose-500"
            />
            <StatCard
              label="本地媒体"
              value={overview.data?.local_items ?? 0}
              icon={BarChart3}
              accent="text-amber-500"
            />
            <StatCard
              label="今日新增 / 推荐"
              value={`${overview.data?.today_new_items ?? 0} / ${overview.data?.today_recommendations ?? 0}`}
              hint="新增作品 / 系统推荐"
              icon={TrendingUp}
              accent="text-violet-500"
            />
          </div>

          <SectionCard
            title="AI 跨平台口味报告"
            description="聚合站内打标（含神作强度）、收藏夹、关注订阅与外部平台观看/收藏历史；未配置大模型时自动降级为本地结构化报告。"
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
                  <input
                    type="checkbox"
                    className="h-3.5 w-3.5 accent-indigo-500"
                    checked={forceLocal}
                    onChange={(event) => setForceLocal(event.target.checked)}
                  />
                  仅本地统计
                </label>
                <button
                  type="button"
                  className="btn-primary py-1.5 text-xs"
                  disabled={tasteReport.isPending}
                  onClick={() => void handleGenerateReport()}
                >
                  {tasteReport.isPending ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <Sparkles size={14} />
                  )}
                  一键生成 AI 口味报告
                </button>
              </div>
            }
          >
            {tasteReport.isError && (
              <p className="mb-3 rounded-xl border border-rose-300/60 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
                {errorMessage(tasteReport.error)}
              </p>
            )}
            {reports.isLoading && reportList.length === 0 ? (
              <Spinner label="加载历史报告…" />
            ) : reportList.length === 0 && !activeReport ? (
              <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-200 px-4 py-10 text-center text-sm text-slate-500 dark:border-slate-700">
                <FileText size={22} className="text-slate-400" />
                还没有口味报告，点击右上角按钮生成第一份报告。
              </div>
            ) : (
              <div className="grid gap-4 lg:grid-cols-[230px_1fr]">
                <aside className="space-y-1.5">
                  <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                    历史报告
                  </p>
                  {reportList.map((report) => (
                    <div
                      key={report.id}
                      className={`flex items-center gap-1 rounded-xl border px-2 py-1.5 text-xs transition ${
                        activeReport?.id === report.id
                          ? "border-indigo-300 bg-indigo-50 text-indigo-700 dark:border-indigo-500/40 dark:bg-indigo-500/10 dark:text-indigo-300"
                          : "border-slate-200 text-slate-600 hover:border-indigo-200 dark:border-slate-700 dark:text-slate-300"
                      }`}
                    >
                      <button
                        type="button"
                        className="min-w-0 flex-1 text-left"
                        onClick={() => setSelectedReportId(report.id)}
                      >
                        <span className="block truncate font-medium">
                          {report.title}
                        </span>
                        <span className="mt-0.5 block truncate text-[10px] text-slate-400">
                          {report.provider === "llm" ? report.model_name ?? "LLM" : "本地统计"} ·{" "}
                          {formatDateTime(report.created_at)}
                        </span>
                      </button>
                      <button
                        type="button"
                        className="rounded-lg p-1 text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-500"
                        title="删除报告"
                        disabled={deleteReport.isPending}
                        onClick={() => void handleDeleteReport(report)}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  ))}
                </aside>

                <div className="min-w-0 rounded-2xl border border-slate-200 p-4 dark:border-slate-700">
                  {activeReport ? (
                    <>
                      <div className="mb-3 flex flex-wrap items-center gap-2 border-b border-slate-100 pb-3 dark:border-slate-800">
                        <span
                          className={`badge ${
                            activeReport.provider === "llm"
                              ? "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300"
                              : "bg-slate-200/70 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                          }`}
                        >
                          {activeReport.provider === "llm"
                            ? `AI · ${activeReport.model_name ?? "LLM"}`
                            : "本地统计降级"}
                        </span>
                        <span className="text-[11px] text-slate-400">
                          生成于 {formatDateTime(activeReport.created_at)}
                        </span>
                        <button
                          type="button"
                          className="ml-auto inline-flex items-center gap-1 text-[11px] font-medium text-rose-500 hover:text-rose-600"
                          disabled={deleteReport.isPending}
                          onClick={() => void handleDeleteReport(activeReport)}
                        >
                          <Trash2 size={12} />
                          删除当前报告
                        </button>
                      </div>
                      <MarkdownReport markdown={activeReport.content_markdown} />
                    </>
                  ) : (
                    <p className="py-8 text-center text-sm text-slate-500">
                      请选择左侧历史报告查看。
                    </p>
                  )}
                </div>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="近 30 天趋势"
            description="每日新增作品与系统推荐数量。"
          >
            {trend.length === 0 ? (
              <div className="flex h-64 items-center justify-center text-sm text-slate-500">
                暂无趋势数据
              </div>
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trend} margin={{ top: 8, right: 16, left: -20, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#33415533" />
                    <XAxis
                      dataKey="date"
                      tick={{ fontSize: 10, fill: "#94a3b8" }}
                      tickFormatter={(value: string) => value.slice(5)}
                      minTickGap={18}
                    />
                    <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: "#94a3b8" }} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line
                      type="monotone"
                      dataKey="items"
                      name="新增作品"
                      stroke="#38bdf8"
                      strokeWidth={2}
                      dot={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="recommendations"
                      name="系统推荐"
                      stroke="#818cf8"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="偏好 Top 10"
            description="按你已打标作品中标签出现次数排序。"
            actions={
              <div className="flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800/80">
                {(
                  [
                    ["liked", "喜欢"],
                    ["disliked", "不喜欢"],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      group === value
                        ? "bg-white text-indigo-700 shadow-sm dark:bg-slate-900 dark:text-indigo-300"
                        : "text-slate-500 dark:text-slate-400"
                    }`}
                    onClick={() => setGroup(value)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            }
          >
            <div className="grid gap-5 lg:grid-cols-3">
              <div>
                <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-700 dark:text-slate-200">
                  <ThumbsUp size={14} className="text-emerald-500" />
                  演员
                </h3>
                <TopBarChart
                  title="演员"
                  items={activeGroup?.stars ?? []}
                  color={group === "liked" ? "#34d399" : "#fb7185"}
                />
              </div>
              <div>
                <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-700 dark:text-slate-200">
                  <Tags size={14} className="text-sky-500" />
                  题材
                </h3>
                <TopBarChart
                  title="题材"
                  items={activeGroup?.genres ?? []}
                  color={group === "liked" ? "#38bdf8" : "#fb7185"}
                />
              </div>
              <div>
                <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-700 dark:text-slate-200">
                  <Star size={14} className="text-amber-500" />
                  厂商
                </h3>
                <TopBarChart
                  title="厂商"
                  items={activeGroup?.makers ?? []}
                  color={group === "liked" ? "#f59e0b" : "#fb7185"}
                />
              </div>
            </div>
          </SectionCard>

          <SectionCard
            title="系列偏好"
            description="你最喜欢的系列前缀，可直接点击进入检索。"
          >
            {(seriesGroup?.length ?? 0) === 0 ? (
              <p className="py-4 text-center text-sm text-slate-500">暂无系列数据</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {seriesGroup?.map((series) => (
                  <Link
                    key={series.value}
                    to={`/search?series_prefix=${encodeURIComponent(series.value)}`}
                    className="badge bg-slate-100 px-3 py-1.5 text-slate-700 transition hover:bg-indigo-100 hover:text-indigo-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-indigo-500/20"
                  >
                    <CalendarPlus size={12} />
                    {series.value}
                    <span className="text-slate-400">×{series.count}</span>
                  </Link>
                ))}
              </div>
            )}
          </SectionCard>
        </div>
      )}
    </div>
  );
}
