import { useEffect, useState } from "react";

/** Is the API up? Asks /healthz, which costs nothing. */
export function useHealth() {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    let stopped = false;
    async function check() {
      const ok = await fetch("/healthz").then((r) => r.ok, () => false);
      if (!stopped) setOnline(ok);
    }
    void check();
    const timer = setInterval(check, 15000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, []);
  return online;
}
