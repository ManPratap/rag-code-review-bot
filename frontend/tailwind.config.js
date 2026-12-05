/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        base: "#0B0E14",
        panel: "#12161F",
        panel2: "#181D28",
        line: "#232A38",
        ink: "#E6E8EB",
        muted: "#8B93A1",
        brand: "#5B8DEF",
        high: "#E5484D",
        medium: "#F5A623",
        low: "#3FB950",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
}
