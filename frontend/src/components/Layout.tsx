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
  Globe2,
  LayoutGrid,
  Library,
  ListTodo,
  LogOut,
  Menu,
  Moon,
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

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "推荐", icon: Sparkles, end: true },
  { to: "/tagging", label: "极速打标", icon: Tags },
  { to: "/search", label: "全局检索", icon: Search },
  { to: "/model", label: "模型实验室", icon: BrainCircuit },
  { to: "/stats", label: "偏好画像", icon: BarChart3 },
  { to: "/collections", label: "收藏夹", icon: Bookmark },
  { to: "/following", label: "关注动态", icon: Rss },
  { to: "/external", label: "外部历史", icon: Globe2 },
  { to: "/local", label: "本地媒体", icon: Library },
  { to: "/rules", label: "规则管理", icon: ShieldCheck },
  { to: "/settings", label: "系统设置", icon: Settings },
  { to: "/tasks", label: "任务中心", icon: ListTodo },
];

const MOBILE_PRIMARY = NAV_ITEMS.slice(0, 4);
const MOBILE_MORE = NAV_ITEMS.slice(4);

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

  const navLinks = (mobile: boolean) =>
    NAV_ITEMS.map((item) => {
      const Icon = item.icon;
      return (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          className={({ isActive }) =>
            `nav-link shrink-0 whitespace-nowrap ${isActive ? "nav-link-active" : ""} ${mobile ? "text-xs" : ""}`
          }
        >
          <Icon size={mobile ? 14 : 16} />
          {item.label}
        </NavLink>
      );
    });

  return (
    <div className="min-h-screen bg-slate-100 dark:bg-slate-950">
      <header className="sticky top-0 z-50 border-b border-slate-200/80 bg-white/85 backdrop-blur-xl dark:border-slate-800/80 dark:bg-slate-950/85">
        <div className="mx-auto max-w-7xl px-4">
          <div className="flex h-16 items-center gap-3">
            <NavLink to="/" className="flex items-center gap-2.5">
              <span className="rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 p-2 text-white shadow-lg shadow-indigo-500/20">
                <LayoutGrid size={18} />
              </span>
              <span className="hidden flex-col leading-none sm:flex">
                <span className="text-base font-bold tracking-tight text-slate-900 dark:text-white">
                  Bustag
                </span>
                <span className="mt-0.5 text-[10px] uppercase tracking-widest text-slate-400">
                  smart collection
                </span>
              </span>
            </NavLink>

            <nav className="ml-2 hidden min-w-0 flex-1 items-center gap-0.5 overflow-x-auto lg:flex">
              {navLinks(false)}
            </nav>
            <div className="flex-1 lg:hidden" />

            <div className="flex items-center gap-1">
              <button
                type="button"
                className="btn-ghost p-2"
                onClick={toggleTheme}
                title={theme === "dark" ? "切换浅色模式" : "切换深色模式"}
              >
                {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
              </button>
              <button
                type="button"
                className={`btn-ghost p-2.5 md:p-2 ${privacy ? "text-indigo-600 dark:text-indigo-300" : ""}`}
                onClick={togglePrivacy}
                title={`隐私模式（P）· 当前${privacy ? "开启" : "关闭"}`}
                aria-label="隐私模式"
              >
                {privacy ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
              <button
                type="button"
                className="btn-ghost p-2.5 md:hidden"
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
              >
                <Activity size={17} />
                {runningJobs.length > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-indigo-600 px-1 text-[10px] font-bold text-white">
                    {runningJobs.length}
                  </span>
                )}
              </button>
              <span className="mx-1 hidden h-6 w-px bg-slate-200 dark:bg-slate-800 sm:block" />
              <span className="hidden max-w-24 truncate text-xs font-medium text-slate-500 dark:text-slate-400 sm:block">
                {user?.username}
              </span>
              <button
                type="button"
                className="btn-ghost p-2 text-rose-500 hover:text-rose-600"
                onClick={() => void handleLogout()}
                title="退出登录"
              >
                <LogOut size={17} />
              </button>
            </div>
          </div>

        </div>
      </header>

      {defaultPassword && (
        <div className="border-b border-amber-300/60 bg-amber-50 dark:border-amber-500/30 dark:bg-amber-500/10">
          <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-2 text-xs text-amber-800 dark:text-amber-200">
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

      <main className="mx-auto max-w-7xl px-4 pb-24 pt-6 lg:pb-6">
        <Outlet />
      </main>

      <footer className="mx-auto hidden max-w-7xl px-4 pb-6 text-center text-[11px] text-slate-400 dark:text-slate-600 lg:block">
        P 切换隐私模式 · B 显示工作台遮罩 · 数据仅保存在本地
      </footer>

      <nav
        className="fixed inset-x-0 bottom-0 z-[60] border-t border-slate-200/80 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl dark:border-slate-800/80 dark:bg-slate-950/95 lg:hidden"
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
                      ? "text-indigo-600 dark:text-indigo-300"
                      : "text-slate-500 dark:text-slate-400"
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
                ? "text-indigo-600 dark:text-indigo-300"
                : "text-slate-500 dark:text-slate-400"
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
          className="fixed inset-0 z-[85] bg-slate-950/55 backdrop-blur-sm lg:hidden"
          onClick={() => setMoreOpen(false)}
        >
          <div
            className="absolute inset-x-0 bottom-0 rounded-t-3xl border-t border-slate-200 bg-white p-4 pb-[calc(1.5rem+env(safe-area-inset-bottom))] shadow-2xl dark:border-slate-800 dark:bg-slate-900"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between">
              <p className="text-sm font-semibold text-slate-900 dark:text-white">更多功能</p>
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
                          ? "border-indigo-300 bg-indigo-50 text-indigo-700 dark:border-indigo-500/40 dark:bg-indigo-500/10 dark:text-indigo-300"
                          : "border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300"
                      }`
                    }
                  >
                    <Icon size={20} />
                    {item.label}
                  </NavLink>
                );
              })}
            </div>
            <div className="mt-3 flex items-center justify-between gap-3 rounded-2xl border border-slate-200 px-3 py-2.5 dark:border-slate-700">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-slate-800 dark:text-slate-100">
                  切后台自动模糊
                </p>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  切去其他 App 时自动开启隐私保护（移动端默认开启）
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={autoBlurOnHide}
                aria-label="切后台自动模糊"
                className={`relative h-6 w-11 shrink-0 rounded-full transition ${
                  autoBlurOnHide ? "bg-indigo-500" : "bg-slate-300 dark:bg-slate-700"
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
