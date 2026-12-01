import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/app/**/*.{ts,tsx}",
    "./src/components/**/*.{ts,tsx}",
    "./src/lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#F7F6F2",
        surface: "#FFFFFF",
        "surface-muted": "#FBFAF7",
        ink: "#101720",
        "ink-soft": "#34404C",
        muted: "#6D7783",
        "muted-soft": "#98A1AA",
        line: "#E9E5DC",
        "line-strong": "#DED9CE",
        coral: {
          DEFAULT: "#F26B3A",
          50: "#FEF1EB",
          100: "#FDE3D6",
          200: "#FBC7AF",
          300: "#F8A17D",
          400: "#F58355",
          500: "#F26B3A",
          600: "#D95325",
          700: "#B6401D",
        },
        teal: {
          DEFAULT: "#0E4B57",
          50: "#EAF4F4",
          100: "#D3E9E9",
          200: "#A7D3D4",
          300: "#6FB2B5",
          400: "#3C8D93",
          500: "#17707F",
          600: "#0E4B57",
          700: "#0A3A43",
          800: "#072B31",
        },
        mint: "#2FBF71",
        amber: "#F2A93B",
        danger: "#E5484D",
        violet: "#7C5CFC",
        sky: "#3B9AE1",
      },
      borderRadius: {
        xl: "0.9rem",
        "2xl": "1.15rem",
        "3xl": "1.5rem",
      },
      boxShadow: {
        card: "0 1px 2px rgba(16,23,32,0.04), 0 10px 30px rgba(16,23,32,0.045)",
        lift: "0 2px 4px rgba(16,23,32,0.05), 0 18px 40px rgba(16,23,32,0.08)",
        inset: "inset 0 1px 0 rgba(255,255,255,0.65)",
      },
      fontFamily: {
        sans: ["Inter Variable", "Inter", "Segoe UI", "system-ui", "sans-serif"],
        display: ["Manrope Variable", "Manrope", "Inter Variable", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "Cascadia Code", "SFMono-Regular", "Consolas", "monospace"],
      },
      fontSize: {
        "2xs": ["10px", { lineHeight: "14px", letterSpacing: "0.08em" }],
        "3xs": ["9px", { lineHeight: "12px", letterSpacing: "0.1em" }],
      },
      keyframes: {
        shimmer: {
          "0%": { backgroundPosition: "-700px 0" },
          "100%": { backgroundPosition: "700px 0" },
        },
        float: {
          "0%, 100%": { transform: "translateY(0)" },
          "50%": { transform: "translateY(-6px)" },
        },
        pulseRing: {
          "0%": { transform: "scale(0.85)", opacity: "0.7" },
          "70%": { transform: "scale(1.6)", opacity: "0" },
          "100%": { transform: "scale(1.6)", opacity: "0" },
        },
        drawLine: {
          from: { strokeDashoffset: "1000" },
          to: { strokeDashoffset: "0" },
        },
        marquee: {
          from: { transform: "translateX(0)" },
          to: { transform: "translateX(-50%)" },
        },
        rise: {
          from: { opacity: "0", transform: "translateY(10px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        blink: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.25" },
        },
        scan: {
          "0%": { transform: "translateY(-100%)" },
          "100%": { transform: "translateY(400%)" },
        },
      },
      animation: {
        shimmer: "shimmer 1.6s linear infinite",
        float: "float 5s ease-in-out infinite",
        "pulse-ring": "pulseRing 1.8s cubic-bezier(0.2, 0.6, 0.4, 1) infinite",
        "draw-line": "drawLine 1.4s ease-out forwards",
        marquee: "marquee 28s linear infinite",
        rise: "rise 0.35s ease-out both",
        blink: "blink 1.4s ease-in-out infinite",
        scan: "scan 2.4s linear infinite",
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};

export default config;
