import preset from "@autoagent/shared/tailwind-preset";

export default {
  presets: [preset],
  content: ["./index.html", "./src/**/*.{ts,tsx}", "../packages/shared/src/**/*.{ts,tsx}"],
};
