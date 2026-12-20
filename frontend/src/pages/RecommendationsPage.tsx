import { useEffect, useMemo, useState } from "react";
import {
  BrainCircuit,
  CalendarPlus,
  Check,
  Layers,
  RefreshCw,
  SkipForward,
  Sparkles,
  X,
} from "lucide-react";

import {
  useCorrectRecommendation,
  useOverview,
  useRecommendations,
  useSkipItem,
  useUndoRating,
} from "../api/hooks";
import type { ItemRead } from "../api/types";
import { ItemCard } from "../components/ItemCard";
import { OnboardingWizard } from "../components/OnboardingWizard";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  Pagination,
  Spinner,
  StatCard,
} from "../components/ui";
import { errorMessage, formatPercent } from "../lib/utils";

export function RecommendationsPage() {
  const [like, setLike] = useState<0 | 1>(1);
  const [minScore, setMinScore] = useState(0.5);
  const [sort, setSort] = useState<"score" | "id">("score");
  const [page, setPage] = useState(1);
  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const [pendingIds, setPendingIds] = useState<Set<number>>(new Set());
  const correct = useCorrectRecommendation();
  const skip = useSkipItem();
  const undo = useUndoRating();
  const toast = useToast();
  const overview = useOverview();

  const params = useMemo(
    () => ({ like, min_score: minScore, sort, page, page_size: 12 }),
    [like, minScore, sort, page],
  );
  const query = useRecommendations(params);

  useEffect(() => {
    setHidden(new Set());
  }, [like, minScore, sort]);

  const items = (query.data?.items ?? []).filter((item) => !hidden.has(item.id));

  const handleCorrect = async (item: ItemRead, isCorrect: boolean) => {
    if (pendingIds.has(item.id)) return;
    setPendingIds((prev) => new Set(prev).add(item.id));
    setHidden((current) => new Set(current).add(item.id));
    try {
      await correct.mutateAsync({ itemId: item.id, isCorrect });
      toast(isCorrect ? "已接受推荐并标记为喜欢" : "已标记为错误", {
        tone: "success",
        action: {
          label: "撤销",
          onClick: async () => {
            try {
              await undo.mutateAsync(item.id);
              setHidden((current) => {
                const next = new Set(current);
                next.delete(item.id);
                return next;
              });
              toast("已撤销", { tone: "info" });
            } catch (error) {
              toast(errorMessage(error), { tone: "error" });
            }
          },
        },
      });
    } catch (error) {
      setHidden((current) => {
        const next = new Set(current);
        next.delete(item.id);
        return next;
      });
      toast(errorMessage(error), { tone: "error" });
    } finally {
      setPendingIds((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    }
  };

  const handleSkip = async (item: ItemRead) => {
    if (pendingIds.has(item.id)) return;
    setPendingIds((prev) => new Set(prev).add(item.id));
    setHidden((current) => new Set(current).add(item.id));
    try {
      await skip.mutateAsync(item.id);
      toast("已跳过，将作为弱负反馈参与后续训练", { tone: "info" });
    } catch (error) {
      setHidden((current) => {
        const next = new Set(current);
        next.delete(item.id);
        return next;
      });
      toast(errorMessage(error), { tone: "error" });
    } finally {
      setPendingIds((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    }
  };

  const overviewData = overview.data;

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="今日推荐"
        description="基于当前激活模型与黑白名单规则生成的个性化推荐，可直接接受或纠正。"
        actions={
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void query.refetch()}
            disabled={query.isFetching}
          >
            <RefreshCw size={15} className={query.isFetching ? "animate-spin" : ""} />
            刷新
          </button>
        }
      />

      <OnboardingWizard onApplied={() => void query.refetch()} />

      <div className="mb-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="今日新增"
          value={overviewData?.today_new_items ?? "—"}
          icon={CalendarPlus}
          accent="text-sky-500"
        />
        <StatCard
          label="今日推荐"
          value={overviewData?.today_recommendations ?? "—"}
          icon={Sparkles}
          accent="text-indigo-500"
        />
        <StatCard
          label="作品总数"
          value={overviewData?.total_items ?? "—"}
          icon={Layers}
          accent="text-emerald-500"
        />
        <StatCard
          label="活跃模型"
          value={overviewData?.active_model?.version ?? "未训练"}
          hint={
            overviewData?.active_model?.f1 != null
              ? `F1 ${formatPercent(overviewData.active_model.f1, 1)}`
              : "前往模型实验室训练模型"
          }
          icon={BrainCircuit}
          accent="text-violet-500"
        />
      </div>

      <div className="card mb-5 flex flex-col gap-4 p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800/80">
            <button
              type="button"
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                like === 1
                  ? "bg-white text-emerald-700 shadow-sm dark:bg-slate-900 dark:text-emerald-300"
                  : "text-slate-500 dark:text-slate-400"
              }`}
              onClick={() => {
                setLike(1);
                setPage(1);
              }}
            >
              喜欢
            </button>
            <button
              type="button"
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                like === 0
                  ? "bg-white text-rose-700 shadow-sm dark:bg-slate-900 dark:text-rose-300"
                  : "text-slate-500 dark:text-slate-400"
              }`}
              onClick={() => {
                setLike(0);
                setPage(1);
              }}
            >
              不喜欢
            </button>
          </div>

          <label className="flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-1.5 dark:border-slate-700">
            <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
              匹配度 ≥
            </span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={minScore}
              onChange={(event) => {
                setMinScore(Number(event.target.value));
                setPage(1);
              }}
              className="h-1.5 w-28 accent-indigo-500"
            />
            <span className="w-10 text-right text-xs font-semibold text-indigo-600 dark:text-indigo-300">
              {Math.round(minScore * 100)}%
            </span>
          </label>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs text-slate-500 dark:text-slate-400">排序</span>
          <select
            className="input w-auto py-1.5"
            value={sort}
            onChange={(event) => {
              setSort(event.target.value as "score" | "id");
              setPage(1);
            }}
          >
            <option value="score">匹配度优先</option>
            <option value="id">最新优先</option>
          </select>
          <span className="badge bg-indigo-500/10 text-indigo-600 dark:text-indigo-300">
            共 {query.data?.total ?? 0} 条
          </span>
        </div>
      </div>

      {query.isLoading ? (
        <Spinner label="正在加载推荐…" />
      ) : query.isError ? (
        <EmptyState
          title="推荐加载失败"
          description={errorMessage(query.error)}
          action={
            <button type="button" className="btn-primary" onClick={() => void query.refetch()}>
              重试
            </button>
          }
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={Sparkles}
          title="暂无符合条件的推荐"
          description="可以降低匹配度阈值、切换喜欢/不喜欢，或先在模型实验室训练并重算推荐。"
        />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {items.map((item) => (
              <ItemCard
                key={item.id}
                item={item}
                actions={
                  <div className="grid grid-cols-3 gap-2">
                    <button
                      type="button"
                      className="btn-success py-1.5"
                      disabled={pendingIds.has(item.id)}
                      onClick={() => void handleCorrect(item, true)}
                    >
                      <Check size={14} />
                      正确
                    </button>
                    <button
                      type="button"
                      className="btn-danger py-1.5"
                      disabled={pendingIds.has(item.id)}
                      onClick={() => void handleCorrect(item, false)}
                    >
                      <X size={14} />
                      错误
                    </button>
                    <button
                      type="button"
                      className="btn-secondary py-1.5"
                      disabled={pendingIds.has(item.id)}
                      onClick={() => void handleSkip(item)}
                    >
                      <SkipForward size={14} />
                      跳过
                    </button>
                  </div>
                }
              />
            ))}
          </div>
          <Pagination
            page={query.data?.page ?? page}
            pages={query.data?.pages ?? 1}
            total={query.data?.total ?? 0}
            onPage={setPage}
          />
        </>
      )}
    </div>
  );
}
