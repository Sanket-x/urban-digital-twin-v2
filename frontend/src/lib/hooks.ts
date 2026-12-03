import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, networkId, type Job } from "./api";

/** The city (network) currently selected in the header. */
export function useCity() {
  const q = useQuery({ queryKey: ["cities"], queryFn: api.cities, staleTime: 60_000 });
  const id = networkId();
  const city = q.data?.cities.find((c) => c.id === id);
  return { id, city, cities: q.data?.cities ?? [], loading: q.isLoading, error: q.error };
}

/** How the current city's simulated demand was made, for labels: synthetic (Greater Noida) or from real counts (Madrid). */
export function useDemandSource() {
  const { city } = useCity();
  const observed = city?.demand === "observed";
  return { observed, label: city?.label ?? "", word: observed ? "from real counts" : "synthetic" };
}

export function useGeometry(net = networkId()) {
  return useQuery({ queryKey: ["geom", net], queryFn: () => api.geometry(net), staleTime: Infinity });
}

export function useV2Config() {
  return useQuery({ queryKey: ["v2config"], queryFn: api.v2config, staleTime: 5 * 60_000 });
}

export function useBuildings(net = networkId(), enabled = true) {
  return useQuery({ queryKey: ["buildings", net], queryFn: () => api.buildings(net), staleTime: Infinity, enabled });
}

const jobActive = (status?: string) => status === "running" || status === "queued";

/** Poll a background job until it finishes. A queued job (all simulation slots busy) is shown as running at 0 %. */
export function useJob<A = any>(jobId: string | null, onDone?: (j: Job<A>) => void) {
  const q = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.job<A>(jobId!),
    enabled: !!jobId,
    refetchInterval: (query) => (jobActive(query.state.data?.status) ? 700 : false),
  });
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (q.data && !jobActive(q.data.status) && done.current !== q.data.job_id) {
      done.current = q.data.job_id;
      onDone?.(q.data);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data?.status, q.data?.job_id]);
  return q.data?.status === "queued"
    ? { ...q.data, status: "running" as const, stage: "waiting for a free simulation slot", progress: 0 }
    : q.data;
}

/** Keyboard shortcuts for replay pages: Space play/pause, arrows seek, F fullscreen. */
export function usePlaybackKeys(opts: {
  playing: boolean;
  setPlaying: (v: boolean) => void;
  seek: (t: number) => void;
  time: number;
  step?: number;
  enabled?: boolean;
}) {
  const ref = useRef(opts);
  ref.current = opts;
  useEffect(() => {
    if (opts.enabled === false) return;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const o = ref.current;
      if (e.code === "Space") {
        e.preventDefault();
        o.setPlaying(!o.playing);
      } else if (e.key === "ArrowRight") {
        o.seek(o.time + (e.shiftKey ? 600 : o.step ?? 60));
      } else if (e.key === "ArrowLeft") {
        o.seek(Math.max(0, o.time - (e.shiftKey ? 600 : o.step ?? 60)));
      } else if (e.key === "f" || e.key === "F") {
        if (document.fullscreenElement) document.exitFullscreen();
        else document.documentElement.requestFullscreen?.();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [opts.enabled]);
}

export const hourLabel = (h: number) => {
  const hh = Math.floor(((h % 24) + 24) % 24);
  const mm = Math.round((h - Math.floor(h)) * 60) % 60;
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
};
