import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BrainCircuit,
  CalendarPlus,
  Check,
  Layers,
  RefreshCw,
  SkipForward,
  SlidersHorizontal,
  Sparkles,
  X,
} from "lucide-react";

import {
  useCorrectRecommendation,
  useOverview,
  useRateItem,
  useRecommendations,
  useSkipItem,
  useUndoRating,
} from "../api/hooks";
import type { ItemRead } from "../api/types";
import { ItemCard } from "../components/ItemCard";
import { ItemDetailDrawer } from "../components/ItemDetailDrawer";
import { MobileSwipeDeck } from "../components/MobileSwipeDeck";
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

interface UndoEntry {
  itemId: number;
  item: ItemRead;
  kind: "rate" | "skip";
}

export function RecommendationsPage() {
  const [like, setLike] = useState<0 | 1>(1);
  const [minScore, setMinScore] = useState(0.5);
  const [sort, setSort] = useState<"score" | "id">("score");
  const [page, setPage] = useState(1);
  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const [pendingIds, setPendingIds] = useState<Set<number>>(new Set());
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined"
      ? window.matchMedia("(max-width: 767px)").matches
      : false,
  );
  const [mobileView, setMobileView] = useState<"swipe" | "list">("swipe");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [onlyWhitelisted, setOnlyWhitelisted] = useState(false);
  const [deckQueue, setDeckQueue] = useState<ItemRead[]>([]);
  const [undoStack, setUndoStack] = useState<UndoEntry[]>([]);
  const undoRef = useRef<UndoEntry[]>([]);
  const [detailItemId, setDetailItemId] = useState<number | null>(null);
  const correct = useCorrectRecommendation();
  const rate = useRateItem();
  const skip = useSkipItem();
  const undo = useUndoRating();
  const toast = useToast();
  const overview = useOverview();

  const params = useMemo(
    () => ({ like, min_score: minScore, sort, page, page_size: isMobile ? 24 : 12 }),
    [like, minScore, sort, page, isMobile],
  );
  const query = useRecommendations(params);

  useEffect(() => {
    const media = window.matchMedia("(max-width: 767px)");
    const onChange = () => setIsMobile(media.matches);
    onChange();
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    setHidden(new Set());
    setDeckQueue([]);
    undoRef.current = [];
    setUndoStack([]);
  }, [like, minScore, sort]);

  const items = (query.data?.items ?? []).filter((item) => !hidden.has(item.id));
  const listItems =
    isMobile && onlyWhitelisted ? items.filter((item) => item.whitelisted) : items;
  const deckItems = deckQueue.filter(
    (item) => !hidden.has(item.id) && (!onlyWhitelisted || item.whitelisted),
  );
  const showDeck = isMobile && mobileView === "swipe";

  // Append newly fetched pages to the mobile deck queue (deduped by id).
  useEffect(() => {
    if (!isMobile) return;
    const data = query.data;
    if (!data || query.isPlaceholderData || data.page !== page) return;
    setDeckQueue((prev) => {
      const seen = new Set(prev.map((item) => item.id));
      const additions = data.items.filter((item) => !seen.has(item.id));
      if (additions.length === 0) return prev;
      return [...prev, ...additions];
    });
  }, [isMobile, page, query.data, query.isPlaceholderData]);

  // Silently preload the next page when the deck is running low.
  const deckRemaining = deckItems.length;
  useEffect(() => {
    if (!isMobile || mobileView !== "swipe") return;
    if (query.isFetching || query.isPlaceholderData) return;
    const data = query.data;
    if (!data || data.page !== page) return;
    if (deckRemaining <= 5 && page < data.pages) {
      setPage(page + 1);
    }
  }, [
    isMobile,
    mobileView,
    deckRemaining,
    page,
    query.data,
    query.isFetching,
    query.isPlaceholderData,
  ]);

  const pushUndo = (entry: UndoEntry) => {
    undoRef.current = [...undoRef.current, entry].slice(-30);
    setUndoStack(undoRef.current);
  };

  const handleUndo = useCallback(async () => {
    const entry = undoRef.current[undoRef.current.length - 1];
    if (!entry) {
      toast("没有可撤销的操作", { tone: "info" });
      return;
    }
    try {
      if (entry.kind === "rate") {
        await undo.mutateAsync(entry.itemId);
      }
      undoRef.current = undoRef.current.slice(0, -1);
      setUndoStack(undoRef.current);
      setHidden((current) => {
        const next = new Set(current);
        next.delete(entry.itemId);
        return next;
      });
      setDeckQueue((prev) => [entry.item, ...prev.filter((item) => item.id !== entry.itemId)]);
      toast("已撤销上一步", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  }, [toast, undo]);

  const handleSwipeRate = async (item: ItemRead, value: 0 | 1, strength = 1) => {
    if (pendingIds.has(item.id)) return;
    setPendingIds((prev) => new Set(prev).add(item.id));
    setHidden((current) => new Set(current).add(item.id));
    try {
      await rate.mutateAsync({ itemId: item.id, value, strength });
      pushUndo({ itemId: item.id, item, kind: "rate" });
      toast(
        value === 1
          ? strength >= 2
            ? "已标记为神作强推 ⭐"
            : "已喜欢"
          : "已不喜欢纠偏",
        {
          tone: "success",
          action: { label: "撤销", onClick: handleUndo },
        },
      );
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

  const handleSwipeSkip = async (item: ItemRead) => {
    if (pendingIds.has(item.id)) return;
    setPendingIds((prev) => new Set(prev).add(item.id));
    setHidden((current) => new Set(current).add(item.id));
    try {
      await skip.mutateAsync(item.id);
      pushUndo({ itemId: item.id, item, kind: "skip" });
      toast("已跳过，将作为弱负反馈参与后续训练", {
        tone: "info",
        action: { label: "撤销", onClick: handleUndo },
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

  const resetQueue = () => {
    undoRef.current = [];
    setUndoStack([]);
    setHidden(new Set());
    setDeckQueue([]);
  };

  const overviewData = overview.data;

  return (
    <div className="animate-fade-in">
      {isMobile ? (
        <div className="mb-2">
          <div className="flex items-center gap-2 rounded-2xl border border-zinc-200 bg-white/90 px-3 py-2 shadow-sm backdrop-blur dark:border-white/[0.07] dark:bg-[#121216]/90">
            <span className="min-w-0 flex-1 truncate text-sm font-bold text-zinc-900 dark:text-white">
              今日推荐 ·{" "}
              {showDeck
                ? `剩余 ${deckItems.length} 张`
                : `共 ${listItems.length} 条`}
            </span>
            <button
              type="button"
              className="btn-ghost shrink-0 px-2 py-1 text-xs"
              onClick={() => setFiltersOpen((value) => !value)}
            >
              <SlidersHorizontal size={14} />
              筛选
            </button>
            <div className="flex shrink-0 rounded-xl bg-zinc-100 p-0.5 dark:bg-white/[0.04]">
              {(
                [
                  ["swipe", "滑卡"],
                  ["list", "列表"],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  className={`rounded-lg px-2 py-1 text-xs font-semibold transition ${
                    mobileView === value
                      ? "bg-white text-amber-600 shadow-sm dark:bg-[#1E1E26] dark:text-amber-400"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`}
                  onClick={() => setMobileView(value)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          {filtersOpen && (
            <div className="card mt-2 flex flex-col gap-3 p-3">
              <label className="flex items-center gap-2 rounded-xl border border-zinc-200 px-3 py-1.5 dark:border-white/[0.10]">
                <span className="shrink-0 text-xs font-medium text-zinc-500 dark:text-zinc-400">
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
                  className="h-1.5 flex-1 accent-amber-500"
                />
                <span className="w-10 shrink-0 text-right text-xs font-semibold text-amber-600 dark:text-amber-300">
                  {Math.round(minScore * 100)}%
                </span>
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  aria-pressed={onlyWhitelisted}
                  className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                    onlyWhitelisted
                      ? "border-emerald-400 bg-emerald-50 text-emerald-700 dark:border-emerald-500/50 dark:bg-emerald-500/10 dark:text-emerald-300"
                      : "border-zinc-200 text-zinc-500 dark:border-white/[0.10] dark:text-zinc-400"
                  }`}
                  onClick={() => setOnlyWhitelisted((value) => !value)}
                >
                  仅白名单
                </button>
                <div className="ml-auto flex items-center gap-2">
                  <span className="text-xs text-zinc-500 dark:text-zinc-400">排序</span>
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
                </div>
              </div>
            </div>
          )}
        </div>
      ) : (
        <>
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
              accent="text-amber-500"
            />
            <StatCard
              label="今日推荐"
              value={overviewData?.today_recommendations ?? "—"}
              icon={Sparkles}
              accent="text-amber-500"
            />
            <StatCard
              label="作品总数"
              value={overviewData?.total_items ?? "—"}
              icon={Layers}
              accent="text-emerald-500"
            />
            <StatCard
              label="活跃模型"
              value={
                <span className="block truncate font-mono text-base" title={overviewData?.active_model?.version}>
                  {overviewData?.active_model?.version ?? "未训练"}
                </span>
              }
              hint={
                overviewData?.active_model?.f1 != null
                  ? `F1 ${formatPercent(overviewData.active_model.f1, 1)}`
                  : "前往模型实验室训练模型"
              }
              icon={BrainCircuit}
              accent="text-amber-500"
            />
          </div>

          <div className="card mb-5 flex flex-col gap-4 p-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex rounded-xl bg-zinc-100 p-1 dark:bg-white/[0.04]">
                <button
                  type="button"
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                    like === 1
                      ? "bg-white text-amber-600 shadow-sm dark:bg-[#1E1E26] dark:text-amber-400"
                      : "text-zinc-500 dark:text-zinc-400"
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
                      ? "bg-white text-amber-600 shadow-sm dark:bg-[#1E1E26] dark:text-amber-400"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`}
                  onClick={() => {
                    setLike(0);
                    setPage(1);
                  }}
                >
                  不喜欢
                </button>
              </div>

              <label className="flex items-center gap-2 rounded-xl border border-zinc-200 px-3 py-1.5 dark:border-white/[0.10]">
                <span className="text-xs font-medium text-zinc-500 dark:text-zinc-400">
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
                  className="h-1.5 w-28 accent-amber-500"
                />
                <span className="w-10 text-right text-xs font-semibold text-amber-600 dark:text-amber-300">
                  {Math.round(minScore * 100)}%
                </span>
              </label>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs text-zinc-500 dark:text-zinc-400">排序</span>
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
              <span className="badge bg-amber-500/10 text-amber-600 dark:text-amber-300">
                共 {query.data?.total ?? 0} 条
              </span>
            </div>
          </div>
        </>
      )}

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
      ) : showDeck ? (
        deckItems.length === 0 ? (
          query.isFetching ||
          (deckQueue.length === 0 && (query.data?.items.length ?? 0) > 0) ? (
            <Spinner label="正在加载更多…" />
          ) : (
            <EmptyState
              icon={Sparkles}
              title="暂无符合条件的推荐"
              description="可以降低匹配度阈值、切换喜欢/不喜欢，或先在模型实验室训练并重算推荐。"
              action={
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    resetQueue();
                    void query.refetch();
                  }}
                >
                  刷新推荐
                </button>
              }
            />
          )
        ) : (
          <MobileSwipeDeck
            items={deckItems}
            showReasons
            canUndo={undoStack.length > 0}
            onRate={(item, value, strength) =>
              void handleSwipeRate(item, value, strength ?? 1)
            }
            onSkip={(item) => void handleSwipeSkip(item)}
            onUndo={() => void handleUndo()}
            onOpenDetail={(item) => setDetailItemId(item.id)}
          />
        )
      ) : listItems.length === 0 ? (
        <EmptyState
          icon={Sparkles}
          title="暂无符合条件的推荐"
          description="可以降低匹配度阈值、切换喜欢/不喜欢，或先在模型实验室训练并重算推荐。"
        />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
            {listItems.map((item) => (
              <ItemCard
                key={item.id}
                item={item}
                actions={
                  <div className="grid grid-cols-3 gap-1.5">
                    <button
                      type="button"
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-black/[0.05] bg-zinc-100 px-2 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-emerald-500/15 hover:text-emerald-600 disabled:opacity-50 dark:border-white/[0.06] dark:bg-white/[0.05] dark:text-zinc-300 dark:hover:bg-emerald-500/15 dark:hover:text-emerald-400"
                      disabled={pendingIds.has(item.id)}
                      onClick={() => void handleCorrect(item, true)}
                    >
                      <Check size={14} />
                      正确
                    </button>
                    <button
                      type="button"
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-black/[0.05] bg-zinc-100 px-2 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-rose-500/15 hover:text-rose-600 disabled:opacity-50 dark:border-white/[0.06] dark:bg-white/[0.05] dark:text-zinc-300 dark:hover:bg-rose-500/15 dark:hover:text-rose-400"
                      disabled={pendingIds.has(item.id)}
                      onClick={() => void handleCorrect(item, false)}
                    >
                      <X size={14} />
                      错误
                    </button>
                    <button
                      type="button"
                      className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-black/[0.05] bg-zinc-100 px-2 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-amber-500/15 hover:text-amber-600 disabled:opacity-50 dark:border-white/[0.06] dark:bg-white/[0.05] dark:text-zinc-300 dark:hover:bg-amber-500/15 dark:hover:text-amber-400"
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

      <ItemDetailDrawer
        itemId={detailItemId}
        open={detailItemId !== null}
        onClose={() => setDetailItemId(null)}
      />
    </div>
  );
}
