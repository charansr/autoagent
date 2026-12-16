/** Host-permission origins for the manifest. Dev may fall back to localhost; a production build must
 *  not silently ship pointing at localhost, so missing values fail the build. */
export function resolveOrigins(env: Record<string, string | undefined>, mode: string) {
  if (mode === "production") {
    for (const k of ["VITE_API_ORIGIN", "VITE_SUPABASE_URL"]) if (!env[k]) throw new Error(`${k} must be set for a production build`);
  }
  return {
    apiOrigin: env.VITE_API_ORIGIN ?? "http://localhost:8000",
    supabaseOrigin: env.VITE_SUPABASE_URL ? new URL(env.VITE_SUPABASE_URL).origin : "https://*.supabase.co",
  };
}
