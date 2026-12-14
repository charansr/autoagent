import type { Session, SessionStore } from "@autoagent/shared/auth";

/** chrome.storage.session is memory-only, extension-only, and cleared on browser restart. */
export function chromeSessionStore(): SessionStore {
  return {
    get: async () => ((await chrome.storage.session.get("session")).session as Session | undefined) ?? null,
    set: async (s) => (s ? chrome.storage.session.set({ session: s }) : chrome.storage.session.remove("session")),
  };
}
