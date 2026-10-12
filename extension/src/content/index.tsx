import { createRoot } from "react-dom/client";
import { scrapeListing } from "../scrapers";
import { App } from "../sidebar/App";
import css from "../sidebar/styles.css?inline";

// Shadow DOM isolates the sidebar: the site's CSS can't reach in, ours can't leak out.
function mount() {
  if (document.getElementById("autoagent-root")) return;
  const host = document.createElement("div");
  host.id = "autoagent-root";
  const shadow = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = css;
  const container = document.createElement("div");
  shadow.append(style, container);
  document.body.append(host);
  createRoot(container).render(<App scrape={scrapeListing(document, new URL(location.href))} />);
}

// Cars.com hydrates client-side; wait until the price row exists (or give up after 8s and let the
// scraper report "unreadable"). Craigslist is server-rendered so this resolves immediately.
function whenReady() {
  const ready = () => !!document.querySelector("#titletextonly, .price-mileage-row");
  if (ready()) return mount();
  const obs = new MutationObserver(() => ready() && (obs.disconnect(), mount()));
  obs.observe(document.documentElement, { childList: true, subtree: true });
  setTimeout(() => (obs.disconnect(), mount()), 8000);
}
whenReady();
