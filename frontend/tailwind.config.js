/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        tomato: {
          50: "#fff1f2",
          100: "#ffe4e6",
          500: "#E23744",
          600: "#CB202D",
          700: "#a81824",
        },
        warm: {
          500: "#FF6B35",
          600: "#E85A26",
        },
        charcoal: {
          800: "#24242E",
          900: "#1C1C24",
          950: "#131318",
        },
      },
    },
  },
  plugins: [],
};
