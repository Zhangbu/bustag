import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  Bookmark,
  CalendarDays,
  ChevronRight,
  Clock3,
  ImageOff,
  ShieldCheck,
  Star,
  UserPlus,
} from "lucide-react";

import {
  useAddToCollection,
  useCollections,
  useCreateSubscription,
  useRateItem,
} from "../api/hooks";
import type { CollectionRead, ItemRead } from "../api/types";
import { usePrivacy } from "../hooks/usePrivacyMode";
import { errorMessage, formatDate, reasonTone, splitReason } from "../lib/utils";
import { ItemDetailDrawer } from "./ItemDetailDrawer";
import { useToast } from "./Toast";
import { Modal, Spinner } from "./ui";

const TAG_ORDER = ["star", "genre", "maker", "director", "publisher", "series"];

function tagEntries(item: ItemRead): Array<{ type: string; value: string }> {
  const entries: Array<{ type: string; value: string }> = [];
  const seen = new Set<string>();
  for (const type of Object.keys(item.tags)) {
    for (const value of item.tags[type] ?? []) {
      const key = `${type}:${value}`;
      if (seen.has(key)) continue;
      seen.add(key);
      entries.push({ type, value });
    }
  }
  entries.sort((a, b) => {
    const left = TAG_ORDER.indexOf(a.type);
    const right = TAG_ORDER.indexOf(b.type);
    return (left === -1 ? 99 : left) - (right === -1 ? 99 : right);
  });
  return entries;
}

export function ItemCard({
  item,
  actions,
  showScore = true,
  showReasons = true,
}: {
  item: ItemRead;
  actions?: ReactNode;
  showScore?: boolean;
  showReasons?: boolean;
}) {
  const { privacy } = usePrivacy();
  const toast = useToast();
  const rate = useRateItem();
  const collections = useCollections();
  const addToCollection = useAddToCollection();
  const createSubscription = useCreateSubscription();
  const [preview, setPreview] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [collectionOpen, setCollectionOpen] = useState(false);
  const [coverFailed, setCoverFailed] = useState(false);
  const tags = tagEntries(item);
  const scorePercent =
    item.score === null || item.score === undefined ? null : Math.round(item.score * 100);
  const blurClass = privacy ? "privacy-blur" : "";
  const userRate =
    item.rate && item.rate.rate_type === 1 ? item.rate : null;
  const isStrong =
    (userRate?.rate_value === 1 && (userRate.strength ?? 1) >= 2) ||
    (item.strength ?? 1) >= 2;
  const firstStar = item.tags.star?.[0];

  const handleStrong = async () => {
    if (rate.isPending) return;
    try {
      await rate.mutateAsync({
        itemId: item.id,
        value: 1,
        strength: isStrong ? 1 : 2,
      });
      toast(isStrong ? "已取消神作/强推" : "已标记为神作/强推 ⭐", {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleAddToCollection = async (collection: CollectionRead) => {
    if (addToCollection.isPending) return;
    try {
      const result = await addToCollection.mutateAsync({
        collectionId: collection.id,
        itemId: item.id,
      });
      toast(
        result.added
          ? `已加入收藏夹「${collection.name}」`
          : `已在收藏夹「${collection.name}」中`,
        { tone: result.added ? "success" : "info" },
      );
      setCollectionOpen(false);
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleFollow = async (
    targetType: "star" | "series_prefix",
    value: string,
  ) => {
    if (createSubscription.isPending) return;
    try {
      await createSubscription.mutateAsync({
        target_type: targetType,
        target_value: value,
        enabled: true,
        notify: true,
      });
      toast(
        `已关注${targetType === "star" ? "演员" : "系列"}：${value}`,
        { tone: "success" },
      );
    } catch (error) {
      const message = errorMessage(error);
      toast(
        message.includes("already exists") ? "已在关注列表中" : message,
        { tone: message.includes("already exists") ? "info" : "error" },
      );
    }
  };

  const glassButton =
    "flex h-8 w-8 items-center justify-center rounded-full border border-white/15 bg-black/55 text-zinc-100 backdrop-blur-md transition hover:bg-black/75 hover:text-amber-300 active:scale-95 disabled:opacity-50";

  return (
    <article className="card card-hover group flex flex-col overflow-hidden">
      <div className="relative overflow-hidden">
        {coverFailed ? (
          <div className="flex aspect-[16/10] w-full flex-col items-center justify-center gap-2 bg-gradient-to-br from-zinc-800 to-zinc-950 text-zinc-500">
            <ImageOff size={28} />
            <span className="font-mono text-xs font-medium">{item.fanhao}</span>
          </div>
        ) : (
          <button
            type="button"
            className="block w-full cursor-zoom-in overflow-hidden"
            onClick={() => setPreview(true)}
            aria-label={`查看 ${item.fanhao} 封面`}
          >
            <img
              src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
              alt={item.fanhao}
              loading="lazy"
              className={`aspect-[16/10] w-full bg-zinc-100 object-cover transition duration-500 group-hover:scale-[1.04] dark:bg-zinc-800 ${blurClass}`}
              onError={() => setCoverFailed(true)}
            />
          </button>
        )}

        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-1/2 bg-gradient-to-t from-black/90 via-black/25 to-transparent" />

        <div className="absolute left-2 top-2 flex flex-wrap gap-1">
          {scorePercent !== null && showScore && (
            <span className="badge border border-white/10 bg-black/60 text-zinc-100 backdrop-blur-md">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  scorePercent >= 50 ? "bg-emerald-400" : "bg-rose-400"
                }`}
              />
              {scorePercent}%
            </span>
          )}
          {item.whitelisted && (
            <span className="badge border border-emerald-400/30 bg-black/60 text-emerald-300 backdrop-blur-md">
              <ShieldCheck size={11} />
              白名单
            </span>
          )}
          {isStrong && (
            <span className="badge border border-amber-400/40 bg-black/60 text-amber-300 backdrop-blur-md">
              <Star size={11} fill="currentColor" />
              神作
            </span>
          )}
        </div>
        <span className="absolute right-2 top-2 rounded-lg border border-white/10 bg-black/60 px-2 py-0.5 font-mono text-[11px] font-semibold tracking-wide text-zinc-100 backdrop-blur-md">
          {item.fanhao}
        </span>

        <div className="absolute inset-x-2 bottom-2 flex translate-y-1 items-center justify-end gap-1.5 opacity-0 transition duration-200 group-hover:translate-y-0 group-hover:opacity-100 max-lg:translate-y-0 max-lg:opacity-100">
          <button
            type="button"
            className={`${glassButton} ${
              isStrong ? "border-amber-400/50 bg-amber-500/25 text-amber-300" : ""
            }`}
            disabled={rate.isPending}
            onClick={() => void handleStrong()}
            title={isStrong ? "取消神作/强推" : "标记为神作/强推 ⭐"}
            aria-label={isStrong ? "取消神作/强推" : "标记为神作/强推"}
          >
            <Star size={14} fill={isStrong ? "currentColor" : "none"} />
          </button>
          <button
            type="button"
            className={glassButton}
            onClick={() => setCollectionOpen(true)}
            title="加入收藏夹"
            aria-label="加入收藏夹"
          >
            <Bookmark size={14} />
          </button>
          {firstStar && (
            <button
              type="button"
              className={glassButton}
              disabled={createSubscription.isPending}
              onClick={() => void handleFollow("star", firstStar)}
              title={`关注演员 ${firstStar}`}
              aria-label={`关注演员 ${firstStar}`}
            >
              <UserPlus size={14} />
            </button>
          )}
          <button
            type="button"
            className={glassButton}
            onClick={() => setDetailOpen(true)}
            title="打开详情"
            aria-label="打开详情"
          >
            <ArrowUpRight size={14} />
          </button>
        </div>
      </div>

      <div className="flex flex-1 flex-col gap-2 p-3">
        <div className={blurClass}>
          <Link
            to={`/search?q=${encodeURIComponent(item.fanhao)}`}
            className="line-clamp-2 text-[13px] font-medium leading-snug text-zinc-900 hover:text-amber-500 dark:text-zinc-100 dark:hover:text-amber-400"
            title={item.title}
          >
            {item.title}
          </Link>
        </div>

        <div className="flex items-center gap-1.5 text-[11px] text-zinc-500 dark:text-zinc-400">
          <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap">
            <CalendarDays size={11} className="shrink-0" />
            <span className="whitespace-nowrap">{formatDate(item.release_date)}</span>
          </span>
          {item.length_minutes ? (
            <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap">
              · <Clock3 size={11} />
              {item.length_minutes} 分钟
            </span>
          ) : null}
          {firstStar && (
            <span className="min-w-0 truncate">· {firstStar}</span>
          )}
          <button
            type="button"
            className="ml-auto inline-flex shrink-0 items-center gap-0.5 rounded-lg px-1.5 py-0.5 text-[11px] font-medium text-zinc-500 transition hover:bg-amber-500/10 hover:text-amber-600 dark:text-zinc-400 dark:hover:text-amber-400"
            onClick={() => setDetailOpen(true)}
          >
            详情
            <ChevronRight size={12} />
          </button>
        </div>

        {showReasons && item.explain.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {item.explain.slice(0, 3).map((reason, index) => {
              const { text } = splitReason(reason);
              return (
                <span
                  key={`${reason.feature}-${index}`}
                  className={reasonTone(reason)}
                  title={`${reason.feature} (${reason.weight >= 0 ? "+" : ""}${reason.weight})`}
                >
                  {reason.feature.startsWith("rule:") ? "规则 " : ""}
                  {text}
                  <span className="opacity-70">
                    {reason.weight >= 0 ? "+" : ""}
                    {reason.weight.toFixed(2)}
                  </span>
                </span>
              );
            })}
          </div>
        )}

        {tags.length > 0 && (
          <div className={`mt-auto flex flex-wrap gap-1 ${blurClass}`}>
            {tags.slice(0, 4).map((tag) => (
              <Link
                key={`${tag.type}:${tag.value}`}
                to={`/search?${new URLSearchParams({
                  tag_type: tag.type,
                  tag_value: tag.value,
                }).toString()}`}
                className="badge bg-zinc-100 text-zinc-600 transition hover:bg-amber-500/10 hover:text-amber-600 dark:bg-white/[0.05] dark:text-zinc-400 dark:hover:bg-amber-500/10 dark:hover:text-amber-400"
              >
                {tag.value}
              </Link>
            ))}
            {tags.length > 4 && (
              <span className="badge bg-zinc-100 text-zinc-500 dark:bg-white/[0.05] dark:text-zinc-500">
                +{tags.length - 4}
              </span>
            )}
          </div>
        )}

        {actions && <div className="mt-1">{actions}</div>}
      </div>

      <Modal
        open={collectionOpen}
        onClose={() => setCollectionOpen(false)}
        title={`加入收藏夹 · ${item.fanhao}`}
      >
        {collections.isLoading ? (
          <Spinner label="加载收藏夹…" />
        ) : collections.isError ? (
          <p className="text-sm text-rose-500">
            {errorMessage(collections.error)}
          </p>
        ) : (collections.data?.length ?? 0) === 0 ? (
          <p className="text-sm text-zinc-500">暂无收藏夹，请先到收藏夹页面创建。</p>
        ) : (
          <div className="space-y-2">
            {collections.data?.map((collection) => (
              <button
                key={collection.id}
                type="button"
                className="flex w-full items-center justify-between gap-2 rounded-xl border border-black/[0.06] px-3 py-2 text-left text-sm transition hover:border-amber-500/40 hover:bg-amber-500/[0.06] dark:border-white/[0.07]"
                disabled={addToCollection.isPending}
                onClick={() => void handleAddToCollection(collection)}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <Bookmark size={15} className="shrink-0 text-amber-500" />
                  <span className="truncate font-medium text-zinc-700 dark:text-zinc-200">
                    {collection.name}
                  </span>
                  {collection.is_system && (
                    <span className="badge bg-zinc-100 text-zinc-500 dark:bg-white/[0.05] dark:text-zinc-400">
                      系统
                    </span>
                  )}
                </span>
                <span className="shrink-0 text-xs text-zinc-400">
                  {collection.item_count} 部
                </span>
              </button>
            ))}
          </div>
        )}
      </Modal>

      <Modal open={preview} onClose={() => setPreview(false)} title={item.fanhao} wide>
        {coverFailed ? (
          <div className="flex aspect-video items-center justify-center rounded-xl bg-zinc-900 text-zinc-500">
            封面不可用
          </div>
        ) : (
          <img
            src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
            alt={item.fanhao}
            className="max-h-[75vh] w-full rounded-xl object-contain"
          />
        )}
        <p className="mt-2 text-sm text-zinc-500 dark:text-zinc-400">{item.title}</p>
      </Modal>

      <ItemDetailDrawer
        itemId={item.id}
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
      />
    </article>
  );
}
