import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type TouchEvent as ReactTouchEvent,
} from "react";
import {
  RotateCcw,
  SkipForward,
  SlidersHorizontal,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Undo2,
} from "lucide-react";

import { useRateItem, useSkipItem, useTagging, useUndoRating } from "../api/hooks";
import type { ItemRead } from "../api/types";
import { ItemCard } from "../components/ItemCard";
import { ItemDetailDrawer } from "../components/ItemDetailDrawer";
import { MobileSwipeDeck } from "../components/MobileSwipeDeck";
import { useToast } from "../components/Toast";
import { EmptyState, Modal, PageHeader, Pagination, Spinner } from "../components/ui";
import { errorMessage } from "../lib/utils";

type Filter = "unrated" | "liked" | "disliked";
type Sort = "latest" | "uncertain";

interface UndoEntry {
  itemId: number;
  previous: 0 | 1 | null;
  item?: ItemRead;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
}

export function TaggingPage() {
  const [filter, setFilter] = useState<Filter>("unrated");
  const [sort, setSort] = useState<Sort>("uncertain");
  const [page, setPage] = useState(1);
  const [removed, setRemoved] = useState<Set<number>>(new Set());
  const [pendingIds, setPendingIds] = useState<Set<number>>(new Set());
  const [undoStack, setUndoStack] = useState<UndoEntry[]>([]);
  const undoRef = useRef<UndoEntry[]>([]);
  const [preview, setPreview] = useState<ItemRead | null>(null);
  const [detailItemId, setDetailItemId] = useState<number | null>(null);
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== "undefined"
      ? window.matchMedia("(max-width: 767px)").matches
      : false,
  );
  const [mobileView, setMobileView] = useState<"swipe" | "list">("swipe");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [deckQueue, setDeckQueue] = useState<ItemRead[]>([]);
  const [dragX, setDragX] = useState(0);
  const [dragging, setDragging] = useState(false);
  const dragRef = useRef(0);
  const touchRef = useRef<{
    startX: number;
    startY: number;
    axis: "x" | "y" | null;
  } | null>(null);
  const suppressClickUntilRef = useRef(0);
  const rate = useRateItem();
  const skip = useSkipItem();
  const undoRating = useUndoRating();
  const toast = useToast();

  const query = useTagging({ filter, sort, page, page_size: 24 });
  const items = (query.data?.items ?? []).filter((item) => !removed.has(item.id));
  const deckItems = deckQueue.filter((item) => !removed.has(item.id));
  const showDeck = isMobile && mobileView === "swipe";
  const current = items[0] ?? null;

  useEffect(() => {
    const media = window.matchMedia("(max-width: 767px)");
    const onChange = () => setIsMobile(media.matches);
    onChange();
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    undoRef.current = [];
    setRemoved(new Set());
    setUndoStack([]);
    setDeckQueue([]);
    setPage(1);
    dragRef.current = 0;
    touchRef.current = null;
    setDragX(0);
    setDragging(false);
  }, [filter, sort]);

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

  const resetDrag = () => {
    dragRef.current = 0;
    touchRef.current = null;
    setDragX(0);
    setDragging(false);
  };

  const resetQueue = () => {
    undoRef.current = [];
    setUndoStack([]);
    setRemoved(new Set());
    setDeckQueue([]);
    resetDrag();
  };

  const handleUndo = useCallback(async () => {
    const entry = undoRef.current[undoRef.current.length - 1];
    if (!entry) {
      toast("没有可撤销的操作", { tone: "info" });
      return;
    }
    try {
      if (entry.previous === null) {
        await undoRating.mutateAsync(entry.itemId);
      } else {
        await rate.mutateAsync({ itemId: entry.itemId, value: entry.previous });
      }
      undoRef.current = undoRef.current.slice(0, -1);
      setUndoStack(undoRef.current);
      setRemoved((currentSet) => {
        const next = new Set(currentSet);
        next.delete(entry.itemId);
        return next;
      });
      setDeckQueue((prev) => {
        const restored = entry.item ?? prev.find((item) => item.id === entry.itemId);
        if (!restored) return prev;
        return [restored, ...prev.filter((item) => item.id !== entry.itemId)];
      });
      toast("已撤销上一步", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  }, [rate, toast, undoRating]);

  const pushUndo = (entry: UndoEntry) => {
    undoRef.current = [...undoRef.current, entry].slice(-30);
    setUndoStack(undoRef.current);
  };

  const handleRate = async (item: ItemRead, value: 0 | 1, strength = 1, force = false) => {
    if (!force && Date.now() < suppressClickUntilRef.current) return;
    if (pendingIds.has(item.id)) return;
    const previous =
      item.rate && item.rate.rate_type === 1 ? (item.rate.rate_value as 0 | 1) : null;
    setPendingIds((prev) => new Set(prev).add(item.id));
    setRemoved((currentSet) => new Set(currentSet).add(item.id));
    resetDrag();
    try {
      await rate.mutateAsync({ itemId: item.id, value, strength });
      pushUndo({ itemId: item.id, previous, item });
      toast(
        value === 1
          ? strength >= 2
            ? "已标记为神作/强推 ⭐"
            : "已标记为喜欢"
          : "已标记为不喜欢",
        {
          tone: "success",
          action: { label: "撤销", onClick: handleUndo },
        },
      );
    } catch (error) {
      setRemoved((currentSet) => {
        const next = new Set(currentSet);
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

  const handleSkip = async (item: ItemRead, force = false) => {
    if (!force && Date.now() < suppressClickUntilRef.current) return;
    if (pendingIds.has(item.id)) return;
    setPendingIds((prev) => new Set(prev).add(item.id));
    setRemoved((currentSet) => new Set(currentSet).add(item.id));
    resetDrag();
    try {
      await skip.mutateAsync(item.id);
      toast("已跳过，将作为弱负反馈参与后续训练", { tone: "info" });
    } catch (error) {
      setRemoved((currentSet) => {
        const next = new Set(currentSet);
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

  const onTouchStart = (event: ReactTouchEvent<HTMLDivElement>) => {
    if (current && pendingIds.has(current.id)) return;
    const touch = event.touches[0];
    touchRef.current = { startX: touch.clientX, startY: touch.clientY, axis: null };
    dragRef.current = 0;
    setDragging(true);
  };

  const onTouchMove = (event: ReactTouchEvent<HTMLDivElement>) => {
    const start = touchRef.current;
    if (!start) return;
    const touch = event.touches[0];
    const dx = touch.clientX - start.startX;
    const dy = touch.clientY - start.startY;
    if (!start.axis) {
      if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
      start.axis = Math.abs(dx) > Math.abs(dy) ? "x" : "y";
    }
    if (start.axis !== "x") return;
    const next = Math.max(-160, Math.min(160, dx));
    dragRef.current = next;
    setDragX(next);
  };

  const onTouchEnd = () => {
    const start = touchRef.current;
    touchRef.current = null;
    setDragging(false);
    const dx = dragRef.current;
    if (!start || start.axis !== "x" || !current) {
      dragRef.current = 0;
      setDragX(0);
      return;
    }
    if (dx >= 100) {
      suppressClickUntilRef.current = Date.now() + 400;
      void handleRate(current, 1, 1, true);
    } else if (dx <= -100) {
      suppressClickUntilRef.current = Date.now() + 400;
      void handleRate(current, 0, 1, true);
    } else {
      dragRef.current = 0;
      setDragX(0);
    }
  };

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (isEditableTarget(event.target)) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();

      if (event.key === " " || key === "spacebar") {
        event.preventDefault();
        setPreview((value) => (value ? null : current));
        return;
      }
      if (event.key === "Escape") {
        setPreview(null);
        return;
      }
      if (preview) return;
      if (key === "z") {
        event.preventDefault();
        void handleUndo();
        return;
      }
      if (!current) return;
      if (event.key === "ArrowRight" || key === "l") {
        event.preventDefault();
        void handleRate(current, 1);
      } else if (event.key === "ArrowLeft" || key === "d") {
        event.preventDefault();
        void handleRate(current, 0);
      } else if (key === "s") {
        event.preventDefault();
        void handleSkip(current);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [current, preview, undoStack, rate.isPending, skip.isPending, handleUndo]);

  const filterControls = (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex rounded-xl bg-zinc-100 p-1 dark:bg-white/[0.04]">
        {(
          [
            ["unrated", "未打标"],
            ["liked", "已喜欢"],
            ["disliked", "已不喜欢"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              filter === value
                ? "bg-white text-amber-600 shadow-sm dark:bg-[#1E1E26] dark:text-amber-400"
                : "text-zinc-500 dark:text-zinc-400"
            }`}
            onClick={() => setFilter(value)}
          >
            {label}
          </button>
        ))}
      </div>

      <select
        className="input w-auto py-1.5"
        value={sort}
        onChange={(event) => setSort(event.target.value as Sort)}
      >
        <option value="uncertain">智能主动学习（不确定优先）</option>
        <option value="latest">最新优先</option>
      </select>
    </div>
  );

  return (
    <div className="animate-fade-in">
      {showDeck ? (
        <div className="mb-2">
          <div className="flex items-center gap-2 rounded-2xl border border-zinc-200 bg-white/90 px-3 py-2 shadow-sm backdrop-blur dark:border-white/[0.07] dark:bg-[#121216]/90">
            <span className="min-w-0 flex-1 truncate text-sm font-bold text-zinc-900 dark:text-white">
              极速打标 · 剩余 {query.data?.total ?? 0} 张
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
            <div className="card mt-2 flex flex-col gap-2 p-3">
              {filterControls}
              <button
                type="button"
                className="btn-ghost self-start px-2 py-1 text-xs"
                onClick={() => {
                  resetQueue();
                  void query.refetch();
                }}
              >
                <RotateCcw size={13} />
                重置本页
              </button>
            </div>
          )}
        </div>
      ) : (
        <>
          <PageHeader
            title="极速打标"
            description="专注当前卡片，使用键盘快速积累训练样本。所有操作即时生效并可撤销。"
            actions={
              <button
                type="button"
                className="btn-ghost"
                onClick={() => {
                  resetQueue();
                  void query.refetch();
                }}
              >
                <RotateCcw size={15} />
                重置本页
              </button>
            }
          />

          <div className="card mb-4 flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
            {filterControls}

            <div className="flex items-center justify-between gap-2 sm:justify-end">
              <div className="flex rounded-xl bg-zinc-100 p-1 md:hidden dark:bg-white/[0.04]">
                {(
                  [
                    ["swipe", "滑卡"],
                    ["list", "列表"],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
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
              <div className="flex items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400">
                <Sparkles size={14} className="text-amber-500" />
                剩余 {query.data?.total ?? 0} 张 · 本页{" "}
                {showDeck ? deckItems.length : items.length} 张待处理
              </div>
            </div>
          </div>

          <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-zinc-200 bg-white/60 px-3 py-2 text-[11px] text-zinc-500 dark:border-white/[0.07] dark:bg-[#121216]/60 dark:text-zinc-400">
            <span className="font-semibold text-zinc-600 dark:text-zinc-300">快捷键</span>
            <kbd className="rounded bg-zinc-100 px-1.5 py-0.5 dark:bg-[#1A1A20]">→ / L</kbd> 喜欢
            <kbd className="rounded bg-zinc-100 px-1.5 py-0.5 dark:bg-[#1A1A20]">← / D</kbd>{" "}
            不喜欢
            <kbd className="rounded bg-zinc-100 px-1.5 py-0.5 dark:bg-[#1A1A20]">S</kbd> 跳过
            <kbd className="rounded bg-zinc-100 px-1.5 py-0.5 dark:bg-[#1A1A20]">Space</kbd>{" "}
            大图
            <kbd className="rounded bg-zinc-100 px-1.5 py-0.5 dark:bg-[#1A1A20]">Z</kbd> 撤销
            <span className="sm:hidden">左右滑动卡片：右滑喜欢 / 左滑不喜欢</span>
            <span className="ml-auto hidden sm:inline">当前目标：{current?.fanhao ?? "—"}</span>
          </div>
        </>
      )}

      {query.isLoading ? (
        <Spinner label="正在加载打标队列…" />
      ) : query.isError ? (
        <EmptyState
          title="打标队列加载失败"
          description={errorMessage(query.error)}
          action={
            <button type="button" className="btn-primary" onClick={() => void query.refetch()}>
              重试
            </button>
          }
        />
      ) : showDeck ? (
        deckItems.length === 0 ? (
          query.isFetching ? (
            <Spinner label="正在加载更多…" />
          ) : (
            <EmptyState
              icon={ThumbsUp}
              title="本页已全部处理"
              description="可以刷新队列获取更多作品，或切换筛选与排序条件。"
              action={
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    resetQueue();
                    void query.refetch();
                  }}
                >
                  刷新队列
                </button>
              }
            />
          )
        ) : (
          <MobileSwipeDeck
            items={deckItems}
            canUndo={undoStack.length > 0}
            onRate={(item, value, strength) =>
              void handleRate(item, value, strength ?? 1, true)
            }
            onSkip={(item) => void handleSkip(item, true)}
            onUndo={() => void handleUndo()}
            onOpenDetail={(item) => setDetailItemId(item.id)}
          />
        )
      ) : items.length === 0 ? (
        <EmptyState
          icon={ThumbsUp}
          title="本页已全部处理"
          description="可以刷新队列获取更多作品，或切换筛选与排序条件。"
          action={
            <button
              type="button"
              className="btn-primary"
              onClick={() => {
                resetQueue();
                void query.refetch();
              }}
            >
              刷新队列
            </button>
          }
        />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
            {items.map((item, index) => {
              const isCurrent = index === 0;
              return (
                <div
                  key={item.id}
                  className={`relative rounded-2xl ${
                    isCurrent
                      ? dragX > 20
                        ? "ring-2 ring-emerald-500/80"
                        : dragX < -20
                          ? "ring-2 ring-rose-500/80"
                          : "ring-2 ring-amber-500/70"
                      : ""
                  }`}
                  style={
                    isCurrent
                      ? {
                          transform: `translateX(${dragX}px)`,
                          transition: dragging ? "none" : "transform 200ms ease",
                          touchAction: "pan-y",
                        }
                      : undefined
                  }
                  onTouchStart={isCurrent ? onTouchStart : undefined}
                  onTouchMove={isCurrent ? onTouchMove : undefined}
                  onTouchEnd={isCurrent ? onTouchEnd : undefined}
                  onTouchCancel={isCurrent ? onTouchEnd : undefined}
                >
                  {isCurrent && (
                    <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-between px-4">
                      <span
                        className="badge bg-emerald-500 text-white shadow-lg"
                        style={{ opacity: Math.min(1, Math.max(0, dragX / 100)) }}
                      >
                        <ThumbsUp size={14} />
                        喜欢
                      </span>
                      <span
                        className="badge bg-rose-500 text-white shadow-lg"
                        style={{ opacity: Math.min(1, Math.max(0, -dragX / 100)) }}
                      >
                        <ThumbsDown size={14} />
                        不喜欢
                      </span>
                    </div>
                  )}
                  <ItemCard
                    item={item}
                    actions={
                      <div className="grid grid-cols-3 gap-1.5">
                        <button
                          type="button"
                          className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-black/[0.05] bg-zinc-100 px-2 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-emerald-500/15 hover:text-emerald-600 disabled:opacity-50 dark:border-white/[0.06] dark:bg-white/[0.05] dark:text-zinc-300 dark:hover:bg-emerald-500/15 dark:hover:text-emerald-400"
                          disabled={pendingIds.has(item.id)}
                          onClick={() => void handleRate(item, 1)}
                        >
                          <ThumbsUp size={14} />
                          喜欢
                        </button>
                        <button
                          type="button"
                          className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-black/[0.05] bg-zinc-100 px-2 py-1.5 text-xs font-medium text-zinc-600 transition hover:bg-rose-500/15 hover:text-rose-600 disabled:opacity-50 dark:border-white/[0.06] dark:bg-white/[0.05] dark:text-zinc-300 dark:hover:bg-rose-500/15 dark:hover:text-rose-400"
                          disabled={pendingIds.has(item.id)}
                          onClick={() => void handleRate(item, 0)}
                        >
                          <ThumbsDown size={14} />
                          不喜欢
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
                </div>
              );
            })}
          </div>

          <div className="mt-3 flex items-center justify-between">
            <button
              type="button"
              className="btn-ghost"
              disabled={undoStack.length === 0}
              onClick={() => void handleUndo()}
            >
              <Undo2 size={15} />
              撤销上一步（Z）
            </button>
            <span className="text-xs text-zinc-400">本页可撤销 {undoStack.length} 步</span>
          </div>

          <Pagination
            page={page}
            pages={query.data?.pages ?? 1}
            total={query.data?.total ?? 0}
            onPage={(next) => {
              setPage(next);
              resetQueue();
            }}
          />
        </>
      )}

      <Modal
        open={preview !== null}
        onClose={() => setPreview(null)}
        title={preview?.fanhao}
        wide
      >
        {preview && (
          <>
            <img
              src={`/api/v1/media/cover/${encodeURIComponent(preview.fanhao)}`}
              alt={preview.fanhao}
              className="max-h-[75vh] w-full rounded-xl object-contain"
            />
            <p className="mt-2 text-sm text-zinc-500 dark:text-zinc-400">{preview.title}</p>
          </>
        )}
      </Modal>

      <ItemDetailDrawer
        itemId={detailItemId}
        open={detailItemId !== null}
        onClose={() => setDetailItemId(null)}
      />
    </div>
  );
}
