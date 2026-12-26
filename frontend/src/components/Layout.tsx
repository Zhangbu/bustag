import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bookmark,
  BrainCircuit,
  Briefcase,
  Eye,
  EyeOff,
  Film,
  Globe2,
  Library,
  ListTodo,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Rss,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  Tags,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { useLogout, useMe } from "../api/hooks";
import { usePrivacy } from "../hooks/usePrivacyMode";
import { useTaskSSE } from "../hooks/useTaskSSE";
import { useTheme } from "../hooks/useTheme";
import { hasDefaultPasswordFlag, markDefaultPassword } from "../lib/storage";
import { BossScreen } from "./BossScreen";
import { TaskDrawer } from "./TaskDrawer";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: "发现",
    items: [
      { to: "/", label: "推荐", icon: Sparkles, end: true },
      { to: "/tagging", label: "极速打标", icon: Tags },
      { to: "/search", label: "全局检索", icon: Search },
    ],
  },
  {
    title: "片库",
    items: [
      { to: "/collections", label: "收藏夹", icon: Bookmark },
      { to: "/following", label: "关注动态", icon: Rss },
      { to: "/external", label: "外部历史", icon: Globe2 },
      { to: "/local", label: "本地媒体", icon: Library },
    ],
  },
  {
    title: "智能",
    items: [
      { to: "/model", label: "模型实验室", icon: BrainCircuit },
      { to: "/stats", label: "偏好画像", icon: BarChart3 },
      { to: "/rules", label: "规则管理", icon: ShieldCheck },
    ],
  },
  {
    title: "系统",
    items: [
      { to: "/tasks", label: "任务中心", icon: ListTodo },
      { to: "/settings", label: "系统设置", icon: Settings },
    ],
  },
];

const NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((group) => group.items);

const MOBILE_PRIMARY = NAV_ITEMS.slice(0, 4);
const MOBILE_MORE = NAV_ITEMS.slice(4);

const SIDEBAR_STORAGE_KEY = "bustag.sidebar.collapsed";

function initialCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function Layout() {
  const { data: user } = useMe();
  const logout = useLogout();
  const navigate = useNavigate();
  const { privacy, togglePrivacy, boss, autoBlurOnHide, toggleAutoBlurOnHide, toggleBoss } =
    usePrivacy();
  const { theme, toggleTheme } = useTheme();
  const { jobs, runningJobs, connected } = useTaskSSE(true);
  const location = useLocation();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [defaultPassword, setDefaultPassword] = useState(hasDefaultPasswordFlag);
  const [collapsed, setCollapsed] = useState(initialCollapsed);

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_STORAGE_KEY, collapsed ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, [collapsed]);

  useEffect(() => {
    setMoreOpen(false);
  }, [location.pathname]);

  const moreActive = MOBILE_MORE.some((item) => location.pathname === item.to);

  useEffect(() => {
    const handler = () => setDefaultPassword(hasDefaultPasswordFlag());
    window.addEventListener("bustag:password-changed", handler);
    return () => window.removeEventListener("bustag:password-changed", handler);
  }, []);

  const handleLogout = async () => {
    try {
      await logout.mutateAsync();
    } finally {
      navigate("/login", { replace: true });
    }
  };

  const dismissDefaultPassword = () => {
    markDefaultPassword(false);
    setDefaultPassword(false);
  };

  const taskBadge = runningJobs.length > 0 && (
    <span
      className={`flex h-4 min-w-4 items-center justify-center rounded-full bg-amber-500 px-1 text-[10px] font-bold text-zinc-950 ${
        collapsed ? "absolute -right-0.5 -top-0.5" : ""
      }`}
    >
      {runningJobs.length}
    </span>
  );

  return (
    <div className="min-h-screen bg-[#F5F5F7] dark:bg-[#09090B]">
      {/* PC 侧边栏 */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 hidden flex-col border-r border-black/[0.06] bg-white/95 backdrop-blur-xl transition-[width] duration-200 dark:border-white/[0.06] dark:bg-[#0D0D11]/95 lg:flex ${
          collapsed ? "w-[68px]" : "w-[224px]"
        }`}
      >
        <div
          className={`flex h-16 shrink-0 items-center border-b border-black/[0.06] dark:border-white/[0.05] ${
            collapsed ? "flex-col justify-center gap-1.5 px-2 py-2" : "justify-between px-4"
          }`}
        >
          <NavLink to="/" className="flex min-w-0 items-center gap-2.5" title="Bustag">
            <span className="shrink-0 rounded-xl bg-gradient-to-br from-amber-400 to-amber-600 p-1.5 text-zinc-950 shadow-lg shadow-amber-500/25">
              <Film size={17} />
            </span>
            {!collapsed && (
              <span className="truncate text-[15px] font-bold tracking-tight text-zinc-900 dark:text-white">
                Bustag
              </span>
            )}
          </NavLink>
          <button
            type="button"
            className="btn-ghost shrink-0 p-1.5"
            onClick={() => setCollapsed((value) => !value)}
            title={collapsed ? "展开侧边栏" : "收起侧边栏"}
            aria-label={collapsed ? "展开侧边栏" : "收起侧边栏"}
          >
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        </div>

        <nav className="flex-1 space-y-4 overflow-y-auto overflow-x-hidden px-2.5 py-3" aria-label="主导航">
          {NAV_GROUPS.map((group) => (
            <div key={group.title}>
              {!collapsed && (
                <p className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-zinc-400 dark:text-zinc-500">
                  {group.title}
                </p>
              )}
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.end}
                      title={collapsed ? item.label : undefined}
                      className={({ isActive }) =>
                        `relative flex items-center gap-2.5 rounded-xl py-2 text-[13px] font-medium transition ${
                          collapsed ? "justify-center px-0" : "px-2.5"
                        } ${
                          isActive
                            ? "bg-amber-500/12 text-amber-600 dark:bg-amber-500/12 dark:text-amber-400"
                            : "text-zinc-600 hover:bg-zinc-200/60 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-white/[0.05] dark:hover:text-zinc-100"
                        }`
                      }
                    >
                      {({ isActive }) => (
                        <>
                          {isActive && (
                            <span className="absolute left-0 top-1/2 h-4 w-[2.5px] -translate-y-1/2 rounded-r-full bg-amber-500 dark:bg-amber-400" />
                          )}
                          <Icon size={16} className="shrink-0" />
                          {!collapsed && <span className="truncate">{item.label}</span>}
                        </>
                      )}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div
          className={`shrink-0 border-t border-black/[0.06] dark:border-white/[0.05] ${
            collapsed ? "flex flex-col items-center gap-1 px-2 py-3" : "px-3 py-3"
          }`}
        >
          <div className={`flex ${collapsed ? "flex-col" : "flex-col"}`}>
            <div
              className={`flex items-center gap-1 ${collapsed ? "flex-col" : "justify-between"}`}
            >
              <button
                type="button"
                className="btn-ghost p-2"
                onClick={toggleTheme}
                title={theme === "dark" ? "切换浅色模式" : "切换深色模式"}
                aria-label={theme === "dark" ? "切换浅色模式" : "切换深色模式"}
              >
                {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
              </button>
              <button
                type="button"
                className={`btn-ghost p-2 ${
                  privacy ? "text-amber-600 dark:text-amber-400" : ""
                }`}
                onClick={togglePrivacy}
                title={`隐私模式（P）· 当前${privacy ? "开启" : "关闭"}`}
                aria-label="隐私模式"
              >
                {privacy ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
              <button
                type="button"
                className="btn-ghost p-2"
                onClick={toggleBoss}
                title="老板键（B）· 伪装工作屏"
                aria-label="老板键"
              >
                <Briefcase size={16} />
              </button>
              <button
                type="button"
                className="btn-ghost relative p-2"
                onClick={() => setDrawerOpen(true)}
                title="任务抽屉"
                aria-label="任务抽屉"
              >
                <Activity size={16} />
                {taskBadge}
              </button>
            </div>

            <div
              className={`mt-2 flex items-center gap-2 rounded-xl border border-black/[0.06] bg-zinc-50 px-2 py-1.5 dark:border-white/[0.06] dark:bg-white/[0.03] ${
                collapsed ? "justify-center px-1.5" : ""
              }`}
            >
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-amber-500/15 text-xs font-bold uppercase text-amber-600 dark:text-amber-400">
                {user?.username?.[0] ?? "?"}
              </span>
              {!collapsed && (
                <span className="min-w-0 flex-1 truncate text-xs font-medium text-zinc-600 dark:text-zinc-300">
                  {user?.username}
                </span>
              )}
              <button
                type="button"
                className="btn-ghost shrink-0 p-1.5 text-zinc-500 hover:text-rose-500 dark:text-zinc-400 dark:hover:text-rose-400"
                onClick={() => void handleLogout()}
                title="退出登录"
                aria-label="退出登录"
              >
                <LogOut size={15} />
              </button>
            </div>
          </div>
        </div>
      </aside>

      <div
        className={`flex min-h-screen flex-1 flex-col transition-[padding] duration-200 ${
          collapsed ? "lg:pl-[68px]" : "lg:pl-[224px]"
        }`}
      >
        {/* 移动端顶栏 */}
        <header className="sticky top-0 z-50 border-b border-black/[0.06] bg-white/80 backdrop-blur-xl dark:border-white/[0.07] dark:bg-[#09090B]/80 lg:hidden">
          <div className="mx-auto flex h-14 max-w-7xl items-center gap-3 px-4">
            <NavLink to="/" className="flex items-center gap-2">
              <span className="rounded-xl bg-gradient-to-br from-amber-400 to-amber-600 p-1.5 text-zinc-950 shadow-lg shadow-amber-500/25">
                <Film size={17} />
              </span>
              <span className="text-[15px] font-bold tracking-tight text-zinc-900 dark:text-white">
                Bustag
              </span>
            </NavLink>

            <div className="flex-1" />

            <div className="flex items-center gap-0.5">
              <button
                type="button"
                className={`btn-ghost p-2 ${
                  privacy ? "text-amber-600 dark:text-amber-400" : ""
                }`}
                onClick={togglePrivacy}
                title={`隐私模式（P）· 当前${privacy ? "开启" : "关闭"}`}
                aria-label="隐私模式"
              >
                {privacy ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
              <button
                type="button"
                className="btn-ghost p-2"
                onClick={toggleBoss}
                title="老板键（B）· 伪装工作屏"
                aria-label="老板键"
              >
                <Briefcase size={18} />
              </button>
              <button
                type="button"
                className="btn-ghost relative p-2"
                onClick={() => setDrawerOpen(true)}
                title="任务抽屉"
                aria-label="任务抽屉"
              >
                <Activity size={18} />
                {runningJobs.length > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-amber-500 px-1 text-[10px] font-bold text-zinc-950">
                    {runningJobs.length}
                  </span>
                )}
              </button>
              <button
                type="button"
                className="btn-ghost p-2"
                onClick={toggleTheme}
                title={theme === "dark" ? "切换浅色模式" : "切换深色模式"}
                aria-label={theme === "dark" ? "切换浅色模式" : "切换深色模式"}
              >
                {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
              </button>
            </div>
          </div>
        </header>

        {defaultPassword && (
          <div className="border-b border-amber-300/60 bg-amber-50 dark:border-amber-500/25 dark:bg-amber-500/[0.08]">
            <div className="mx-auto flex max-w-[1600px] items-center gap-3 px-4 py-2 text-xs text-amber-800 dark:text-amber-200 lg:px-8">
              <ShieldCheck size={14} />
              <span className="flex-1">
                当前仍在使用默认管理员密码，为了安全请尽快修改。
              </span>
              <NavLink to="/settings" className="font-semibold underline underline-offset-2">
                去修改密码
              </NavLink>
              <button
                type="button"
                className="rounded p-1 hover:bg-amber-500/10"
                onClick={dismissDefaultPassword}
                aria-label="关闭提示"
              >
                <X size={13} />
              </button>
            </div>
          </div>
        )}

        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 pb-24 pt-5 lg:px-8 lg:pb-6 lg:pt-6">
          <Outlet />
        </main>

        <footer className="mx-auto hidden max-w-[1600px] px-8 pb-6 text-center text-[11px] text-zinc-400 dark:text-zinc-600 lg:block">
          P 切换隐私模式 · B 显示工作台遮罩 · 数据仅保存在本地
        </footer>
      </div>

      {/* 移动端底部导航 */}
      <nav
        className="fixed inset-x-0 bottom-0 z-[60] border-t border-black/[0.06] bg-white/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-2xl dark:border-white/[0.07] dark:bg-[#09090B]/90 lg:hidden"
        aria-label="移动端主导航"
      >
        <div className="mx-auto flex max-w-xl items-stretch justify-around px-2">
          {MOBILE_PRIMARY.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex flex-1 flex-col items-center gap-0.5 px-1 py-2 text-[10px] font-medium transition ${
                    isActive
                      ? "text-amber-600 dark:text-amber-400"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`
                }
              >
                <Icon size={19} />
                {item.label === "极速打标" ? "打标" : item.label === "全局检索" ? "检索" : item.label === "模型实验室" ? "模型" : item.label}
              </NavLink>
            );
          })}
          <button
            type="button"
            className={`flex flex-1 flex-col items-center gap-0.5 px-1 py-2 text-[10px] font-medium transition ${
              moreActive
                ? "text-amber-600 dark:text-amber-400"
                : "text-zinc-500 dark:text-zinc-400"
            }`}
            onClick={() => setMoreOpen(true)}
          >
            <Menu size={19} />
            更多
          </button>
        </div>
      </nav>

      {moreOpen && (
        <div
          className="fixed inset-0 z-[85] bg-black/60 backdrop-blur-sm lg:hidden"
          onClick={() => setMoreOpen(false)}
        >
          <div
            className="absolute inset-x-0 bottom-0 rounded-t-3xl border-t border-white/[0.08] bg-white p-4 pb-[calc(1.5rem+env(safe-area-inset-bottom))] shadow-2xl dark:bg-[#121216]"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between">
              <p className="text-sm font-semibold text-zinc-900 dark:text-white">更多功能</p>
              <button
                type="button"
                className="btn-ghost p-1.5"
                onClick={() => setMoreOpen(false)}
                aria-label="关闭更多菜单"
              >
                <X size={16} />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2">
              {MOBILE_MORE.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => setMoreOpen(false)}
                    className={({ isActive }) =>
                      `flex flex-col items-center gap-1.5 rounded-2xl border px-2 py-3 text-xs font-medium transition ${
                        isActive
                          ? "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400"
                          : "border-black/[0.06] text-zinc-600 dark:border-white/[0.07] dark:bg-white/[0.02] dark:text-zinc-300"
                      }`
                    }
                  >
                    <Icon size={20} />
                    {item.label}
                  </NavLink>
                );
              })}
            </div>
            <div className="mt-3 flex items-center justify-between gap-3 rounded-2xl border border-black/[0.06] px-3 py-2.5 dark:border-white/[0.07] dark:bg-white/[0.02]">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-zinc-800 dark:text-zinc-100">
                  切后台自动模糊
                </p>
                <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
                  切去其他 App 时自动开启隐私保护（移动端默认开启）
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={autoBlurOnHide}
                aria-label="切后台自动模糊"
                className={`relative h-6 w-11 shrink-0 rounded-full transition ${
                  autoBlurOnHide
                    ? "bg-amber-500"
                    : "bg-zinc-300 dark:bg-zinc-700"
                }`}
                onClick={toggleAutoBlurOnHide}
              >
                <span
                  className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${
                    autoBlurOnHide ? "translate-x-5" : "translate-x-0.5"
                  }`}
                />
              </button>
            </div>
          </div>
        </div>
      )}

      <TaskDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        jobs={jobs}
        connected={connected}
      />
      {boss && <BossScreen />}
    </div>
  );
}
