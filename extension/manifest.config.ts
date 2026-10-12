import { defineManifest } from "@crxjs/vite-plugin";

// API origin is a build-time value: dev talks to localhost, prod to the Railway URL.
const apiOrigin = process.env.VITE_API_ORIGIN ?? "http://localhost:8000";

export default defineManifest({
  manifest_version: 3,
  name: "AutoAgent",
  version: "0.1.0",
  description: "Deal score, risk score and true monthly cost on used-car listings.",
  action: { default_popup: "src/popup/index.html" },
  background: { service_worker: "src/background/service_worker.ts", type: "module" },
  permissions: ["storage"],
  // The service worker makes every API call; host permission lets it skip CORS.
  host_permissions: [`${apiOrigin}/*`, "https://*.supabase.co/*"],
  content_scripts: [
    {
      // Craigslist listing URLs: legacy https://<city>.craigslist.org/<area>/cto/d/<slug>/<id>.html
      // and the current https://www.craigslist.org/view/d/<slug>/<id>. One entry for all sites:
      // CRXJS builds one web_accessible_resources rule per script, so splitting it would leave
      // the second site unable to load the bundle.
      matches: [
        "https://*.craigslist.org/*/d/*",
        "https://*.craigslist.org/view/d/*",
        "https://www.cars.com/vehicledetail/*",
      ],
      js: ["src/content/index.tsx"],
    },
  ],
});
