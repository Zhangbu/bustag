import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  CalendarDays,
  ChevronRight,
  Clock3,
  ImageOff,
  ShieldCheck,
  Tag,
  ThumbsUp,
} from "lucide-react";

import type { ItemRead } from "../api/types";
import { usePrivacy } from "../hooks/usePrivacyMode";
import { formatDate, reasonTone, splitReason } from "../lib/utils";
import { ItemDetailDrawer } from "./ItemDetailDrawer";
import { Modal } from "./ui";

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
  const [preview, setPreview] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [coverFailed, setCoverFailed] = useState(false);
  const tags = tagEntries(item);
  const scorePercent =
    item.score === null || item.score === undefined ? null : Math.round(item.score * 100);
  const blurClass = privacy ? "privacy-blur" : "";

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

        {actions && <div className="mt-2">{actions}</div>}
      </div>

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
