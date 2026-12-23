import { useCallback, useState } from "react";

import { api, type Stored } from "../../api/client";

/** The saved explorations, as the server has them. Call refresh after anything that changes them. */
export function useSaved() {
  const [list, setList] = useState<Stored[]>([]);
  const [error, setError] = useState("");
  const refresh = useCallback(async () => {
    try {
      setList(await api.saved());
      setError("");
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, []);
  return { list, error, refresh };
}
