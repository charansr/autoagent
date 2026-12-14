/** Listing URLs come from scraped pages, so only ever link to http(s). */
export const safeUrl = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : null);
