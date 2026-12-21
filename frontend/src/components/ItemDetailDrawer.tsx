import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Bookmark,
  CalendarDays,
  ChevronRight,
  Clock3,
  Copy,
  Film,
  Images,
  Loader2,
  Magnet,
  Rss,
  Save,
  ShieldCheck,
  Sparkles,
  Star,
  Tag,
  ThumbsDown,
  ThumbsUp,
  UserPlus,
  X,
} from "lucide-react";

import {
  useAddToCollection,
  useCollections,
  useCreateSubscription,
  useItemDetail,
  useRateItem,
  useRemoveFromCollection,
  useSaveItemNote,
  useSimilarItems,
} from "../api/hooks";
import type {
  CollectionRead,
  ExplainReason,
  SimilarItem,
  SimilarityMode,
} from "../api/types";
import { usePrivacy } from "../hooks/usePrivacyMode";
import { errorMessage, formatDate, formatDateTime, formatPercent, splitReason } from "../lib/utils";
import { useToast } from "./Toast";
import { Modal, Spinner } from "./ui";

const SIMILAR_MODES: Array<{ value: SimilarityMode; label: string }> = [
  { value: "tags", label: "标签" },
  { value: "visual", label: "画风" },
  { value: "hybrid", label: "混合" },
];

function metaValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function weightTone(reason: ExplainReason): string {
  return reason.weight >= 0
    ? "bg-emerald-500/70 dark:bg-emerald-400/70"
    : "bg-rose-500/70 dark:bg-rose-400/70";
}

export function ItemDetailDrawer({
  itemId,
  open,
  onClose,
}: {
  itemId: number | null;
  open: boolean;
  onClose: () => void;
}) {
  const [currentId, setCurrentId] = useState<number | null>(itemId);
  const [history, setHistory] = useState<number[]>([]);
  const [lightbox, setLightbox] = useState<string | null>(null);
  const [similarMode, setSimilarMode] = useState<SimilarityMode>("tags");
  const [noteText, setNoteText] = useState("");
  const [customTagsText, setCustomTagsText] = useState("");
  const panelRef = useRef<HTMLDivElement>(null);
  const { privacy } = usePrivacy();
  const toast = useToast();
  const rate = useRateItem();
  const saveNote = useSaveItemNote();
  const collections = useCollections(open);
  const addToCollection = useAddToCollection();
  const removeFromCollection = useRemoveFromCollection();
  const createSubscription = useCreateSubscription();

  const detail = useItemDetail(currentId, open);
  const similar = useSimilarItems(currentId, similarMode, open);
  const item = detail.data;
  const blurClass = privacy ? "privacy-blur" : "";

  useEffect(() => {
    if (!open) return;
    setCurrentId(itemId);
    setHistory([]);
    setLightbox(null);
    setSimilarMode("tags");
  }, [open, itemId]);

  useEffect(() => {
    if (!item) return;
    setNoteText(item.note ?? "");
    setCustomTagsText((item.custom_tags ?? []).join(", "));
  }, [item?.id, item?.note, item?.custom_tags]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (!open || event.key !== "Escape") return;
      if (lightbox) {
        setLightbox(null);
      } else {
        onClose();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, lightbox, onClose]);

  const maxWeight = useMemo(() => {
    const weights = (item?.explain ?? []).map((reason) => Math.abs(reason.weight));
    return weights.length ? Math.max(...weights) : 1;
  }, [item?.explain]);

  const navigateTo = (nextId: number) => {
    if (nextId === currentId) return;
    setHistory((current) => [...current, currentId ?? nextId]);
    setCurrentId(nextId);
    panelRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  };

  const goBack = () => {
    const previous = history[history.length - 1];
    if (!previous) return;
    setHistory((current) => current.slice(0, -1));
    setCurrentId(previous);
    panelRef.current?.scrollTo({ top: 0, behavior: "smooth" });
  };

  const copyMagnet = async (uri: string) => {
    try {
      await navigator.clipboard.writeText(uri);
      toast("磁力链接已复制", { tone: "success" });
    } catch {
      toast("复制失败，请手动选择链接", { tone: "error" });
    }
  };

  const copyFanhao = async (fanhao: string) => {
    try {
      await navigator.clipboard.writeText(fanhao);
      toast(`番号 ${fanhao} 已复制`, { tone: "success" });
    } catch {
      toast("复制失败", { tone: "error" });
    }
  };

  const scorePercent =
    item?.score === null || item?.score === undefined ? null : Math.round(item.score * 100);
  const userRate = item?.rate && item.rate.rate_type === 1 ? item.rate : null;
  const isStrong =
    (userRate?.rate_value === 1 && (userRate.strength ?? 1) >= 2) ||
    (item?.strength ?? 1) >= 2;
  const firstStar = item?.tags.star?.[0];
  const series = item?.series_prefix ?? undefined;

  const handleRate = async (value: 0 | 1) => {
    if (!item || rate.isPending) return;
    try {
      await rate.mutateAsync({ itemId: item.id, value, strength: 1 });
      toast(value === 1 ? "已标记为喜欢" : "已标记为不喜欢", { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleStrong = async () => {
    if (!item || rate.isPending) return;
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

  const handleSaveNote = async () => {
    if (!item || saveNote.isPending) return;
    const customTags = customTagsText
      .split(/[,，\n]/)
      .map((tag) => tag.trim())
      .filter(Boolean);
    try {
      await saveNote.mutateAsync({
        itemId: item.id,
        note: noteText,
        customTags,
      });
      toast("私有备注已保存", { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const toggleCollection = async (collection: CollectionRead) => {
    if (!item) return;
    const inCollection = (item.collection_ids ?? []).includes(collection.id);
    if (inCollection && removeFromCollection.isPending) return;
    if (!inCollection && addToCollection.isPending) return;
    try {
      if (inCollection) {
        await removeFromCollection.mutateAsync({
          collectionId: collection.id,
          itemId: item.id,
        });
        toast(`已从「${collection.name}」移出`, { tone: "info" });
      } else {
        await addToCollection.mutateAsync({
          collectionId: collection.id,
          itemId: item.id,
        });
        toast(`已加入「${collection.name}」`, { tone: "success" });
      }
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

  const sectionTitle =
    "text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400";
  const boxBorder = "rounded-2xl border border-black/[0.06] dark:border-white/[0.07]";
  const softChip =
    "badge bg-zinc-100 text-zinc-600 dark:bg-white/[0.05] dark:text-zinc-400";

  return (
    <>
      <div
        className={`fixed inset-0 z-[74] bg-black/60 backdrop-blur-sm transition-opacity ${
          open ? "opacity-100" : "pointer-events-none opacity-0"
        }`}
        onClick={onClose}
      />
      <aside
        className={`fixed right-0 top-0 z-[75] flex h-full w-full max-w-2xl flex-col border-l border-black/[0.06] bg-white shadow-2xl transition-transform duration-300 dark:border-white/[0.07] dark:bg-[#0E0E12] ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
        aria-hidden={!open}
      >
        <header className="flex items-center gap-2 border-b border-black/[0.06] px-4 py-3 dark:border-white/[0.07]">
          {history.length > 0 && (
            <button
              type="button"
              className="btn-ghost p-2"
              onClick={goBack}
              title="返回上一部作品"
            >
              <ArrowLeft size={17} />
            </button>
          )}
          <div className="min-w-0 flex-1">
            <p className="truncate font-mono text-sm font-semibold text-zinc-900 dark:text-white">
              {item?.fanhao ?? "作品详情"}
            </p>
            <p className="truncate text-[11px] text-zinc-500 dark:text-zinc-400">
              {item?.title ?? "加载中…"}
            </p>
          </div>
          <button type="button" className="btn-ghost p-2" onClick={onClose} title="关闭">
            <X size={18} />
          </button>
        </header>

        <div ref={panelRef} className="flex-1 overflow-y-auto p-4">
          {detail.isLoading ? (
            <Spinner label="正在加载作品详情…" />
          ) : detail.isError ? (
            <div className="rounded-xl border border-rose-300/60 bg-rose-50 p-4 text-sm text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
              {errorMessage(detail.error)}
            </div>
          ) : item ? (
            <div className="space-y-5">
              <div className="relative -mx-4 -mt-4 overflow-hidden px-4 pb-4 pt-5">
                <div className="pointer-events-none absolute inset-0 overflow-hidden opacity-40">
                  <img
                    src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
                    alt=""
                    aria-hidden="true"
                    className="h-full w-full scale-110 object-cover blur-2xl saturate-150"
                  />
                  <div className="absolute inset-0 bg-gradient-to-b from-[#09090B]/30 via-[#0E0E12]/70 to-[#0E0E12] dark:from-[#09090B]/30 dark:via-[#0E0E12]/70 dark:to-[#0E0E12]" />
                </div>

                <div className="relative grid gap-4 sm:grid-cols-[220px_1fr]">
                  <button
                    type="button"
                    className="overflow-hidden rounded-xl bg-zinc-100 ring-1 ring-black/5 dark:bg-zinc-800 dark:ring-white/10"
                    onClick={() => setLightbox(`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`)}
                    title="查看大图"
                  >
                    <img
                      src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
                      alt={item.fanhao}
                      className={`aspect-[4/3] w-full object-cover ${blurClass}`}
                    />
                  </button>

                  <div className="min-w-0 space-y-2.5">
                    <div className={blurClass}>
                      <h2 className="text-base font-bold leading-snug text-zinc-900 dark:text-white">
                        {item.title}
                      </h2>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        className="badge bg-zinc-100 font-mono text-zinc-600 hover:bg-zinc-200 dark:bg-white/[0.06] dark:text-zinc-300 dark:hover:bg-white/[0.1]"
                        onClick={() => void copyFanhao(item.fanhao)}
                      >
                        {item.fanhao}
                        <Copy size={11} />
                      </button>
                      {scorePercent !== null && (
                        <span
                          className={`badge ${
                            scorePercent >= 50
                              ? "bg-emerald-500/15 text-emerald-600 dark:bg-emerald-400/10 dark:text-emerald-300"
                              : "bg-rose-500/15 text-rose-600 dark:bg-rose-400/10 dark:text-rose-300"
                          }`}
                        >
                          <Sparkles size={11} />
                          匹配度 {scorePercent}%
                        </span>
                      )}
                      {item.whitelisted && (
                        <span className="badge bg-emerald-500/10 text-emerald-600 dark:bg-emerald-400/10 dark:text-emerald-300">
                          <ShieldCheck size={11} />
                          白名单
                        </span>
                      )}
                    </div>

                    <div className="grid gap-1.5 text-xs text-zinc-600 dark:text-zinc-300">
                      <span className="inline-flex items-center gap-1.5">
                        <CalendarDays size={13} className="text-zinc-400 dark:text-zinc-500" />
                        发行 {formatDate(item.release_date)}
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <Clock3 size={13} className="text-zinc-400 dark:text-zinc-500" />
                        {item.length_minutes ? `${item.length_minutes} 分钟` : "片长未知"}
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <Tag size={13} className="text-zinc-400 dark:text-zinc-500" />
                        系列 {item.series_prefix ?? "—"}
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <Film size={13} className="text-zinc-400 dark:text-zinc-500" />
                        来源 {item.source_site} · 入库 {formatDateTime(item.add_date)}
                      </span>
                    </div>
                  </div>
                </div>
              </div>

              {Object.keys(item.tags).length > 0 && (
                <section>
                  <h3 className={`mb-2 ${sectionTitle}`}>标签</h3>
                  <div className={`flex flex-wrap gap-1 ${blurClass}`}>
                    {Object.entries(item.tags).flatMap(([type, values]) =>
                      values.map((value) => (
                        <span key={`${type}:${value}`} className={softChip}>
                          <span className="opacity-50">{type}</span>
                          {value}
                        </span>
                      )),
                    )}
                  </div>
                </section>
              )}

              <section className={`space-y-3 ${boxBorder} bg-zinc-50/60 p-3 dark:bg-white/[0.02]`}>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    className={`btn-secondary py-1.5 text-xs ${
                      userRate?.rate_value === 1 ? "ring-2 ring-emerald-400/60" : ""
                    }`}
                    disabled={rate.isPending}
                    onClick={() => void handleRate(1)}
                  >
                    <ThumbsUp size={13} />
                    喜欢
                  </button>
                  <button
                    type="button"
                    className="btn-danger py-1.5 text-xs"
                    disabled={rate.isPending}
                    onClick={() => void handleRate(0)}
                  >
                    <ThumbsDown size={13} />
                    不喜欢
                  </button>
                  <button
                    type="button"
                    className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                      isStrong
                        ? "border-amber-400/60 bg-amber-500/15 text-amber-600 dark:text-amber-300"
                        : "border-black/[0.08] text-zinc-600 hover:border-amber-400/50 hover:text-amber-600 dark:border-white/[0.1] dark:text-zinc-300 dark:hover:text-amber-400"
                    }`}
                    disabled={rate.isPending}
                    onClick={() => void handleStrong()}
                  >
                    <Star size={13} fill={isStrong ? "currentColor" : "none"} />
                    {isStrong ? "已标记神作/强推" : "神作 / 强推 ⭐"}
                  </button>
                  {firstStar && (
                    <button
                      type="button"
                      className="btn-ghost py-1.5 text-xs"
                      disabled={createSubscription.isPending}
                      onClick={() => void handleFollow("star", firstStar)}
                    >
                      <UserPlus size={13} />
                      关注 {firstStar}
                    </button>
                  )}
                  {series && (
                    <button
                      type="button"
                      className="btn-ghost py-1.5 text-xs"
                      disabled={createSubscription.isPending}
                      onClick={() => void handleFollow("series_prefix", series)}
                    >
                      <Rss size={13} />
                      关注 {series}
                    </button>
                  )}
                </div>

                <div>
                  <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-zinc-500 dark:text-zinc-400">
                    <Bookmark size={12} />
                    收藏夹
                  </p>
                  {collections.isLoading ? (
                    <p className="text-[11px] text-zinc-400">加载收藏夹…</p>
                  ) : (collections.data?.length ?? 0) === 0 ? (
                    <p className="text-[11px] text-zinc-400">暂无收藏夹</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {collections.data?.map((collection) => {
                        const active = (item.collection_ids ?? []).includes(
                          collection.id,
                        );
                        return (
                          <button
                            key={collection.id}
                            type="button"
                            className={`badge border px-2.5 py-1 transition ${
                              active
                                ? "border-amber-400/60 bg-amber-500/15 text-amber-600 dark:text-amber-300"
                                : "border-black/[0.08] text-zinc-500 hover:border-amber-400/40 hover:text-amber-600 dark:border-white/[0.1] dark:text-zinc-400 dark:hover:text-amber-400"
                            }`}
                            onClick={() => void toggleCollection(collection)}
                          >
                            <Bookmark size={11} />
                            {collection.name}
                            {active ? " ✓" : ""}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </section>

              <section className={`space-y-2 ${boxBorder} p-3`}>
                <h3 className={sectionTitle}>私有备注与私有标签</h3>
                <textarea
                  className="input min-h-[72px] text-xs"
                  placeholder="记录只保存在本地的私人备注…"
                  value={noteText}
                  onChange={(event) => setNoteText(event.target.value)}
                />
                <input
                  className="input text-xs"
                  placeholder="私有标签，用逗号分隔，例如：收藏神作, 画质好"
                  value={customTagsText}
                  onChange={(event) => setCustomTagsText(event.target.value)}
                />
                <div className="flex items-center justify-between gap-2">
                  <div className="flex flex-wrap gap-1">
                    {(item.custom_tags ?? []).map((tag) => (
                      <span
                        key={tag}
                        className="badge bg-amber-500/10 text-amber-600 dark:text-amber-300"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                  <button
                    type="button"
                    className="btn-primary shrink-0 py-1.5 text-xs"
                    disabled={saveNote.isPending}
                    onClick={() => void handleSaveNote()}
                  >
                    {saveNote.isPending ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <Save size={13} />
                    )}
                    保存备注
                  </button>
                </div>
              </section>

              {item.explain.length > 0 && (
                <section>
                  <h3 className={`mb-2 ${sectionTitle}`}>推荐解释</h3>
                  <div className="space-y-1.5">
                    {item.explain.slice(0, 10).map((reason, index) => {
                      const width = Math.max(
                        4,
                        Math.round((Math.abs(reason.weight) / maxWeight) * 100),
                      );
                      return (
                        <div
                          key={`${reason.feature}-${index}`}
                          className="rounded-lg bg-zinc-50 px-2.5 py-1.5 dark:bg-white/[0.03]"
                        >
                          <div className="flex items-center justify-between gap-3 text-[11px]">
                            <span className="truncate text-zinc-600 dark:text-zinc-300">
                              {splitReason(reason).text}
                            </span>
                            <span className="shrink-0 font-mono text-zinc-500 dark:text-zinc-400">
                              {reason.weight >= 0 ? "+" : ""}
                              {reason.weight.toFixed(2)}
                            </span>
                          </div>
                          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-zinc-200 dark:bg-white/[0.07]">
                            <div
                              className={`h-full rounded-full ${weightTone(reason)}`}
                              style={{ width: `${width}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}

              <section>
                <h3 className={`mb-2 flex items-center gap-1.5 ${sectionTitle}`}>
                  <Magnet size={13} />
                  磁力链接 · {item.magnets.length}
                </h3>
                {item.magnets.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-black/[0.08] px-3 py-4 text-xs text-zinc-400 dark:border-white/[0.1]">
                    暂无磁力链接
                  </p>
                ) : (
                  <div className="space-y-1.5">
                    {item.magnets.map((magnet) => (
                      <div key={magnet.id} className={`${boxBorder} p-2.5`}>
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate text-xs font-medium text-zinc-700 dark:text-zinc-200">
                              {magnet.name}
                            </p>
                            <div className="mt-1 flex flex-wrap items-center gap-1">
                              {magnet.is_hd && (
                                <span className="badge bg-amber-500/10 text-amber-600 dark:text-amber-300">
                                  HD
                                </span>
                              )}
                              {magnet.has_subtitle && (
                                <span className="badge bg-emerald-500/10 text-emerald-600 dark:text-emerald-300">
                                  字幕
                                </span>
                              )}
                              {magnet.size_text && (
                                <span className={softChip}>{magnet.size_text}</span>
                              )}
                            </div>
                          </div>
                          <button
                            type="button"
                            className="btn-ghost shrink-0 px-2 py-1 text-xs"
                            onClick={() => void copyMagnet(magnet.magnet_uri)}
                            title="复制磁力链接"
                          >
                            <Copy size={13} />
                            复制
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section>
                <h3 className={`mb-2 flex items-center gap-1.5 ${sectionTitle}`}>
                  <Images size={13} />
                  样品图 · {item.sample_images.length}
                </h3>
                {item.sample_images.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-black/[0.08] px-3 py-4 text-xs text-zinc-400 dark:border-white/[0.1]">
                    暂无样品图
                  </p>
                ) : (
                  <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
                    {item.sample_images.map((_url, index) => {
                      const sampleSrc = `/api/v1/media/sample/${encodeURIComponent(item.fanhao)}/${index}`;
                      return (
                        <button
                          key={`${item.fanhao}-${index}`}
                          type="button"
                          className="overflow-hidden rounded-lg bg-zinc-100 ring-1 ring-black/5 dark:bg-zinc-800 dark:ring-white/10"
                          onClick={() => setLightbox(sampleSrc)}
                          title="查看大图"
                        >
                          <img
                            src={sampleSrc}
                            alt={`样品图 ${index + 1}`}
                            loading="lazy"
                            className={`aspect-video w-full object-cover ${blurClass}`}
                          />
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>

              {Object.keys(item.meta).length > 0 && (
                <section>
                  <h3 className={`mb-2 ${sectionTitle}`}>附加信息</h3>
                  <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-[11px] sm:grid-cols-2">
                    {Object.entries(item.meta)
                      .slice(0, 16)
                      .map(([key, value]) => (
                        <div
                          key={key}
                          className="flex items-start justify-between gap-2 border-b border-black/[0.05] py-1 dark:border-white/[0.06]"
                        >
                          <dt className="shrink-0 text-zinc-400">{key}</dt>
                          <dd className="truncate text-right text-zinc-600 dark:text-zinc-300">
                            {metaValue(value)}
                          </dd>
                        </div>
                      ))}
                  </dl>
                </section>
              )}

              <section>
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <h3 className={`flex items-center gap-1.5 ${sectionTitle}`}>
                    <Sparkles size={13} />
                    相似作品
                  </h3>
                  <div className="flex rounded-xl bg-zinc-100 p-1 dark:bg-white/[0.05]">
                    {SIMILAR_MODES.map((option) => (
                      <button
                        key={option.value}
                        type="button"
                        className={`rounded-lg px-2 py-1 text-[11px] font-medium transition ${
                          similarMode === option.value
                            ? "bg-white text-amber-600 shadow-sm dark:bg-white/[0.1] dark:text-amber-400"
                            : "text-zinc-500 dark:text-zinc-400"
                        }`}
                        onClick={() => setSimilarMode(option.value)}
                      >
                        {option.label}
                      </button>
                    ))}
                  </div>
                </div>
                {similar.isLoading ? (
                  <p className="text-xs text-zinc-400">正在计算相似度…</p>
                ) : similar.isError ? (
                  <p className="text-xs text-rose-500">{errorMessage(similar.error)}</p>
                ) : (similar.data?.items.length ?? 0) === 0 ? (
                  <p className="text-xs text-zinc-400">暂无相似作品</p>
                ) : (
                  <div className="space-y-1.5">
                    {similar.data?.items.map((candidate: SimilarItem) => (
                      <button
                        key={candidate.id}
                        type="button"
                        className="flex w-full items-center gap-2.5 rounded-xl border border-black/[0.06] p-2 text-left transition hover:border-amber-500/40 hover:bg-amber-500/[0.05] dark:border-white/[0.07]"
                        onClick={() => navigateTo(candidate.id)}
                      >
                        <img
                          src={`/api/v1/media/cover/${encodeURIComponent(candidate.fanhao)}`}
                          alt={candidate.fanhao}
                          loading="lazy"
                          className={`h-12 w-16 shrink-0 rounded-lg object-cover ${blurClass}`}
                        />
                        <div className="min-w-0 flex-1">
                          <p className="truncate font-mono text-xs font-semibold text-zinc-700 dark:text-zinc-200">
                            {candidate.fanhao}
                          </p>
                          <p className="truncate text-[11px] text-zinc-500 dark:text-zinc-400">
                            {candidate.title}
                          </p>
                        </div>
                        <span className="badge shrink-0 bg-amber-500/10 text-amber-600 dark:text-amber-300">
                          {formatPercent(candidate.similarity, 0)}
                        </span>
                        <ChevronRight size={14} className="shrink-0 text-zinc-400" />
                      </button>
                    ))}
                  </div>
                )}
              </section>
            </div>
          ) : null}
        </div>
      </aside>

      <Modal open={lightbox !== null} onClose={() => setLightbox(null)} title={item?.fanhao} wide>
        {lightbox && (
          <img
            src={lightbox}
            alt={item?.fanhao ?? "预览图"}
            className="max-h-[75vh] w-full rounded-xl object-contain"
          />
        )}
      </Modal>
    </>
  );
}
