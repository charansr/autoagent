import { toFailure, type Failure } from "@autoagent/shared/client";
import type { ApiResult } from "@autoagent/shared/types";
import { useCallback, useEffect, useState } from "react";

/** Load something from the API: `data` once it arrives, `failure` if it didn't. `load` must be
 *  stable (useCallback) because it is what triggers a reload when it changes. */
export function useLoad<T>(load: () => Promise<ApiResult<T>>) {
  const [state, setState] = useState<{ data?: T; failure?: Failure }>({});
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stale = false; // a slow earlier request must not overwrite a newer one
    void load().then((r) => {
      if (!stale) setState(r.ok ? { data: r.data } : { failure: toFailure(r) });
    });
    return () => {
      stale = true;
    };
  }, [load, attempt]);

  const retry = useCallback(() => {
    setState({});
    setAttempt((n) => n + 1);
  }, []);
  return { ...state, retry };
}
