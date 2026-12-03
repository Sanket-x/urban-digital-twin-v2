/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "Consolas", "monospace"],
      },
      colors: {
        ink: { 950: "#05070d", 900: "#0a0e17", 850: "#0e1420", 800: "#121a29", 700: "#1b2638" },
        neon: { cyan: "#22d3ee", violet: "#a78bfa", green: "#34d399", amber: "#fbbf24", red: "#f43f5e" },
      },
      boxShadow: {
        glow: "0 0 24px rgba(34,211,238,0.25)",
        glowv: "0 0 24px rgba(167,139,250,0.25)",
      },
      keyframes: {
        pulseRing: { "0%": { transform: "scale(0.8)", opacity: "0.9" }, "100%": { transform: "scale(2.2)", opacity: "0" } },
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
      },
      animation: {
        pulseRing: "pulseRing 1.8s ease-out infinite",
        shimmer: "shimmer 2.5s linear infinite",
      },
    },
  },
  plugins: [],
};
