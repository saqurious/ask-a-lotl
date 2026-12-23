import { useEffect, useState } from "react";

/** State that survives a refresh. Stands in for the database, which is not built yet. */
export function useStored<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = localStorage.getItem(`lotl.${key}`);
      return saved === null ? initial : (JSON.parse(saved) as T);
    } catch {
      return initial;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(`lotl.${key}`, JSON.stringify(value));
    } catch {
      // Storage can be full or blocked; the app still works without it.
    }
  }, [key, value]);
  return [value, setValue] as const;
}
