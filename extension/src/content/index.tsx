import { createRoot } from "react-dom/client";
import { scrapeListing, type ScrapeResult } from "../scrapers";
import { App } from "../sidebar/App";
import css from "../sidebar/styles.css?inline";

const scrape = () => scrapeListing(document, new URL(location.href));

// Shadow DOM isolates the sidebar: the site's CSS can't reach in, ours can't leak out.
function mount(result: ScrapeResult) {
  if (document.getElementById("autoagent-root")) return;
  const host = document.createElement("div");
  host.id = "autoagent-root";
  const shadow = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = css;
  const container = document.createElement("div");
  shadow.append(style, container);
  document.body.append(host);
  createRoot(container).render(<App scrape={result} />);
}

// Cars.com hydrates client-side: the price row exists before its text does (the live e2e caught
// "price not found"). So wait until a scrape actually succeeds, re-trying (debounced) as the DOM
// changes, and after 8s mount anyway so the sidebar can say why it couldn't read the page.
// Craigslist is server-rendered, so the first attempt succeeds.
function whenReady() {
  const first = scrape();
  if (first.ok) return mount(first);
  let timer: ReturnType<typeof setTimeout> | undefined;
  const obs = new MutationObserver(() => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const r = scrape();
      if (!r.ok) return;
      obs.disconnect();
      mount(r);
    }, 150);
  });
  obs.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  setTimeout(() => {
    obs.disconnect();
    mount(scrape());
  }, 8000);
}
whenReady();
