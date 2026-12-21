import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Eye, EyeOff, Film, Fingerprint, Loader2 } from "lucide-react";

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

  const inputClass =
    "w-full rounded-xl border border-white/[0.08] bg-[#1A1A20] px-3.5 py-2.5 text-sm text-zinc-100 outline-none transition placeholder:text-zinc-500 focus:border-amber-400/60 focus:ring-2 focus:ring-amber-500/20";

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#09090B] px-4 py-10 text-zinc-100">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[440px] bg-[radial-gradient(ellipse_60%_55%_at_50%_0%,rgba(245,158,11,0.16),transparent_70%)]" />

      <div className="relative grid w-full max-w-4xl overflow-hidden rounded-3xl border border-white/[0.08] bg-[#121216]/85 shadow-2xl shadow-black/60 backdrop-blur-2xl lg:grid-cols-[1.05fr_1fr]">
        <div className="hidden flex-col justify-between gap-10 border-r border-white/[0.06] bg-gradient-to-br from-[#16161B] to-[#0D0D11] p-10 lg:flex">
          <div className="flex items-center gap-3">
            <span className="rounded-2xl bg-gradient-to-br from-amber-400 to-amber-600 p-2.5 text-zinc-950 shadow-lg shadow-amber-500/25">
              <Film size={22} />
            </span>
            <div>
              <p className="text-lg font-bold tracking-tight text-white">Bustag</p>
              <p className="text-[11px] uppercase tracking-[0.2em] text-zinc-500">
                smart collection
              </p>
            </div>
          </div>

          <div>
            <h1 className="text-3xl font-bold leading-tight text-white">
              让每一次收藏
              <br />
              都更懂你。
            </h1>
            <p className="mt-4 max-w-sm text-sm leading-6 text-zinc-400">
              命名空间标签特征、多模型交叉验证与可解释推荐理由，帮助你把海量作品整理成清晰的个人偏好画像。
            </p>
          </div>

          <div className="grid grid-cols-3 gap-3 text-center text-[11px] text-zinc-500">
            {[
              ["可解释", "推荐理由"],
              ["主动学习", "不确定优先"],
              ["隐私优先", "本地存储"],
            ].map(([title, subtitle]) => (
              <div
                key={title}
                className="rounded-xl border border-white/[0.06] bg-white/[0.03] p-3"
              >
                <p className="font-semibold text-zinc-200">{title}</p>
                <p className="mt-1">{subtitle}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="p-8 sm:p-10">
          <div className="mb-8 flex items-center gap-2 lg:hidden">
            <span className="rounded-xl bg-gradient-to-br from-amber-400 to-amber-600 p-2 text-zinc-950 shadow-lg shadow-amber-500/25">
              <Film size={18} />
            </span>
            <span className="text-lg font-bold text-white">Bustag</span>
          </div>

          <div className="mb-6 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.2em] text-amber-400">
            <Fingerprint size={14} />
            secure sign in
          </div>
          <h2 className="text-2xl font-bold text-white">登录控制台</h2>
          <p className="mt-1 text-sm text-zinc-400">
            使用管理员账号继续。默认账号 <code className="text-zinc-200">admin</code> /
            <code className="text-zinc-200"> admin123</code>，登录后请立即修改。
          </p>

          <form className="mt-7 space-y-4" onSubmit={onSubmit}>
            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-zinc-400">
                用户名
              </label>
              <input
                className={inputClass}
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                required
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-zinc-400">
                密码
              </label>
              <div className="relative">
                <input
                  className={`${inputClass} pr-11`}
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                />
                <button
                  type="button"
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-zinc-500 transition hover:bg-white/[0.06] hover:text-zinc-300"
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

          <p className="mt-6 text-center text-[11px] text-zinc-500">
            登录状态使用 HttpOnly Cookie 保存，前端不接触访问令牌。
          </p>
        </div>
      </div>
    </div>
  );
}
