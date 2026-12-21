import { useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Loader2,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Wand2,
} from "lucide-react";

import { useApplyOnboarding, useOnboardingStatus } from "../api/hooks";
import type { TagAggregate } from "../api/types";
import { errorMessage } from "../lib/utils";
import { useToast } from "./Toast";

function toggleValue(set: Set<string>, value: string): Set<string> {
  const next = new Set(set);
  if (next.has(value)) {
    next.delete(value);
  } else {
    next.add(value);
  }
  return next;
}

function ChipGroup({
  items,
  selected,
  tone,
  onToggle,
  emptyText,
}: {
  items: TagAggregate[];
  selected: Set<string>;
  tone: "amber" | "emerald" | "rose";
  onToggle: (value: string) => void;
  emptyText: string;
}) {
  const activeClasses = {
    amber: "border-amber-500 bg-amber-500 text-zinc-950 shadow-sm",
    emerald:
      "border-emerald-500/60 bg-emerald-500/15 text-emerald-700 shadow-sm dark:text-emerald-300",
    rose: "border-rose-500/60 bg-rose-500/15 text-rose-700 shadow-sm dark:text-rose-300",
  }[tone];

  if (items.length === 0) {
    return <p className="text-xs text-zinc-400 dark:text-zinc-500">{emptyText}</p>;
  }

  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((item) => {
        const active = selected.has(item.value);
        return (
          <button
            key={`${item.type}:${item.value}`}
            type="button"
            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition ${
              active
                ? activeClasses
                : "border-zinc-200 bg-white text-zinc-600 hover:border-zinc-300 dark:border-white/[0.10] dark:bg-[#121216] dark:text-zinc-300"
            }`}
            onClick={() => onToggle(item.value)}
          >
            {item.value}
            <span className="text-[10px] opacity-60">{item.count}</span>
          </button>
        );
      })}
    </div>
  );
}

export function OnboardingWizard({
  onApplied,
}: {
  onApplied?: () => void | Promise<void>;
}) {
  const statusQuery = useOnboardingStatus();
  const apply = useApplyOnboarding();
  const toast = useToast();
  const [collapsed, setCollapsed] = useState(false);
  const [likedStars, setLikedStars] = useState<Set<string>>(new Set());
  const [likedGenres, setLikedGenres] = useState<Set<string>>(new Set());
  const [dislikedGenres, setDislikedGenres] = useState<Set<string>>(new Set());

  const status = statusQuery.data;
  if (statusQuery.isLoading || statusQuery.isError || !status?.needs_onboarding) {
    return null;
  }

  const totalSelected = likedStars.size + likedGenres.size + dislikedGenres.size;

  const handleApply = async () => {
    if (totalSelected === 0) {
      toast("请至少选择一位演员或一个题材", { tone: "info" });
      return;
    }
    try {
      const result = await apply.mutateAsync({
        liked_stars: [...likedStars],
        liked_genres: [...likedGenres],
        disliked_genres: [...dislikedGenres],
        seed_recommendations: true,
      });
      toast(
        `引导完成：新增 ${result.rules_created} 条规则，生成 ${result.seeded_recommendations} 条推荐`,
        { tone: "success" },
      );
      setLikedStars(new Set());
      setLikedGenres(new Set());
      setDislikedGenres(new Set());
      await onApplied?.();
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  return (
    <section className="mb-5 overflow-hidden rounded-2xl border border-amber-200/70 bg-gradient-to-br from-amber-50 via-white to-amber-50 shadow-sm dark:border-amber-500/25 dark:from-amber-500/[0.08] dark:via-[#121216] dark:to-[#121216]">
      <button
        type="button"
        className="flex w-full items-center gap-3 px-4 py-3.5 text-left"
        onClick={() => setCollapsed((value) => !value)}
      >
        <span className="rounded-xl bg-gradient-to-br from-amber-400 to-amber-600 p-2 text-zinc-950 shadow">
          <Sparkles size={16} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-zinc-900 dark:text-white">
            快速上手引导 · 告诉我们你的偏好
          </p>
          <p className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">
            已标注 {status.user_rated_count} / {status.min_train_samples} 条样本
            {status.has_active_model ? " · 已激活模型" : " · 先选定偏好即可生成首批推荐"}
          </p>
        </div>
        <span className="btn-ghost px-2 py-1.5 text-xs">
          {collapsed ? <ChevronDown size={15} /> : <ChevronUp size={15} />}
          {collapsed ? "展开" : "收起"}
        </span>
      </button>

      {!collapsed && (
        <div className="space-y-4 border-t border-amber-200/60 px-4 py-4 dark:border-amber-500/20">
          <div>
            <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
              <ThumbsUp size={13} className="text-emerald-500" />
              喜欢的演员（白名单）
            </p>
            <ChipGroup
              items={status.top_stars}
              selected={likedStars}
              tone="amber"
              onToggle={(value) => setLikedStars((set) => toggleValue(set, value))}
              emptyText="暂无演员标签，完成首次抓取后会出现在这里"
            />
          </div>

          <div>
            <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
              <ThumbsUp size={13} className="text-emerald-500" />
              喜欢的题材（白名单）
            </p>
            <ChipGroup
              items={status.top_genres}
              selected={likedGenres}
              tone="emerald"
              onToggle={(value) => setLikedGenres((set) => toggleValue(set, value))}
              emptyText="暂无可选题材"
            />
          </div>

          <div>
            <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
              <ThumbsDown size={13} className="text-rose-500" />
              不喜欢的题材（黑名单）
            </p>
            <ChipGroup
              items={status.top_genres}
              selected={dislikedGenres}
              tone="rose"
              onToggle={(value) => setDislikedGenres((set) => toggleValue(set, value))}
              emptyText="暂无可选题材"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs text-zinc-500 dark:text-zinc-400">
              已选择 {totalSelected} 项 · 应用后立即生成规则与首批推荐
            </span>
            <button
              type="button"
              className="btn-primary"
              disabled={apply.isPending || totalSelected === 0}
              onClick={() => void handleApply()}
            >
              {apply.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Wand2 size={15} />
              )}
              应用偏好
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
