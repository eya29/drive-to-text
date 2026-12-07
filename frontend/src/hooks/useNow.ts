/** The current time, refreshed every second while `running`: drives an elapsed-time counter. */

import { useEffect, useState } from "react";

const TICK_MILLISECONDS = 1000;

export function useNow(running: boolean): number {
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      setNow(Date.now());
    }, TICK_MILLISECONDS);
    return () => {
      clearInterval(timer);
    };
  }, [running]);

  return now;
}
