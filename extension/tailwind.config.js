import preset from "@autoagent/shared/tailwind-preset";

export default {
  presets: [preset],
  content: ["./src/**/*.{ts,tsx}", "../packages/shared/src/**/*.{ts,tsx}"],
};
