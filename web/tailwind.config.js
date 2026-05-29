/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bg: "#0e1117",
        panel: "#161b22",
        border: "#30363d",
        text: "#e6edf3",
        muted: "#8b949e",
        accent: "#3b82f6",
        accentSoft: "rgba(59,130,246,0.15)",
        success: "#2ecc71",
        danger: "#ff6b6b",
      },
    },
  },
  plugins: [],
};
