import { Pause, Play, RotateCcw } from "lucide-react";
import { fmtClock } from "../lib/util";
import { Segmented } from "./ui";

export interface Marker {
  t: number;
  label: string;
  color: string;
}

export default function PlaybackBar({
  time,
  tMin,
  tMax,
  playing,
  onPlay,
  onSeek,
  speed,
  onSpeed,
  markers = [],
  extra,
  format = fmtClock,
  unit = "sim",
  speeds = [10, 30, 60, 120],
}: {
  time: number;
  tMin: number;
  tMax: number;
  playing: boolean;
  onPlay: (v: boolean) => void;
  onSeek: (t: number) => void;
  speed: number;
  onSpeed: (s: number) => void;
  markers?: Marker[];
  extra?: React.ReactNode;
  format?: (t: number) => string;
  unit?: string;
  speeds?: number[];
}) {
  const frac = tMax > tMin ? (time - tMin) / (tMax - tMin) : 0;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-white/10 bg-ink-900/85 px-4 py-3 backdrop-blur-xl">
      <button
        onClick={() => onPlay(!playing)}
        className="grid h-11 w-11 place-items-center rounded-full bg-gradient-to-br from-neon-cyan to-neon-violet text-ink-950 shadow-glow transition-transform hover:scale-105"
        aria-label={playing ? "Pause" : "Play"}
      >
        {playing ? <Pause size={20} fill="currentColor" /> : <Play size={20} fill="currentColor" className="ml-0.5" />}
      </button>
      <button onClick={() => onSeek(tMin)} className="rounded-lg p-2 text-slate-400 hover:bg-white/5 hover:text-white" aria-label="Restart">
        <RotateCcw size={16} />
      </button>
      <div className="min-w-[88px] font-mono text-lg font-semibold text-white">
        {format(time)}
        <span className="ml-1 text-xs font-normal text-slate-500">{unit}</span>
      </div>
      <div className="relative min-w-[200px] flex-1">
        <div className="relative h-2 rounded-full bg-white/10">
          <div className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-neon-cyan to-neon-violet" style={{ width: `${frac * 100}%` }} />
          {markers.map((m) => (
            <div
              key={m.label + m.t}
              title={`${m.label} @ ${format(m.t)}`}
              className="absolute -top-1.5 h-5 w-1 rounded-full"
              style={{ left: `${((m.t - tMin) / (tMax - tMin)) * 100}%`, background: m.color, boxShadow: `0 0 8px ${m.color}` }}
            />
          ))}
        </div>
        <input
          type="range"
          min={tMin}
          max={tMax}
          step={1}
          value={time}
          onChange={(e) => onSeek(Number(e.target.value))}
          className="absolute inset-0 h-2 w-full cursor-pointer opacity-0"
          aria-label="Simulation time"
        />
      </div>
      <Segmented
        options={speeds.map((s) => ({ value: s, label: s >= 600 ? `${s / 60} min/s` : `${s}×` }))}
        value={speed}
        onChange={onSpeed}
      />
      {extra}
    </div>
  );
}
