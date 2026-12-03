import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fetchTrajectories, type Trajectories } from "./api";

/** Runs longer than this load vehicle positions in windows instead of all at once. */
const LONG_RUN_S = 3 * 3600;
const CHUNK_S = 1800;

function windowFor(t: number): [number, number] {
  const w0 = Math.max(0, Math.floor(t / CHUNK_S) * CHUNK_S - 300);
  return [w0, w0 + CHUNK_S + 600];
}

/** Everything needed to animate one stored run on the map. `time` drives windowed loading of long runs. */
export function useReplay(runId: string | null | undefined, time = 0) {
  const enabled = !!runId;
  const qc = useQueryClient();
  const detail = useQuery({ queryKey: ["run", runId], queryFn: () => api.run(runId!), enabled });
  const edges = useQuery({ queryKey: ["edges", runId], queryFn: () => api.edges(runId!), enabled, staleTime: Infinity });
  const ts = useQuery({ queryKey: ["ts", runId], queryFn: () => api.timeseries(runId!), enabled, staleTime: Infinity });
  const animated = !!detail.data?.animated;
  const long = (detail.data?.scenario.max_duration ?? 0) > LONG_RUN_S;
  const [w0, w1] = long ? windowFor(time) : [-1, -1];
  const traj = useQuery({
    queryKey: ["traj", runId, w0],
    queryFn: () => (long ? fetchTrajectories(runId!, w0, w1) : fetchTrajectories(runId!)),
    enabled: enabled && animated && !!detail.data,
    staleTime: Infinity,
    gcTime: 5 * 60_000,
    placeholderData: (prev: Trajectories | undefined, prevQuery) =>
      prevQuery && prevQuery.queryKey[1] === runId ? prev : undefined,
  });
  // prefetch the next window of a long run so playback does not stall
  useEffect(() => {
    if (!long || !runId || !animated) return;
    const [n0, n1] = windowFor(w0 + 300 + CHUNK_S);
    qc.prefetchQuery({ queryKey: ["traj", runId, n0], queryFn: () => fetchTrajectories(runId, n0, n1), staleTime: Infinity });
  }, [long, runId, animated, w0, qc]);
  const sig = useQuery({ queryKey: ["sig", runId], queryFn: () => api.signals(runId!), enabled: enabled && animated, staleTime: Infinity });

  const lastEdgeT = edges.data ? edges.data.times[edges.data.times.length - 1] : undefined;
  const tMax = long
    ? lastEdgeT ?? detail.data?.scenario.max_duration ?? 3600
    : traj.data?.tMax ?? lastEdgeT ?? 3600;
  const loading = detail.isLoading || edges.isLoading || (animated && traj.isLoading);
  const error = detail.error || edges.error || traj.error;
  return {
    detail: detail.data,
    edges: edges.data ?? null,
    ts: ts.data ?? null,
    traj: traj.data ?? null,
    signals: sig.data?.tls ?? null,
    tMax,
    long,
    loading,
    error,
    refetch: () => {
      detail.refetch();
      traj.refetch();
      sig.refetch();
    },
  };
}

/** Edges closed at simulation time t (from the recorded 60-s intervals). */
export function closedAt(edges: { times: number[]; closed: string[][] } | null, t: number): string[] {
  if (!edges) return [];
  let i = 0;
  while (i < edges.times.length - 1 && edges.times[i] < t) i++;
  return edges.closed[i] ?? [];
}

/** Clock label (HH:MM) of simulation time t for a run with a clock, else mm:ss. */
export function clockLabel(clockStart: number | null | undefined, t: number): string {
  if (clockStart === null || clockStart === undefined) {
    const m = Math.floor(t / 60);
    const s = Math.floor(t % 60);
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  const h = (((clockStart + t / 3600) % 24) + 24) % 24;
  const hh = Math.floor(h);
  const mm = Math.floor((h - hh) * 60);
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
}

/** Clock hour (0..24) at simulation time t, or null for runs without a clock. */
export function clockHour(clockStart: number | null | undefined, t: number): number | null {
  if (clockStart === null || clockStart === undefined) return null;
  return (((clockStart + t / 3600) % 24) + 24) % 24;
}
