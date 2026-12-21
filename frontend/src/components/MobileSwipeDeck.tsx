import { useEffect, useMemo, useRef, useState } from "react";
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
import { formatDate, splitReason } from "../lib/utils";

export type SwipeDirection = "left" | "right" | "up" | "down";

interface MobileSwipeDeckProps {
  items: ItemRead[];
  canUndo: boolean;
  onRate: (item: ItemRead, value: 0 | 1, strength?: number) => void;
  onSkip: (item: ItemRead) => void;
  onUndo: () => void;
  onOpenDetail: (item: ItemRead) => void;
  showReasons?: boolean;
}

const SWIPE_THRESHOLD = 90;
const FLY_DURATION = 280;
const MAX_SAMPLE_IMAGES = 8;
const TAP_MOVE_TOLERANCE = 10;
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

function vibrate(ms: number): void {
  if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
    try {
      navigator.vibrate(ms);
    } catch {
      /* ignore */
    }
  }
}

function buildImageUrls(item: ItemRead): string[] {
  const fanhao = encodeURIComponent(item.fanhao);
  const sampleCount = Math.min(
    MAX_SAMPLE_IMAGES,
    Math.max(0, item.sample_image_count ?? 0),
  );
  const urls = [`/api/v1/media/cover/${fanhao}`];
  for (let index = 0; index < sampleCount; index += 1) {
    urls.push(`/api/v1/media/sample/${fanhao}/${index}`);
  }
  return urls;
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
  imageIndex,
  showReasons,
  onOpenDetail,
}: {
  item: ItemRead;
  imageIndex: number;
  showReasons: boolean;
  onOpenDetail: (item: ItemRead) => void;
}) {
  const { privacy } = usePrivacy();
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const blurClass = privacy ? "privacy-blur" : "";
  const scorePercent =
    item.score === null || item.score === undefined ? null : Math.round(item.score * 100);
  const stars = item.tags.star ?? [];
  const tagValues = Array.from(new Set(Object.values(item.tags).flat())).slice(0, 5);
  const isStrong = item.strength >= 2 && item.rate?.rate_value === 1;

  const images = useMemo(() => buildImageUrls(item), [item]);
  const safeIndex = clamp(imageIndex, 0, images.length - 1);
  const currentSrc = images[safeIndex] ?? images[0];
  const imageFailed = failedSrc === currentSrc;

  return (
    <div className="relative h-full w-full overflow-hidden rounded-3xl bg-[#121216] shadow-2xl shadow-black/50 ring-1 ring-white/[0.07]">
      {images.length > 1 && (
        <div className="pointer-events-none absolute inset-x-3 top-2.5 z-20 flex gap-1">
          {images.map((src, index) => (
            <span
              key={src}
              className={`h-[3px] flex-1 rounded-full shadow-[0_1px_2px_rgba(0,0,0,0.45)] transition-colors ${
                index <= safeIndex ? "bg-white" : "bg-white/30"
              }`}
            />
          ))}
        </div>
      )}

      {imageFailed ? (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-gradient-to-br from-zinc-800 to-[#09090B] text-zinc-500">
          <ImageOff size={36} />
          <span className="font-mono text-sm font-semibold">{item.fanhao}</span>
        </div>
      ) : (
        <img
          key={currentSrc}
          src={currentSrc}
          alt={item.fanhao}
          draggable={false}
          className={`absolute inset-0 h-full w-full select-none bg-zinc-900 object-cover ${blurClass}`}
          onError={() => setFailedSrc(currentSrc)}
        />
      )}

      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#09090B] via-[#09090B]/25 to-transparent" />

      <div className="absolute inset-x-0 bottom-0 z-10 bg-gradient-to-t from-[#09090B] via-[#09090B]/85 to-transparent px-4 pb-4 pt-20 text-white">
        <div className={blurClass}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-lg border border-white/10 bg-black/60 px-2 py-0.5 font-mono text-xs font-bold tracking-wider text-zinc-100 backdrop-blur-md">
              {item.fanhao}
            </span>
            {scorePercent !== null && (
              <span className="badge border border-white/10 bg-black/60 text-zinc-100 backdrop-blur-md">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    scorePercent >= 50 ? "bg-emerald-400" : "bg-rose-400"
                  }`}
                />
                匹配 {scorePercent}%
              </span>
            )}
            {isStrong && (
              <span className="badge border border-amber-400/40 bg-black/60 text-amber-300 backdrop-blur-md">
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

          {showReasons && item.explain.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {item.explain.slice(0, 3).map((reason, index) => {
                const { text } = splitReason(reason);
                return (
                  <span
                    key={`${reason.feature}-${index}`}
                    className={`max-w-[10.5rem] truncate rounded-full px-2 py-0.5 text-[10px] font-medium backdrop-blur-sm ${
                      reason.weight >= 0
                        ? "bg-emerald-500/20 text-emerald-200"
                        : "bg-rose-500/20 text-rose-200"
                    }`}
                    title={`${reason.feature} (${reason.weight >= 0 ? "+" : ""}${reason.weight.toFixed(2)})`}
                  >
                    {text}
                    <span className="ml-1 opacity-75">
                      {reason.weight >= 0 ? "+" : ""}
                      {reason.weight.toFixed(2)}
                    </span>
                  </span>
                );
              })}
            </div>
          )}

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
            className="inline-flex items-center gap-1 rounded-full border border-white/15 bg-black/55 px-3 py-1.5 text-xs font-semibold text-zinc-100 backdrop-blur-md transition hover:border-amber-400/40 hover:text-amber-300 active:scale-95"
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
  showReasons = false,
}: MobileSwipeDeckProps) {
  const [drag, setDrag] = useState<DragState>({ dx: 0, dy: 0, active: false });
  const [flying, setFlying] = useState<SwipeDirection | null>(null);
  const [imageIndex, setImageIndex] = useState(0);
  const pointerRef = useRef<{ id: number; startX: number; startY: number } | null>(null);
  const flyingRef = useRef<SwipeDirection | null>(null);
  const timerRef = useRef<number | null>(null);
  const crossedRef = useRef(false);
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
    crossedRef.current = false;
    setFlying(null);
    setDrag({ dx: 0, dy: 0, active: false });
    setImageIndex(0);
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, [topId]);

  // Preload the covers of the next few stacked cards and the next sample of
  // the current top card so swipes and image taps never flash blank.
  useEffect(() => {
    if (typeof window === "undefined" || typeof Image === "undefined") return;
    const urls: string[] = [];
    items.slice(1, 4).forEach((item) => {
      urls.push(buildImageUrls(item)[0]);
    });
    const topItem = items[0];
    if (topItem) {
      const topImages = buildImageUrls(topItem);
      if (imageIndex + 1 < topImages.length) {
        urls.push(topImages[imageIndex + 1]);
      }
    }
    urls.forEach((url) => {
      const img = new Image();
      img.src = url;
    });
  }, [items, imageIndex]);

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
    vibrate(15);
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
    crossedRef.current = false;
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
    const dx = event.clientX - pointer.startX;
    const dy = event.clientY - pointer.startY;
    if (
      !crossedRef.current &&
      (Math.abs(dx) >= SWIPE_THRESHOLD || Math.abs(dy) >= SWIPE_THRESHOLD)
    ) {
      crossedRef.current = true;
      vibrate(10);
    }
    setDrag({ dx, dy, active: true });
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

    // Light tap: left 40% goes to the previous image, right 40% to the next.
    if (Math.hypot(dx, dy) < TAP_MOVE_TOLERANCE) {
      const topItem = topRef.current;
      if (topItem) {
        const rect = event.currentTarget.getBoundingClientRect();
        const ratio = rect.width > 0 ? (event.clientX - rect.left) / rect.width : 0.5;
        const imageCount = buildImageUrls(topItem).length;
        if (imageCount > 1) {
          if (ratio < 0.4) {
            setImageIndex((value) => Math.max(0, value - 1));
          } else if (ratio > 0.6) {
            setImageIndex((value) => Math.min(imageCount - 1, value + 1));
          }
        }
      }
      setDrag({ dx: 0, dy: 0, active: false });
      return;
    }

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
                <DeckCard
                  item={item}
                  imageIndex={isTop ? imageIndex : 0}
                  showReasons={showReasons}
                  onOpenDetail={onOpenDetail}
                />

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
                        className="pointer-events-none absolute bottom-36 left-1/2 z-20 -translate-x-1/2 rotate-3 rounded-xl border-4 border-zinc-300 bg-zinc-500/15 px-4 py-1.5 text-2xl font-black tracking-widest text-zinc-200 shadow-lg"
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

      <p className="mt-3 text-center text-[11px] text-zinc-500 dark:text-zinc-500">
        右滑喜欢 · 左滑不喜欢 · 上滑神作 · 下滑跳过 · 轻点左右切图
      </p>

      <div className="mt-3 flex items-center justify-center gap-2.5 sm:gap-3">
        <button
          type="button"
          aria-label="撤销"
          title="撤销"
          className="flex h-11 w-11 items-center justify-center rounded-full border border-black/[0.06] bg-white text-amber-500 shadow-md transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-white/[0.08] dark:bg-[#121216] dark:text-amber-400"
          disabled={!canUndo || busy}
          onClick={onUndo}
        >
          <Undo2 size={20} />
        </button>
        <button
          type="button"
          aria-label="不喜欢"
          title="不喜欢"
          className="flex h-14 w-14 items-center justify-center rounded-full border border-rose-200 bg-white text-rose-500 shadow-lg transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-rose-500/30 dark:bg-[#121216] dark:text-rose-400"
          disabled={!top || busy}
          onClick={() => triggerFly("left")}
        >
          <ThumbsDown size={24} />
        </button>
        <button
          type="button"
          aria-label="跳过"
          title="跳过"
          className="flex h-14 w-14 items-center justify-center rounded-full border border-black/[0.06] bg-white text-zinc-600 shadow-lg transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-white/[0.1] dark:bg-[#121216] dark:text-zinc-300"
          disabled={!top || busy}
          onClick={() => triggerFly("down")}
        >
          <SkipForward size={24} />
        </button>
        <button
          type="button"
          aria-label="神作强推"
          title="神作强推"
          className="flex h-14 w-14 items-center justify-center rounded-full border border-amber-300 bg-white text-amber-500 shadow-lg transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40 dark:border-amber-400/40 dark:bg-[#121216] dark:text-amber-400"
          disabled={!top || busy}
          onClick={() => triggerFly("up")}
        >
          <Star size={24} />
        </button>
        <button
          type="button"
          aria-label="喜欢"
          title="喜欢"
          className="flex h-14 w-14 items-center justify-center rounded-full bg-emerald-500 text-white shadow-lg shadow-emerald-500/20 transition active:scale-90 disabled:cursor-not-allowed disabled:opacity-40"
          disabled={!top || busy}
          onClick={() => triggerFly("right")}
        >
          <ThumbsUp size={24} />
        </button>
      </div>
    </div>
  );
}
