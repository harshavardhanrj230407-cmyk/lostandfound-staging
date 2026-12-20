import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eef6ff",
          100: "#d9ebff",
          500: "#1d6fe8",
          600: "#1456c4",
          700: "#11439c",
          900: "#0b2454",
        },
      },
    },
  },
  plugins: [],
};

export default config;
