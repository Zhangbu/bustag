import { useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart3,
  CalendarPlus,
  Heart,
  HeartOff,
  Layers,
  RefreshCw,
  Star,
  Tags,
  ThumbsUp,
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

import { useOverview, usePreferences } from "../api/hooks";
import type { TagCount } from "../api/types";
import {
  EmptyState,
  PageHeader,
  SectionCard,
  Spinner,
  StatCard,
} from "../components/ui";
import { errorMessage } from "../lib/utils";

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
  const [group, setGroup] = useState<"liked" | "disliked">("liked");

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
