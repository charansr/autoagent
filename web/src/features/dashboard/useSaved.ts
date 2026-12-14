import { toFailure, useClient, type Failure } from "@autoagent/shared/client";
import { useCallback, useEffect, useState } from "react";
import type { Item } from "./sort";

/** The saved cars, loaded a page at a time (the API paginates by cursor). */
export function useSaved() {
  const client = useClient();
  const [items, setItems] = useState<Item[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);

  const load = useCallback(
    async (from?: string) => {
      const r = await client.saved(from);
      if (!r.ok) return setFailure(toFailure(r));
      setFailure(null);
      // Merging by id makes a repeated request (React strict mode, double click) harmless.
      setItems((old) => [...new Map([...(from ? (old ?? []) : []), ...r.data.items].map((i) => [i.id, i])).values()]);
      setCursor(r.data.next_cursor);
    },
    [client],
  );

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetch-on-mount; setState only runs after awaits
    void load();
  }, [load]);

  const remove = useCallback(
    async (id: string) => {
      const r = await client.unsave(id);
      if (r.ok) setItems((old) => old?.filter((i) => i.id !== id) ?? null);
      else setFailure(toFailure(r));
    },
    [client],
  );

  return { items, failure, remove, retry: () => void load(), more: cursor ? () => void load(cursor) : null };
}
