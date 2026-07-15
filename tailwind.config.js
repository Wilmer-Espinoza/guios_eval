/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./apps/**/templates/**/*.html",
    "./static/js/**/*.js",
  ],
  theme: {
    extend: {
      colors: {
        guios: {
          navy: "#1E3A5F",
          blue: "#2E6FD8",
          "soft-blue": "#EAF2FF",
          bg: "#F5F7FA",
          text: "#1F2937",
          muted: "#6B7280",
          mint: "#A8E6CF",
          beige: "#D4B182",
        },
      },
      boxShadow: {
        card: "0 8px 30px rgba(30, 58, 95, 0.055)",
        soft: "0 8px 20px rgba(46, 111, 216, 0.20)",
        dropdown: "0 20px 45px rgba(15, 23, 42, 0.14)",
      },
    },
  },
  plugins: [],
};
