// The design tokens both surfaces share. The idea: a used-car window sticker. Title-document navy,
// interstate blue for actions, Overpass (drawn from US highway-sign lettering) for type.
export default {
  theme: {
    extend: {
      colors: {
        ink: "#14213d",
        muted: "#56627a",
        ground: "#eceff3",
        paper: "#ffffff",
        line: "#cfd6df",
        signal: { DEFAULT: "#1f54d8", dark: "#173f9f", soft: "#e8eefc" },
        good: { DEFAULT: "#12673f", soft: "#e2f2e9" },
        fair: { DEFAULT: "#725200", soft: "#fdefbe" },
        poor: { DEFAULT: "#a3400a", soft: "#fde5d4" },
        bad: { DEFAULT: "#a81f17", soft: "#fbdfdd" },
      },
      fontFamily: { sans: ['"Overpass Variable"', "Overpass", "system-ui", "sans-serif"] },
      borderRadius: { DEFAULT: "4px", md: "6px" },
    },
  },
};
