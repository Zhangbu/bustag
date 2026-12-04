import { Activity, Database, Server, TrendingUp } from "lucide-react";

export function BossScreen() {
  const metrics = [
    { label: "Weekly throughput", value: "12,840", change: "+4.2%" },
    { label: "Active pipelines", value: "18", change: "stable" },
    { label: "Service availability", value: "99.98%", change: "+0.01%" },
  ];

  return (
    <div className="fixed inset-0 z-[120] overflow-auto bg-slate-100 text-slate-800 dark:bg-slate-950 dark:text-slate-100">
      <header className="border-b border-slate-200 bg-white px-6 py-4 dark:border-slate-800 dark:bg-slate-900">
        <div className="mx-auto flex max-w-6xl items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="rounded-lg bg-slate-900 p-2 text-white dark:bg-slate-100 dark:text-slate-900">
              <Server size={18} />
            </span>
            <div>
              <p className="text-sm font-semibold">Operations Workspace</p>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Internal analytics · last sync 09:41
              </p>
            </div>
          </div>
          <span className="badge bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
            all systems normal
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-5 px-6 py-6">
        <div className="grid gap-4 sm:grid-cols-3">
          {metrics.map((metric, index) => {
            const Icon = [TrendingUp, Activity, Database][index];
            return (
              <div
                key={metric.label}
                className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
              >
                <div className="flex items-center justify-between text-slate-500 dark:text-slate-400">
                  <span className="text-xs uppercase tracking-wide">{metric.label}</span>
                  <Icon size={16} />
                </div>
                <p className="mt-3 text-3xl font-semibold">{metric.value}</p>
                <p className="mt-1 text-xs text-emerald-600 dark:text-emerald-400">
                  {metric.change} vs last period
                </p>
              </div>
            );
          })}
        </div>

        <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-4 flex items-center justify-between">
              <p className="text-sm font-semibold">Pipeline summary</p>
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Q4 · week 49
              </span>
            </div>
            <div className="space-y-3">
              {[
                ["Ingestion", 92, "on schedule"],
                ["Normalization", 78, "running"],
                ["Index refresh", 100, "complete"],
                ["Quality checks", 64, "running"],
              ].map(([name, progress, status]) => (
                <div key={String(name)}>
                  <div className="mb-1 flex justify-between text-xs text-slate-500 dark:text-slate-400">
                    <span>{name}</span>
                    <span>{status}</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
                    <div
                      className="h-full rounded-full bg-slate-700 dark:bg-slate-300"
                      style={{ width: `${progress}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-sm font-semibold">Recent activity</p>
            <ul className="mt-4 space-y-3 text-xs text-slate-500 dark:text-slate-400">
              {[
                "09:38 · batch-4821 committed",
                "09:21 · schema validation passed",
                "08:57 · cache warmed (2.4 GB)",
                "08:30 · nightly export delivered",
                "07:55 · cluster heartbeat ok",
              ].map((line) => (
                <li key={line} className="border-b border-slate-100 pb-2 last:border-0 dark:border-slate-800">
                  {line}
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <p className="text-sm font-semibold">Service health</p>
          <table className="mt-3 w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">
              <tr>
                <th className="py-2">Service</th>
                <th className="py-2">Region</th>
                <th className="py-2">Latency</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="text-slate-600 dark:text-slate-300">
              {[
                ["api-gateway", "cn-east-1", "42 ms", "healthy"],
                ["reporting", "cn-east-1", "68 ms", "healthy"],
                ["archive", "cn-north-1", "113 ms", "healthy"],
              ].map((row) => (
                <tr key={row[0]} className="border-t border-slate-100 dark:border-slate-800">
                  {row.map((cell) => (
                    <td key={cell} className="py-2.5">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </main>
    </div>
  );
}
