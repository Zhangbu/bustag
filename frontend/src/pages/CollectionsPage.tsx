import { useEffect, useState, type FormEvent } from "react";
import {
  Bookmark,
  FolderOpen,
  Loader2,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";

import {
  useCollectionItems,
  useCollections,
  useCreateCollection,
  useDeleteCollection,
  useRemoveFromCollection,
  useUpdateCollection,
} from "../api/hooks";
import type { CollectionRead } from "../api/types";
import { ItemCard } from "../components/ItemCard";
import { useToast } from "../components/Toast";
import {
  EmptyState,
  Modal,
  PageHeader,
  Pagination,
  SectionCard,
  Spinner,
} from "../components/ui";
import { errorMessage } from "../lib/utils";

const COLOR_OPTIONS = [
  { value: "indigo", label: "靛蓝", dot: "bg-indigo-500" },
  { value: "emerald", label: "翠绿", dot: "bg-emerald-500" },
  { value: "amber", label: "琥珀", dot: "bg-amber-500" },
  { value: "rose", label: "玫红", dot: "bg-rose-500" },
  { value: "sky", label: "天蓝", dot: "bg-sky-500" },
  { value: "violet", label: "紫罗兰", dot: "bg-violet-500" },
];

function colorDot(color: string): string {
  return COLOR_OPTIONS.find((option) => option.value === color)?.dot ?? "bg-indigo-500";
}

export function CollectionsPage() {
  const toast = useToast();
  const collections = useCollections();
  const createCollection = useCreateCollection();
  const updateCollection = useUpdateCollection();
  const deleteCollection = useDeleteCollection();
  const removeFromCollection = useRemoveFromCollection();

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<CollectionRead | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [color, setColor] = useState("indigo");

  const collectionList = collections.data ?? [];
  const selected =
    collectionList.find((collection) => collection.id === selectedId) ?? null;

  useEffect(() => {
    if (!collections.data) return;
    if (
      selectedId === null ||
      !collections.data.some((collection) => collection.id === selectedId)
    ) {
      setSelectedId(collections.data[0]?.id ?? null);
      setPage(1);
    }
  }, [collections.data, selectedId]);

  const itemsQuery = useCollectionItems(selectedId, page);

  const openCreate = () => {
    setEditing(null);
    setName("");
    setDescription("");
    setColor("indigo");
    setModalOpen(true);
  };

  const openEdit = (collection: CollectionRead) => {
    setEditing(collection);
    setName(collection.name);
    setDescription(collection.description ?? "");
    setColor(collection.color);
    setModalOpen(true);
  };

  const submitCollection = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      toast("收藏夹名称不能为空", { tone: "error" });
      return;
    }
    try {
      if (editing) {
        await updateCollection.mutateAsync({
          collectionId: editing.id,
          payload: {
            name: trimmed,
            description: description.trim() || null,
            color,
          },
        });
        toast("收藏夹已更新", { tone: "success" });
      } else {
        const created = await createCollection.mutateAsync({
          name: trimmed,
          description: description.trim() || null,
          color,
          icon: "bookmark",
        });
        setSelectedId(created.id);
        setPage(1);
        toast(`已创建收藏夹「${created.name}」`, { tone: "success" });
      }
      setModalOpen(false);
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleDeleteCollection = async (collection: CollectionRead) => {
    if (collection.is_system) return;
    if (!window.confirm(`确定删除收藏夹「${collection.name}」吗？`)) return;
    try {
      await deleteCollection.mutateAsync(collection.id);
      if (selectedId === collection.id) {
        setSelectedId(null);
        setPage(1);
      }
      toast("收藏夹已删除", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  const handleRemoveItem = async (itemId: number) => {
    if (!selected) return;
    try {
      await removeFromCollection.mutateAsync({
        collectionId: selected.id,
        itemId,
      });
      toast("已从收藏夹移出", { tone: "info" });
    } catch (error) {
      toast(errorMessage(error), { tone: "error" });
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="收藏夹与待看清单"
        description="用收藏夹整理作品：内置「待看清单」不可删除，也可以创建自己的主题收藏夹。"
        actions={
          <button type="button" className="btn-primary" onClick={openCreate}>
            <Plus size={15} />
            新建收藏夹
          </button>
        }
      />

      {collections.isLoading ? (
        <Spinner label="正在加载收藏夹…" />
      ) : collections.isError ? (
        <EmptyState
          title="收藏夹加载失败"
          description={errorMessage(collections.error)}
          action={
            <button
              type="button"
              className="btn-primary"
              onClick={() => void collections.refetch()}
            >
              重试
            </button>
          }
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-[280px_1fr]">
          <aside>
            <SectionCard title="我的收藏夹" description={`共 ${collectionList.length} 个`}>
              <div className="space-y-1.5">
                {collectionList.map((collection) => {
                  const active = collection.id === selectedId;
                  return (
                    <div
                      key={collection.id}
                      className={`group flex items-center gap-1 rounded-xl border px-2 py-1.5 transition ${
                        active
                          ? "border-indigo-300 bg-indigo-50 dark:border-indigo-500/40 dark:bg-indigo-500/10"
                          : "border-transparent hover:bg-slate-50 dark:hover:bg-slate-800/60"
                      }`}
                    >
                      <button
                        type="button"
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                        onClick={() => {
                          setSelectedId(collection.id);
                          setPage(1);
                        }}
                      >
                        <Bookmark
                          size={15}
                          className={
                            active
                              ? "text-indigo-600 dark:text-indigo-300"
                              : "text-slate-400"
                          }
                        />
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5">
                            <span className="truncate text-sm font-medium text-slate-800 dark:text-slate-100">
                              {collection.name}
                            </span>
                            {collection.is_system && (
                              <span className="badge bg-slate-200/70 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                                系统
                              </span>
                            )}
                          </span>
                          {collection.description && (
                            <span className="block truncate text-[10px] text-slate-400">
                              {collection.description}
                            </span>
                          )}
                        </span>
                        <span
                          className={`h-2.5 w-2.5 shrink-0 rounded-full ${colorDot(collection.color)}`}
                        />
                        <span className="shrink-0 text-[11px] text-slate-400">
                          {collection.item_count}
                        </span>
                      </button>
                      <button
                        type="button"
                        className="rounded-lg p-1 text-slate-400 transition hover:bg-indigo-500/10 hover:text-indigo-500"
                        title="编辑收藏夹"
                        onClick={() => openEdit(collection)}
                      >
                        <Pencil size={13} />
                      </button>
                      {!collection.is_system && (
                        <button
                          type="button"
                          className="rounded-lg p-1 text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-500"
                          title="删除收藏夹"
                          disabled={deleteCollection.isPending}
                          onClick={() => void handleDeleteCollection(collection)}
                        >
                          <Trash2 size={13} />
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </SectionCard>
          </aside>

          <section className="min-w-0">
            {!selected ? (
              <EmptyState
                icon={FolderOpen}
                title="请选择一个收藏夹"
                description="在左侧选择收藏夹，或新建一个用于整理作品。"
              />
            ) : (
              <>
                <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-900 dark:text-white">
                      <span
                        className={`h-3 w-3 rounded-full ${colorDot(selected.color)}`}
                      />
                      {selected.name}
                      {selected.is_system && (
                        <span className="badge bg-slate-200/70 text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                          系统内置
                        </span>
                      )}
                    </h2>
                    {selected.description && (
                      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                        {selected.description}
                      </p>
                    )}
                  </div>
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    共 {itemsQuery.data?.total ?? selected.item_count} 部作品
                  </span>
                </div>

                {itemsQuery.isLoading ? (
                  <Spinner label="正在加载收藏夹作品…" />
                ) : itemsQuery.isError ? (
                  <EmptyState
                    title="作品加载失败"
                    description={errorMessage(itemsQuery.error)}
                    action={
                      <button
                        type="button"
                        className="btn-primary"
                        onClick={() => void itemsQuery.refetch()}
                      >
                        重试
                      </button>
                    }
                  />
                ) : (itemsQuery.data?.items.length ?? 0) === 0 ? (
                  <EmptyState
                    icon={Bookmark}
                    title="收藏夹还是空的"
                    description="在作品卡片或详情抽屉中点击「收藏」即可加入这里。"
                  />
                ) : (
                  <>
                    <div className="grid gap-4 sm:grid-cols-2 2xl:grid-cols-3">
                      {itemsQuery.data?.items.map((item) => (
                        <ItemCard
                          key={item.id}
                          item={item}
                          actions={
                            <button
                              type="button"
                              className="btn-ghost w-full py-1.5 text-xs text-rose-500 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-500/10"
                              disabled={removeFromCollection.isPending}
                              onClick={() => void handleRemoveItem(item.id)}
                            >
                              <Trash2 size={13} />
                              从收藏夹移出
                            </button>
                          }
                        />
                      ))}
                    </div>
                    <Pagination
                      page={itemsQuery.data?.page ?? page}
                      pages={itemsQuery.data?.pages ?? 1}
                      total={itemsQuery.data?.total ?? 0}
                      onPage={setPage}
                    />
                  </>
                )}
              </>
            )}
          </section>
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? "编辑收藏夹" : "新建收藏夹"}
      >
        <form className="space-y-4" onSubmit={(event) => void submitCollection(event)}>
          <div>
            <label className="label">名称</label>
            <input
              className="input"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="例如：经典收藏 / 待补档"
            />
          </div>
          <div>
            <label className="label">描述（可选）</label>
            <textarea
              className="input min-h-[70px]"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="这个收藏夹用来整理什么？"
            />
          </div>
          <div>
            <label className="label">颜色</label>
            <div className="flex flex-wrap gap-2">
              {COLOR_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs font-medium transition ${
                    color === option.value
                      ? "border-indigo-400 bg-indigo-50 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300"
                      : "border-slate-200 text-slate-500 dark:border-slate-700 dark:text-slate-400"
                  }`}
                  onClick={() => setColor(option.value)}
                >
                  <span className={`h-2.5 w-2.5 rounded-full ${option.dot}`} />
                  {option.label}
                </button>
              ))}
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn-ghost"
              onClick={() => setModalOpen(false)}
            >
              取消
            </button>
            <button
              type="submit"
              className="btn-primary"
              disabled={createCollection.isPending || updateCollection.isPending}
            >
              {(createCollection.isPending || updateCollection.isPending) && (
                <Loader2 size={15} className="animate-spin" />
              )}
              {editing ? "保存修改" : "创建收藏夹"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
