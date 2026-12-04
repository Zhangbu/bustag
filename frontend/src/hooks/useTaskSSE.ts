import { useEffect, useMemo, useRef, useState } from "react";

import type { TaskJob } from "../api/types";

interface SnapshotPayload {
  jobs: TaskJob[];
}

const TASK_EVENTS = ["task.created", "task.updated", "task.completed", "task.failed"];

export function useTaskSSE(enabled = true) {
  const [jobs, setJobs] = useState<TaskJob[]>([]);
  const [connected, setConnected] = useState(false);
  const sourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const source = new EventSource("/api/v1/tasks/stream");
    sourceRef.current = source;

    const upsert = (job: TaskJob) => {
      setJobs((current) => {
        const next = [job, ...current.filter((entry) => entry.id !== job.id)];
        next.sort((a, b) => b.id - a.id);
        return next.slice(0, 60);
      });
    };

    const onSnapshot = (event: Event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data) as SnapshotPayload;
        if (Array.isArray(payload.jobs)) {
          setJobs([...payload.jobs].sort((a, b) => b.id - a.id));
        }
      } catch {
        /* ignore malformed snapshot */
      }
    };

    const onJob = (event: Event) => {
      try {
        upsert(JSON.parse((event as MessageEvent).data) as TaskJob);
      } catch {
        /* ignore malformed event */
      }
    };

    source.addEventListener("open", () => setConnected(true));
    source.addEventListener("snapshot", onSnapshot);
    for (const name of TASK_EVENTS) source.addEventListener(name, onJob);

    source.onerror = () => setConnected(false);
    source.onopen = () => setConnected(true);

    return () => {
      for (const name of TASK_EVENTS) source.removeEventListener(name, onJob);
      source.removeEventListener("snapshot", onSnapshot);
      source.close();
      sourceRef.current = null;
    };
  }, [enabled]);

  const runningJobs = useMemo(
    () => jobs.filter((job) => job.status === "running" || job.status === "pending"),
    [jobs],
  );

  return { jobs, runningJobs, connected };
}
