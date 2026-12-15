import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  Bookmark,
  CalendarDays,
  ChevronRight,
  Clock3,
  ImageOff,
  Rss,
  ShieldCheck,
  Star,
  Tag,
  ThumbsUp,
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
  const series = item.series_prefix ?? undefined;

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

  return (
    <article className="card card-hover flex flex-col overflow-hidden">
      <div className="relative">
        {coverFailed ? (
          <div className="flex aspect-[4/3] w-full flex-col items-center justify-center gap-2 bg-gradient-to-br from-slate-800 to-slate-900 text-slate-500">
            <ImageOff size={28} />
            <span className="text-xs font-medium">{item.fanhao}</span>
          </div>
        ) : (
          <button
            type="button"
            className="block w-full cursor-zoom-in"
            onClick={() => setPreview(true)}
            aria-label={`查看 ${item.fanhao} 封面`}
          >
            <img
              src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
              alt={item.fanhao}
              loading="lazy"
              className={`aspect-[4/3] w-full bg-slate-100 object-cover dark:bg-slate-800 ${blurClass}`}
              onError={() => setCoverFailed(true)}
            />
          </button>
        )}

        <div className="absolute left-2 top-2 flex flex-wrap gap-1">
          {scorePercent !== null && showScore && (
            <span
              className={`badge shadow ${
                scorePercent >= 50
                  ? "bg-emerald-500 text-white"
                  : "bg-rose-500 text-white"
              }`}
            >
              <ThumbsUp size={11} />
              {scorePercent}%
            </span>
          )}
          {item.whitelisted && (
            <span className="badge bg-white/90 text-emerald-700 shadow dark:bg-slate-900/90 dark:text-emerald-300">
              <ShieldCheck size={11} />
              白名单
            </span>
          )}
          {isStrong && (
            <span className="badge bg-amber-400 text-slate-900 shadow">
              <Star size={11} fill="currentColor" />
              神作
            </span>
          )}
        </div>
        <span className="absolute right-2 top-2 rounded-lg bg-slate-950/70 px-2 py-0.5 text-[11px] font-semibold tracking-wide text-white">
          {item.fanhao}
        </span>
      </div>

      <div className="flex flex-1 flex-col gap-2 p-3.5">
        <div className={blurClass}>
          <Link
            to={`/search?q=${encodeURIComponent(item.fanhao)}`}
            className="line-clamp-2 text-sm font-semibold leading-snug text-slate-900 hover:text-indigo-600 dark:text-slate-100 dark:hover:text-indigo-300"
            title={item.title}
          >
            {item.title}
          </Link>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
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
            <span className="inline-flex items-center gap-1">
              <Tag size={11} />
              {item.series_prefix}
            </span>
          )}
          <button
            type="button"
            className="ml-auto inline-flex items-center gap-0.5 rounded-lg px-1.5 py-0.5 text-[11px] font-semibold text-indigo-600 transition hover:bg-indigo-50 dark:text-indigo-300 dark:hover:bg-indigo-500/10"
            onClick={() => setDetailOpen(true)}
          >
            详情
            <ChevronRight size={12} />
          </button>
        </div>

        {showReasons && item.explain.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {item.explain.slice(0, 5).map((reason, index) => {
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
            {tags.slice(0, 8).map((tag) => (
              <Link
                key={`${tag.type}:${tag.value}`}
                to={`/search?${new URLSearchParams({
                  tag_type: tag.type,
                  tag_value: tag.value,
                }).toString()}`}
                className="badge bg-slate-100 text-slate-600 transition hover:bg-indigo-100 hover:text-indigo-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-indigo-500/20 dark:hover:text-indigo-200"
              >
                {tag.value}
              </Link>
            ))}
            {tags.length > 8 && (
              <span className="badge bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                +{tags.length - 8}
              </span>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-semibold transition ${
              isStrong
                ? "border-amber-400 bg-amber-400/20 text-amber-700 dark:text-amber-300"
                : "border-slate-200 text-slate-500 hover:border-amber-400 hover:text-amber-600 dark:border-slate-700 dark:text-slate-400"
            }`}
            disabled={rate.isPending}
            onClick={() => void handleStrong()}
            title={isStrong ? "取消神作/强推" : "标记为神作/强推 ⭐"}
          >
            <Star size={12} fill={isStrong ? "currentColor" : "none"} />
            {isStrong ? "神作" : "强推"}
          </button>
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-500 transition hover:border-indigo-400 hover:text-indigo-600 dark:border-slate-700 dark:text-slate-400"
            onClick={() => setCollectionOpen(true)}
            title="加入收藏夹"
          >
            <Bookmark size={12} />
            收藏
          </button>
          {firstStar && (
            <button
              type="button"
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-500 transition hover:border-sky-400 hover:text-sky-600 dark:border-slate-700 dark:text-slate-400"
              disabled={createSubscription.isPending}
              onClick={() => void handleFollow("star", firstStar)}
              title={`关注演员 ${firstStar}`}
            >
              <UserPlus size={12} />
              关注演员
            </button>
          )}
          {series && (
            <button
              type="button"
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-500 transition hover:border-violet-400 hover:text-violet-600 dark:border-slate-700 dark:text-slate-400"
              disabled={createSubscription.isPending}
              onClick={() => void handleFollow("series_prefix", series)}
              title={`关注系列 ${series}`}
            >
              <Rss size={12} />
              关注系列
            </button>
          )}
        </div>

        {actions && <div className="mt-2">{actions}</div>}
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
          <p className="text-sm text-slate-500">暂无收藏夹，请先到收藏夹页面创建。</p>
        ) : (
          <div className="space-y-2">
            {collections.data?.map((collection) => (
              <button
                key={collection.id}
                type="button"
                className="flex w-full items-center justify-between gap-2 rounded-xl border border-slate-200 px-3 py-2 text-left text-sm transition hover:border-indigo-300 hover:bg-indigo-50/60 dark:border-slate-700 dark:hover:border-indigo-500/50 dark:hover:bg-indigo-500/10"
                disabled={addToCollection.isPending}
                onClick={() => void handleAddToCollection(collection)}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <Bookmark size={15} className="shrink-0 text-indigo-500" />
                  <span className="truncate font-medium text-slate-700 dark:text-slate-200">
                    {collection.name}
                  </span>
                  {collection.is_system && (
                    <span className="badge bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                      系统
                    </span>
                  )}
                </span>
                <span className="shrink-0 text-xs text-slate-400">
                  {collection.item_count} 部
                </span>
              </button>
            ))}
          </div>
        )}
      </Modal>

      <Modal open={preview} onClose={() => setPreview(false)} title={item.fanhao} wide>
        {coverFailed ? (
          <div className="flex aspect-video items-center justify-center rounded-xl bg-slate-900 text-slate-500">
            封面不可用
          </div>
        ) : (
          <img
            src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
            alt={item.fanhao}
            className="max-h-[75vh] w-full rounded-xl object-contain"
          />
        )}
        <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">{item.title}</p>
      </Modal>

      <ItemDetailDrawer
        itemId={item.id}
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
      />
    </article>
  );
}
