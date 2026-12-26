import { useState, type ChangeEvent } from "react";
import {
  Copy,
  Database,
  FileVideo2,
  FolderSearch,
  HardDrive,
  Import,
  Loader2,
  Play,
  Plus,
  RefreshCw,
} from "lucide-react";

import {
  useImportDb,
  useImportFanhaos,
  useLocalItems,
  usePlayLocal,
  useScanLocal,
} from "../api/hooks";
import type { ImportFanhaosResponse } from "../api/types";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  PageHeader,
  Pagination,
  SectionCard,
  Spinner,
} from "../components/ui";
import { usePrivacy } from "../hooks/usePrivacyMode";
import { errorMessage, formatBytes, formatDateTime } from "../lib/utils";

export function LocalPage() {
  const [page, setPage] = useState(1);
  const [rootPath, setRootPath] = useState("");
  const [extensions, setExtensions] = useState(".mp4,.mkv,.avi,.wmv,.mov,.ts");
  const [importText, setImportText] = useState("");
  const [tagLike, setTagLike] = useState(true);
  const [lastImport, setLastImport] = useState<ImportFanhaosResponse | null>(null);
  const toast = useToast();
  const { privacy } = usePrivacy();

  const query = useLocalItems(page);
  const scan = useScanLocal();
  const importFanhaos = useImportFanhaos();
  const importDb = useImportDb();
  const play = usePlayLocal();
  const blurClass = privacy ? "privacy-blur" : "";

  const copyPath = async (path: string | null | undefined) => {
    if (!path) {
      toast("该条目没有可用的本地路径", { tone: "info" });
      return;
    }
    try {
      await navigator.clipboard.writeText(path);
      toast("路径已复制到剪贴板", { tone: "success" });
    } catch {
      toast("复制失败，请手动选择路径", { tone: "error" });
    }
  };

  const handleScan = async () => {
    if (!rootPath.trim()) {
      toast("请填写要扫描的目录", { tone: "info" });
      return;
    }
    const list = extensions
      .split(",")
      .map((value) => value.trim())
      .filter(Boolean);
    try {
      const job = await scan.mutateAsync({
        rootPath: rootPath.trim(),
        extensions: list.length ? list : undefined,
      });
      toast(`目录扫描任务已提交：#${job.job_id}`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleImportFanhaos = async () => {
    if (!importText.trim()) {
      toast("请粘贴至少一行番号", { tone: "info" });
      return;
    }
    try {
      const result = await importFanhaos.mutateAsync({ text: importText, tagLike });
      setLastImport(result);
      toast(`已导入 ${result.imported} 条，本地记录 ${result.local_items_created} 条新建`, {
        tone: "success",
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleDbFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      const job = await importDb.mutateAsync(file);
      toast(`旧版数据库迁移任务已提交：#${job.job_id}`, { tone: "success" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handlePlay = async (localId: number) => {
    try {
      const result = await play.mutateAsync(localId);
      toast(`已记录播放 #${result.fanhao}，可将本地路径粘贴到播放器打开`, {
        tone: "success",
        action: { label: "复制路径", onClick: () => void copyPath(result.path) },
      });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const data = query.data;

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="本地媒体"
        description="扫描本地目录、导入番号清单或迁移旧版 bus.db，并记录观看历史。"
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

      <div className="mb-5 grid items-stretch gap-4 lg:grid-cols-3">
        <SectionCard
          title="扫描目录"
          description="递归识别视频文件并按番号关联作品。"
          className="flex h-full flex-col"
        >
          <div className="flex flex-1 flex-col gap-3">
            <div>
              <label className="label">根目录</label>
              <input
                className="input font-mono text-xs"
                placeholder="/mnt/videos"
                value={rootPath}
                onChange={(event) => setRootPath(event.target.value)}
              />
            </div>
            <div>
              <label className="label">扩展名（逗号分隔）</label>
              <input
                className="input font-mono text-xs"
                value={extensions}
                onChange={(event) => setExtensions(event.target.value)}
              />
            </div>
            <button
              type="button"
              className="btn-primary mt-auto w-full"
              disabled={scan.isPending}
              onClick={() => void handleScan()}
            >
              {scan.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <FolderSearch size={15} />
              )}
              开始扫描
            </button>
          </div>
        </SectionCard>

        <SectionCard
          title="导入番号清单"
          description="支持 FANHAO 或 FANHAO,路径 每行一条。"
          className="flex h-full flex-col"
        >
          <div className="flex flex-1 flex-col gap-3">
            <textarea
              className="input min-h-[104px] font-mono text-xs"
              placeholder={"ABC-123\nSSIS-001,/mnt/videos/SSIS-001.mp4"}
              value={importText}
              onChange={(event) => setImportText(event.target.value)}
            />
            <label className="flex items-center gap-2 text-xs text-zinc-600 dark:text-zinc-300">
              <input
                type="checkbox"
                className="h-4 w-4 accent-amber-500"
                checked={tagLike}
                onChange={(event) => setTagLike(event.target.checked)}
              />
              将清单中的番号标记为喜欢（作为训练正样本）
            </label>
            <button
              type="button"
              className="btn-primary w-full"
              disabled={importFanhaos.isPending}
              onClick={() => void handleImportFanhaos()}
            >
              {importFanhaos.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Import size={15} />
              )}
              导入清单
            </button>
            {lastImport && (
              <div className="rounded-xl border border-zinc-200 bg-zinc-50 p-3 text-[11px] leading-5 text-zinc-600 dark:border-white/[0.07] dark:bg-[#121216]/60 dark:text-zinc-300">
                <p>
                  导入 {lastImport.imported} · 新建 {lastImport.local_items_created} · 更新{" "}
                  {lastImport.local_items_updated} · 占位 {lastImport.placeholders_created} ·
                  喜欢 {lastImport.liked}
                </p>
                {lastImport.missing_fanhaos.length > 0 && (
                  <p className="mt-1 text-amber-600 dark:text-amber-300">
                    待抓取 {lastImport.missing_fanhaos.length} 条
                    {lastImport.job_id ? `（任务 #${lastImport.job_id}）` : ""}
                  </p>
                )}
                {lastImport.invalid_lines.length > 0 && (
                  <p className="mt-1 text-rose-500">
                    无效行：{lastImport.invalid_lines.slice(0, 5).join("、")}
                    {lastImport.invalid_lines.length > 5 ? "…" : ""}
                  </p>
                )}
              </div>
            )}
          </div>
        </SectionCard>

        <SectionCard
          title="迁移旧版数据库"
          description="上传旧版 bustag 的 bus.db，后台合并观看记录。"
          className="flex h-full flex-col"
        >
          <div className="flex flex-1 flex-col justify-between gap-4">
            <div className="rounded-xl border border-dashed border-zinc-300 p-6 text-center dark:border-white/[0.10]">
              <Database size={26} className="mx-auto text-zinc-400" />
              <p className="mt-2 text-xs text-zinc-500 dark:text-zinc-400">
                选择 .db 文件后自动开始后台迁移
              </p>
              <label className="btn-secondary mt-3 inline-flex cursor-pointer">
                {importDb.isPending ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Plus size={15} />
                )}
                选择 bus.db
                <input
                  type="file"
                  accept=".db,.sqlite,.sqlite3"
                  className="hidden"
                  disabled={importDb.isPending}
                  onChange={(event) => void handleDbFile(event)}
                />
              </label>
            </div>
            <p className="text-[11px] leading-5 text-zinc-500 dark:text-zinc-400">
              迁移过程不会覆盖现有作品的主数据，仅补充本地路径与观看次数，可在任务中心查看进度。
            </p>
          </div>
        </SectionCard>
      </div>

      <SectionCard
        title="本地媒体列表"
        description="按入库时间倒序，显示观看次数与最近观看时间。"
      >
        {query.isLoading ? (
          <Spinner label="正在加载本地媒体…" />
        ) : query.isError ? (
          <EmptyState
            title="本地媒体加载失败"
            description={errorMessage(query.error)}
            action={
              <button type="button" className="btn-primary" onClick={() => void query.refetch()}>
                重试
              </button>
            }
          />
        ) : (data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={HardDrive}
            title="还没有本地媒体记录"
            description="扫描目录或导入番号清单后，这里会显示关联的作品。"
          />
        ) : (
          <>
            <div className="divide-y divide-zinc-100 dark:divide-white/[0.07]">
              {data?.items.map((local) => {
                const item = local.item;
                return (
                  <div
                    key={local.id}
                    className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center"
                  >
                    <div className="h-16 w-24 shrink-0 overflow-hidden rounded-lg bg-zinc-100 dark:bg-[#1A1A20]">
                      {item ? (
                        <img
                          src={`/api/v1/media/cover/${encodeURIComponent(item.fanhao)}`}
                          alt={item.fanhao}
                          loading="lazy"
                          className={`h-full w-full object-cover ${blurClass}`}
                        />
                      ) : (
                        <div className="flex h-full items-center justify-center text-zinc-400">
                          <FileVideo2 size={20} />
                        </div>
                      )}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-md bg-zinc-900 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-white dark:bg-zinc-700">
                          {item?.fanhao ?? "未知番号"}
                        </span>
                        <span className={`truncate text-sm font-medium text-zinc-800 dark:text-zinc-100 ${blurClass}`}>
                          {item?.title ?? "（无标题）"}
                        </span>
                      </div>
                      <p
                        className={`mt-1 truncate font-mono text-[11px] text-zinc-500 dark:text-zinc-400 ${blurClass}`}
                        title={local.path ?? ""}
                      >
                        {local.path ?? "无路径"}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-3 text-[11px] text-zinc-500 dark:text-zinc-400">
                        <span>{formatBytes(local.size)}</span>
                        <span>观看 {local.view_times} 次</span>
                        <span>最近：{formatDateTime(local.last_view_date)}</span>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5">
                      <button
                        type="button"
                        className="btn-primary px-2.5 py-1.5 text-xs"
                        disabled={play.isPending}
                        onClick={() => void handlePlay(local.id)}
                      >
                        <Play size={13} />
                        播放
                      </button>
                      <button
                        type="button"
                        className="btn-ghost px-2.5 py-1.5 text-xs"
                        onClick={() => void copyPath(local.path)}
                      >
                        <Copy size={13} />
                        复制路径
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
            <Pagination
              page={data?.page ?? page}
              pages={data?.pages ?? 1}
              total={data?.total ?? 0}
              onPage={setPage}
            />
          </>
        )}
      </SectionCard>
    </div>
  );
}
