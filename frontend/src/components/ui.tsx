import clsx from "clsx";
import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { useDemandSource } from "../lib/hooks";

export function Card({ children, className = "", glow = false }: { children: ReactNode; className?: string; glow?: boolean }) {
  return (
    <div
      className={clsx(
        "rounded-2xl border border-white/[0.08] bg-gradient-to-b from-white/[0.06] to-white/[0.02] backdrop-blur-xl",
        glow && "shadow-glow",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function SectionTitle({ kicker, title, sub }: { kicker?: string; title: string; sub?: ReactNode }) {
  return (
    <div className="mb-5">
      {kicker && <div className="mb-1 text-xs font-semibold uppercase tracking-[0.2em] text-neon-cyan">{kicker}</div>}
      <h2 className="text-2xl font-bold text-white md:text-3xl">{title}</h2>
      {sub && <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-400">{sub}</p>}
    </div>
  );
}

export function Kpi({
  label,
  value,
  unit,
  hint,
  tone = "cyan",
  delta,
}: {
  label: string;
  value: ReactNode;
  unit?: string;
  hint?: string;
  tone?: "cyan" | "violet" | "green" | "amber" | "red";
  delta?: { text: string; good: boolean | null };
}) {
  const tones = {
    cyan: "from-cyan-400/20 text-cyan-300",
    violet: "from-violet-400/20 text-violet-300",
    green: "from-emerald-400/20 text-emerald-300",
    amber: "from-amber-400/20 text-amber-300",
    red: "from-rose-400/20 text-rose-300",
  };
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className={clsx("relative overflow-hidden rounded-xl border border-white/[0.08] bg-gradient-to-br to-transparent p-3.5", tones[tone].split(" ")[0])}
      title={hint}
    >
      <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">{label}</div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className={clsx("font-mono text-2xl font-semibold", tones[tone].split(" ")[1])}>{value}</span>
        {unit && <span className="text-xs text-slate-400">{unit}</span>}
      </div>
      {delta && (
        <div
          className={clsx(
            "mt-1 text-xs font-semibold",
            delta.good === null ? "text-slate-400" : delta.good ? "text-emerald-400" : "text-rose-400",
          )}
        >
          {delta.text}
        </div>
      )}
    </motion.div>
  );
}

export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  size = "sm",
}: {
  options: { value: T; label: ReactNode }[];
  value: T;
  onChange: (v: T) => void;
  size?: "sm" | "md";
}) {
  return (
    <div className="inline-flex rounded-xl border border-white/10 bg-ink-950/60 p-1">
      {options.map((o) => (
        <button
          key={String(o.value)}
          onClick={() => onChange(o.value)}
          className={clsx(
            "relative rounded-lg font-medium transition-colors",
            size === "sm" ? "px-2.5 py-1 text-xs" : "px-4 py-2 text-sm",
            value === o.value ? "text-ink-950" : "text-slate-300 hover:text-white",
          )}
        >
          {value === o.value && (
            <motion.span layoutId={`seg-${options.map((x) => x.value).join("-")}`} className="absolute inset-0 rounded-lg bg-gradient-to-r from-neon-cyan to-neon-violet" />
          )}
          <span className="relative">{o.label}</span>
        </button>
      ))}
    </div>
  );
}

export function Toggle({ on, onChange, label, color = "#22d3ee", ariaLabel }: { on: boolean; onChange: (v: boolean) => void; label: string; color?: string; ariaLabel?: string }) {
  return (
    <button role="switch" aria-checked={on} aria-label={ariaLabel ?? (label || undefined)} onClick={() => onChange(!on)} className="flex w-full items-center justify-between gap-3 rounded-lg px-2 py-1.5 text-sm hover:bg-white/5">
      <span className="flex items-center gap-2 text-slate-300">
        <span className="h-2.5 w-2.5 rounded-full" style={{ background: color, boxShadow: on ? `0 0 10px ${color}` : "none", opacity: on ? 1 : 0.3 }} />
        {label}
      </span>
      <span className={clsx("relative h-5 w-9 rounded-full transition-colors", on ? "bg-neon-cyan/80" : "bg-white/15")}>
        <span className={clsx("absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all", on ? "left-[18px]" : "left-0.5")} />
      </span>
    </button>
  );
}

export function Badge({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "cyan" | "violet" | "green" | "amber" | "red" }) {
  const t = {
    slate: "bg-white/5 text-slate-300 border-white/10",
    cyan: "bg-cyan-400/10 text-cyan-300 border-cyan-400/20",
    violet: "bg-violet-400/10 text-violet-300 border-violet-400/20",
    green: "bg-emerald-400/10 text-emerald-300 border-emerald-400/20",
    amber: "bg-amber-400/10 text-amber-300 border-amber-400/20",
    red: "bg-rose-400/10 text-rose-300 border-rose-400/20",
  }[tone];
  return <span className={clsx("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium", t)}>{children}</span>;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 text-sm text-slate-400">
      <span className="h-5 w-5 animate-spin rounded-full border-2 border-white/10 border-t-neon-cyan" />
      {label}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  return (
    <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
      {error instanceof Error ? error.message : String(error)}
    </div>
  );
}

export function ProvenanceNote({ className = "" }: { className?: string }) {
  const { observed, label } = useDemandSource();
  if (observed)
    return (
      <p className={clsx("text-[11px] leading-relaxed text-slate-500", className)}>
        Road network © OpenStreetMap contributors (ODbL). Traffic demand is <b className="text-slate-400">estimated from real detector
        counts</b> (Ayuntamiento de Madrid open data, CC BY 4.0) and not yet calibrated. Every speed, queue and delay shown is a{" "}
        <b className="text-slate-400">SUMO simulation output</b>, not an observation of real traffic in {label}.
      </p>
    );
  return (
    <p className={clsx("text-[11px] leading-relaxed text-slate-500", className)}>
      Road network © OpenStreetMap contributors (ODbL). Traffic demand is <b className="text-slate-400">synthetic</b> (seeded
      random trips). Every speed, queue and delay shown is a <b className="text-slate-400">SUMO simulation output</b>, not an
      observation of real traffic in {label || "Greater Noida"}.
    </p>
  );
}
