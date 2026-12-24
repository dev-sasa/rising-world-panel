/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: { extend: { colors: { accent: { DEFAULT: "#22c55e", dark: "#16a34a" } } } },
  plugins: [],
};
