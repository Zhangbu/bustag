import { useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";
import {
  CalendarDays,
  ChevronRight,
  Clock3,
  ImageOff,
  SkipForward,
  Star,
  ThumbsDown,
  ThumbsUp,
  Undo2,
} from "lucide-react";

import type { ItemRead } from "../api/types";
import { usePrivacy } from "../hooks/usePrivacyMode";
import { formatDate } from "../lib/utils";

export type SwipeDirection = "left" | "right" | "up" | "down";

interface MobileSwipeDeckProps {
  items: ItemRead[];
  canUndo: boolean;
  onRate: (item: ItemRead, value: 0 | 1, strength?: number) => void;
  onSkip: (item: ItemRead) => void;
  onUndo: () => void;
  onOpenDetail: (item: ItemRead) => void;
}

const SWIPE_THRESHOLD = 90;
const FLY_DURATION = 280;
const SNAP_TRANSITION =
  "transform 340ms cubic-bezier(0.22, 1, 0.36, 1), opacity 260ms ease";
const FLY_TRANSITION =
  "transform 300ms cubic-bezier(0.22, 1, 0.36, 1), opacity 240ms ease";

interface DragState {
  dx: number;
  dy: number;
  active: boolean;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function flyTransform(direction: SwipeDirection, dx: number, dy: number): string {
  const vw = typeof window !== "undefined" ? window.innerWidth : 400;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  switch (direction) {
    case "right":
      return `translate3d(${vw * 1.25}px, ${dy}px, 0) rotate(24deg)`;
    case "left":
      return `translate3d(${-vw * 1.25}px, ${dy}px, 0) rotate(-24deg)`;
    case "up":
      return `translate3d(${dx}px, ${-vh * 1.25}px, 0) rotate(${dx * 0.02}deg)`;
    case "down":
      return `translate3d(${dx}px, ${vh * 1.25}px, 0) rotate(${dx * 0.02}deg)`;
  }
}

function DeckCard({
  item,
  onOpenDetail,
}: {
  item: ItemRead;
  onOpenDetail: (item: ItemRead) => void;
}) {
  const { privacy } = usePrivacy();
  const [coverFailed, setCoverFailed] = useState(false);
  const blurClass = privacy ? "privacy-blur" : "";
  const scorePercent =
    item.score === null || item.score === undefined ? null : Math.round(item.score * 100);
  const stars = item.tags.star ?? [];
  const tagValues = Array.from(new Set(Object.values(item.tags).flat())).slice(0, 5);
  const isStrong = item.strength >= 2 && item.rate?.rate_value === 1;

  return (
    <div className="relative h-full w-full overflow-hidden rounded-3xl bg-slate-900 shadow-2xl">
      {coverFailed ? (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-gradient-to-br from-slate-800 to-slate-950 text-slate-500">
          <ImageOff size={36} />
          <span className="text-sm font-semibold">{item.fanhao}</span>
        </div>
      ) : (
        <img
          src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
          alt={item.fanhao}
          draggable={false}
          className={`absolute inset-0 h-full w-full select-none bg-slate-800 object-cover ${blurClass}`}
          onError={() => setCoverFailed(true)}
        />
      )}

      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-slate-950 via-slate-950/25 to-transparent" />

      <div className="absolute inset-x-0 bottom-0 z-10 bg-gradient-to-t from-slate-950 via-slate-950/85 to-transparent px-4 pb-4 pt-20 text-white">
        <div className={blurClass}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-lg bg-white/15 px-2 py-0.5 text-xs font-bold tracking-wider backdrop-blur-sm">
              {item.fanhao}
            </span>
            {scorePercent !== null && (
              <span
                className={`badge shadow ${
                  scorePercent >= 50 ? "bg-emerald-500 text-white" : "bg-rose-500 text-white"
                }`}
              >
                <ThumbsUp size={11} />
                匹配 {scorePercent}%
              </span>
            )}
            {isStrong && (
              <span className="badge bg-amber-400 text-slate-900 shadow">
                <Star size={11} fill="currentColor" />
                神作
              </span>
            )}
          </div>

          <p className="mt-2 line-clamp-2 text-base font-bold leading-snug drop-shadow">
            {item.title}
          </p>

          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-white/75">
            <span className="inline-flex items-center gap-1">
              <CalendarDays size={11} />
              {formatDate(item.release_date)}
            </span>
            {item.length_minutes ? (
              <span className="inline-flex items-center gap-1">
                <Clock3 size={11} />
                {item.length_minutes} 分钟
              </span>
            ) : null}
            {item.series_prefix && (
              <span className="inline-flex items-center gap-1 truncate">
                {item.series_prefix}
              </span>
            )}
          </div>

          {stars.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1 text-[11px]">
              <span className="text-white/55">演员</span>
              {stars.slice(0, 3).map((star) => (
                <span key={star} className="rounded-full bg-white/10 px-2 py-0.5 text-white/90">
                  {star}
                </span>
              ))}
              {stars.length > 3 && <span className="text-white/60">+{stars.length - 3}</span>}
            </div>
          )}

          {tagValues.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {tagValues.map((tag) => (
                <span
                  key={tag}
                  className="max-w-[9rem] truncate rounded-full bg-white/10 px-2 py-0.5 text-[10px] text-white/80"
                >
                  {tag}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="mt-3 flex justify-end">
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded-full bg-white/15 px-3 py-1.5 text-xs font-semibold text-white backdrop-blur-sm transition active:scale-95"
            onPointerDown={(event) => event.stopPropagation()}
            onClick={() => onOpenDetail(item)}
          >
            详情
            <ChevronRight size={13} />
          </button>
        </div>
      </div>
    </div>
  );
}

export function MobileSwipeDeck({
  items,
  canUndo,
  onRate,
  onSkip,
  onUndo,
  onOpenDetail,
}: MobileSwipeDeckProps) {
  const [drag, setDrag] = useState<DragState>({ dx: 0, dy: 0, active: false });
  const [flying, setFlying] = useState<SwipeDirection | null>(null);
  const pointerRef = useRef<{ id: number; startX: number; startY: number } | null>(null);
  const flyingRef = useRef<SwipeDirection | null>(null);
  const timerRef = useRef<number | null>(null);
  const topRef = useRef<ItemRead | null>(items[0] ?? null);
  const onRateRef = useRef(onRate);
  const onSkipRef = useRef(onSkip);
  topRef.current = items[0] ?? null;
  onRateRef.current = onRate;
  onSkipRef.current = onSkip;

  const top = items[0] ?? null;
  const topId = top?.id ?? null;

  useEffect(() => {
    pointerRef.current = null;
    flyingRef.current = null;
    setFlying(null);
    setDrag({ dx: 0, dy: 0, active: false });
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, [topId]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, []);

  const triggerFly = (direction: SwipeDirection) => {
    if (!topRef.current || flyingRef.current) return;
    flyingRef.current = direction;
    pointerRef.current = null;
    setFlying(direction);
    setDrag({ dx: 0, dy: 0, active: false });
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      const item = topRef.current;
      flyingRef.current = null;
      setFlying(null);
      setDrag({ dx: 0, dy: 0, active: false });
      if (!item) return;
      if (direction === "right") onRateRef.current(item, 1, 1);
      else if (direction === "left") onRateRef.current(item, 0, 1);
      else if (direction === "up") onRateRef.current(item, 1, 2);
      else onSkipRef.current(item);
    }, FLY_DURATION);
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (flyingRef.current || !topRef.current) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    const target = event.target as HTMLElement | null;
    if (target?.closest("button, a, input, textarea, select")) return;
    pointerRef.current = { id: event.pointerId, startX: event.clientX, startY: event.clientY };
    try {
      event.currentTarget.setPointerCapture(event.pointerId);
    } catch {
      /* ignore */
    }
    setDrag({ dx: 0, dy: 0, active: true });
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = pointerRef.current;
    if (!pointer || pointer.id !== event.pointerId) return;
    setDrag({
      dx: event.clientX - pointer.startX,
      dy: event.clientY - pointer.startY,
      active: true,
    });
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = pointerRef.current;
    if (!pointer || pointer.id !== event.pointerId) return;
    pointerRef.current = null;
    try {
      event.currentTarget.releasePointerCapture(event.pointerId);
    } catch {
      /* ignore */
    }
    const dx = event.clientX - pointer.startX;
    const dy = event.clientY - pointer.startY;
    const horizontal = Math.abs(dx) >= Math.abs(dy);
    if (horizontal && dx >= SWIPE_THRESHOLD) {
      triggerFly("right");
    } else if (horizontal && dx <= -SWIPE_THRESHOLD) {
      triggerFly("left");
    } else if (!horizontal && dy <= -SWIPE_THRESHOLD) {
      triggerFly("up");
    } else if (!horizontal && dy >= SWIPE_THRESHOLD) {
      triggerFly("down");
    } else {
      setDrag({ dx: 0, dy: 0, active: false });
    }
  };

  const onPointerCancel = (event: ReactPointerEvent<HTMLDivElement>) => {
    const pointer = pointerRef.current;
    if (!pointer || pointer.id !== event.pointerId) return;
    pointerRef.current = null;
    if (!flyingRef.current) {
      setDrag({ dx: 0, dy: 0, active: false });
    }
  };

  const stamps = (() => {
    if (flying) {
      return {
        like: flying === "right" ? 1 : 0,
        nope: flying === "left" ? 1 : 0,
        star: flying === "up" ? 1 : 0,
        skip: flying === "down" ? 1 : 0,
      };
    }
    if (!drag.active) return { like: 0, nope: 0, star: 0, skip: 0 };
    const { dx, dy } = drag;
    const horizontal = Math.abs(dx) >= Math.abs(dy);
    return {
      like: horizontal && dx > 0 ? clamp(dx / SWIPE_THRESHOLD, 0, 1) : 0,
      nope: horizontal && dx < 0 ? clamp(-dx / SWIPE_THRESHOLD, 0, 1) : 0,
      star: !horizontal && dy < 0 ? clamp(-dy / SWIPE_THRESHOLD, 0, 1) : 0,
      skip: !horizontal && dy > 0 ? clamp(dy / SWIPE_THRESHOLD, 0, 1) : 0,
    };
  })();

  const topTransform = flying
    ? flyTransform(flying, drag.dx, drag.dy)
    : drag.active
      ? `translate3d(${drag.dx}px, ${drag.dy}px, 0) rotate(${clamp(drag.dx * 0.06, -18, 18)}deg)`
      : "translate3d(0px, 0px, 0) rotate(0deg)";
  const topTransition = flying
    ? FLY_TRANSITION
    : drag.active
      ? "none"
      : SNAP_TRANSITION;

  const busy = flying !== null;
  const visible = items.slice(0, 3);

  return (
    <div className="w-full select-none">
      <div className="relative mx-auto h-[min(58dvh,560px)] min-h-[360px] w-full max-w-sm">
        {visible
          .map((item, index) => ({ item, index }))
          .reverse()
          .map(({ item, index }) => {
            const isTop = index === 0;
            const stackTransform = `translateY(${index * 10}px) scale(${1 - index * 0.05})`;
            return (
              <div
                key={item.id}
                className="absolute inset-0"
                style={{
                  zIndex: 30 - index * 10,
                  transform: isTop ? topTransform : stackTransform,
                  transition: isTop ? topTransition : SNAP_TRANSITION,
                  opacity: isTop && flying ? 0.4 : 1,
                  touchAction: "none",
                  pointerEvents: isTop ? "auto" : "none",
                  willChange: "transform",
                }}
                onPointerDown={isTop ? onPointerDown : undefined}
                onPointerMove={isTop ? onPointerMove : undefined}
                onPointerUp={isTop ? onPointerUp : undefined}
                onPointerCancel={isTop ? onPointerCancel : undefined}
                aria-hidden={!isTop}
              >
                <DeckCard item={item} onOpenDetail={onOpenDetail} />

                {isTop && (
                  <>
                    {stamps.like > 0 && (
                      <div
                        className="pointer-events-none absolute left-5 top-6 z-20 -rotate-12 rounded-xl border-4 border-emerald-400 bg-emerald-500/10 px-4 py-1.5 text-2xl font-black tracking-widest text-emerald-300 shadow-lg"
                        style={{ opacity: stamps.like }}
                      >
                        喜欢 <span className="text-sm tracking-normal">LIKE</span>
                      </div>
                    )}
                    {stamps.nope > 0 && (
                      <div
                        className="pointer-events-none absolute right-5 top-6 z-20 rotate-12 rounded-xl border-4 border-rose-400 bg-rose-500/10 px-4 py-1.5 text-2xl font-black tracking-widest text-rose-300 shadow-lg"
                        style={{ opacity: stamps.nope }}
                      >
                        不喜欢 <span className="text-sm tracking-normal">NOPE</span>
                      </div>
                    )}
                    {stamps.star > 0 && (
                      <div
                        className="pointer-events-none absolute left-1/2 top-1/2 z-20 -translate-x-1/2 -translate-y-1/2 -rotate-6 rounded-xl border-4 border-amber-400 bg-amber-500/15 px-5 py-2 text-2xl font-black tracking-wider text-amber-300 shadow-lg"
                        style={{ opacity: stamps.star }}
                      >
                        神作 ⭐
                      </div>
                    )}
                    {stamps.skip > 0 && (
                      <div
                        className="pointer-events-none absolute bottom-36 left-1/2 z-20 -translate-x-1/2 rotate-3 rounded-xl border-4 border-sky-300 bg-sky-500/15 px-4 py-1.5 text-2xl font-black tracking-widest text-sky-200 shadow-lg"
                        style={{ opacity: stamps.skip }}
                      >
                        跳过 <span className="text-sm tracking-normal">SKIP</span>
                      </div>
                    )}
                  </>
                )}
              </div>
            );
          })}
      </div>

      <p className="mt-3 text-center text-[11px] text-slate-400 dark:text-slate-500">
        右滑喜欢 · 左滑不喜欢 · 上滑神作 · 下滑跳过
      </p>

      <div className="mt-3 flex items-center justify-center gap-2.5 sm:gap-3">
        <button
          type="button"
          aria-label="撤销"
          title="撤销"
          className="flex h-11 w-11 items-center justify-center rounded-full border border-slate-200 bg-white text-amber-500 shadow-md transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-slate-700 dark:bg-slate-900"
          disabled={!canUndo || busy}
          onClick={onUndo}
        >
          <Undo2 size={20} />
        </button>
        <button
          type="button"
          aria-label="不喜欢"
          title="不喜欢"
          className="flex h-14 w-14 items-center justify-center rounded-full border border-rose-200 bg-white text-rose-500 shadow-lg transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-rose-500/40 dark:bg-slate-900"
          disabled={!top || busy}
          onClick={() => triggerFly("left")}
        >
          <ThumbsDown size={24} />
        </button>
        <button
          type="button"
          aria-label="跳过"
          title="跳过"
          className="flex h-14 w-14 items-center justify-center rounded-full border border-sky-200 bg-white text-sky-600 shadow-lg transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-sky-500/40 dark:bg-slate-900 dark:text-sky-400"
          disabled={!top || busy}
          onClick={() => triggerFly("down")}
        >
          <SkipForward size={24} />
        </button>
        <button
          type="button"
          aria-label="神作强推"
          title="神作强推"
          className="flex h-14 w-14 items-center justify-center rounded-full border border-amber-300 bg-white text-amber-500 shadow-lg transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-amber-400/50 dark:bg-slate-900 dark:text-amber-400"
          disabled={!top || busy}
          onClick={() => triggerFly("up")}
        >
          <Star size={24} />
        </button>
        <button
          type="button"
          aria-label="喜欢"
          title="喜欢"
          className="flex h-14 w-14 items-center justify-center rounded-full bg-emerald-500 text-white shadow-lg transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40"
          disabled={!top || busy}
          onClick={() => triggerFly("right")}
        >
          <ThumbsUp size={24} />
        </button>
      </div>
    </div>
  );
}
