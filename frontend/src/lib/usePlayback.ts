import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Simulation-clock playback driven by requestAnimationFrame.
 * `speed` = simulated seconds per real second.
 */
export function usePlayback(tMin: number, tMax: number, opts: { autoplay?: boolean; speed?: number; loop?: boolean; maxFps?: number } = {}) {
  const [time, setTime] = useState(tMin);
  const [playing, setPlaying] = useState(opts.autoplay ?? false);
  const [speed, setSpeed] = useState(opts.speed ?? 30);
  const ref = useRef({ time: tMin, last: 0 });

  useEffect(() => {
    ref.current.time = Math.max(tMin, Math.min(ref.current.time, tMax));
    setTime(ref.current.time);
  }, [tMin, tMax]);

  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    ref.current.last = performance.now();
    const frameInterval = opts.maxFps ? 1000 / opts.maxFps : 0;
    let lastPaint = ref.current.last;
    const tick = (now: number) => {
      const dt = (now - ref.current.last) / 1000;
      ref.current.last = now;
      let t = ref.current.time + dt * speed;
      if (t >= tMax) {
        if (opts.loop) t = tMin;
        else {
          ref.current.time = tMax;
          setTime(tMax);
          setPlaying(false);
          return;
        }
      }
      ref.current.time = t;
      if (!frameInterval || now - lastPaint >= frameInterval - 1) {
        setTime(t);
        lastPaint = now;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, tMin, tMax, opts.loop, opts.maxFps]);

  const seek = useCallback(
    (t: number) => {
      ref.current.time = Math.max(tMin, Math.min(t, tMax));
      setTime(ref.current.time);
    },
    [tMin, tMax],
  );

  return { time, playing, setPlaying, speed, setSpeed, seek };
}
