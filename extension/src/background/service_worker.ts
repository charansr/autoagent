import { CHAT_PORT, type ChatStart, type WorkerRequest } from "../messaging";
import { createAuth } from "@autoagent/shared/auth";
import { createApi } from "@autoagent/shared/http";
import { chromeSessionStore } from "./store";

const auth = createAuth({
  fetch: (...a) => fetch(...a),
  store: chromeSessionStore(),
  supabaseUrl: import.meta.env.VITE_SUPABASE_URL,
  anonKey: import.meta.env.VITE_SUPABASE_ANON_KEY,
});
const api = createApi({ fetch: (...a) => fetch(...a), auth, origin: import.meta.env.VITE_API_ORIGIN });

chrome.runtime.onMessage.addListener((msg: WorkerRequest, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return false; // another extension
  // Credentials and sign-out are only for our own pages (popup); a content script shares a web page's trust level.
  const fromExtensionPage = !!sender.url?.startsWith("chrome-extension://");
  const run = async () => {
    if ((msg.type === "login" || msg.type === "logout") && !fromExtensionPage) return { ok: false, error: "Not allowed" };
    switch (msg.type) {
      case "api":
        return api.call(msg);
      case "login":
        return auth.login(msg.email, msg.password);
      case "logout":
        return auth.logout();
      case "auth_state":
        return auth.state();
    }
  };
  run()
    .then(reply)
    .catch((e: unknown) => reply({ ok: false, error: e instanceof Error ? e.message : String(e) }));
  return true; // keep the channel open for the async reply
});

// Copilot stream: a long-lived port, because one-shot messages can't carry many events.
// Closing the port (sidebar closed, tab navigated) aborts the upstream request.
chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== CHAT_PORT || port.sender?.id !== chrome.runtime.id) return;
  const abort = new AbortController();
  port.onDisconnect.addListener(() => abort.abort());
  port.onMessage.addListener((start: ChatStart) => {
    void api.chat(start, (e) => port.postMessage(e), abort.signal);
  });
});
