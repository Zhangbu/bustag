import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Eye, EyeOff, Fingerprint, LayoutGrid, Loader2 } from "lucide-react";

import { useLogin, useMe } from "../api/hooks";
import { errorMessage } from "../lib/utils";

export function LoginPage() {
  const { data: user } = useMe();
  const login = useLogin();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (user) return <Navigate to="/" replace />;

  const from = (location.state as { from?: string } | null)?.from ?? "/";

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      await login.mutateAsync({ username, password });
      navigate(from, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-slate-950 px-4 py-10 text-slate-100">
      <div className="pointer-events-none absolute -left-40 -top-40 h-96 w-96 rounded-full bg-indigo-600/20 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-40 -right-32 h-96 w-96 rounded-full bg-violet-600/20 blur-3xl" />
      <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_right,rgba(148,163,184,0.06)_1px,transparent_1px),linear-gradient(to_bottom,rgba(148,163,184,0.06)_1px,transparent_1px)] bg-[size:44px_44px]" />

      <div className="relative grid w-full max-w-4xl overflow-hidden rounded-3xl border border-slate-800 bg-slate-900/80 shadow-2xl backdrop-blur lg:grid-cols-[1.05fr_1fr]">
        <div className="hidden flex-col justify-between gap-10 border-r border-slate-800 bg-gradient-to-br from-slate-900 to-indigo-950/60 p-10 lg:flex">
          <div className="flex items-center gap-3">
            <span className="rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-600 p-2.5 shadow-lg shadow-indigo-500/30">
              <LayoutGrid size={22} />
            </span>
            <div>
              <p className="text-lg font-bold tracking-tight">Bustag</p>
              <p className="text-[11px] uppercase tracking-[0.2em] text-slate-400">
                smart collection
              </p>
            </div>
          </div>

          <div>
            <h1 className="text-3xl font-bold leading-tight">
              让每一次收藏
              <br />
              都更懂你。
            </h1>
            <p className="mt-4 max-w-sm text-sm leading-6 text-slate-400">
              命名空间标签特征、多模型交叉验证与可解释推荐理由，帮助你把海量作品整理成清晰的个人偏好画像。
            </p>
          </div>

          <div className="grid grid-cols-3 gap-3 text-center text-[11px] text-slate-400">
            {[
              ["可解释", "推荐理由"],
              ["主动学习", "不确定优先"],
              ["隐私优先", "本地存储"],
            ].map(([title, subtitle]) => (
              <div key={title} className="rounded-xl border border-slate-800 bg-slate-900/60 p-3">
                <p className="font-semibold text-slate-200">{title}</p>
                <p className="mt-1">{subtitle}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="p-8 sm:p-10">
          <div className="mb-8 flex items-center gap-2 lg:hidden">
            <span className="rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 p-2">
              <LayoutGrid size={18} />
            </span>
            <span className="text-lg font-bold">Bustag</span>
          </div>

          <div className="mb-6 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.2em] text-indigo-400">
            <Fingerprint size={14} />
            secure sign in
          </div>
          <h2 className="text-2xl font-bold">登录控制台</h2>
          <p className="mt-1 text-sm text-slate-400">
            使用管理员账号继续。默认账号 <code className="text-slate-200">admin</code> /
            <code className="text-slate-200"> admin123</code>，登录后请立即修改。
          </p>

          <form className="mt-7 space-y-4" onSubmit={onSubmit}>
            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-400">
                用户名
              </label>
              <input
                className="w-full rounded-xl border border-slate-700 bg-slate-950/70 px-3.5 py-2.5 text-sm text-slate-100 outline-none transition placeholder:text-slate-600 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                required
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-400">
                密码
              </label>
              <div className="relative">
                <input
                  className="w-full rounded-xl border border-slate-700 bg-slate-950/70 px-3.5 py-2.5 pr-11 text-sm text-slate-100 outline-none transition placeholder:text-slate-600 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                />
                <button
                  type="button"
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-slate-500 hover:bg-slate-800 hover:text-slate-300"
                  onClick={() => setShowPassword((value) => !value)}
                  aria-label={showPassword ? "隐藏密码" : "显示密码"}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            {error && (
              <p className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                {error}
              </p>
            )}

            <button type="submit" className="btn-primary w-full py-2.5" disabled={login.isPending}>
              {login.isPending ? (
                <>
                  <Loader2 size={16} className="animate-spin" />
                  正在登录…
                </>
              ) : (
                "登录"
              )}
            </button>
          </form>

          <p className="mt-6 text-center text-[11px] text-slate-500">
            登录状态使用 HttpOnly Cookie 保存，前端不接触访问令牌。
          </p>
        </div>
      </div>
    </div>
  );
}
