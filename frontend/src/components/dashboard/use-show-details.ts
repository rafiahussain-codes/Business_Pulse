import { useRef } from "react";

/** On a phone the details sit below the list, so picking an item scrolls to them. */
export function useShowDetails() {
  const detailsRef = useRef<HTMLDivElement>(null);

  function showDetails() {
    if (window.matchMedia("(min-width: 64rem)").matches) return;
    requestAnimationFrame(() => detailsRef.current?.scrollIntoView({ block: "start" }));
  }

  return { detailsRef, showDetails };
}
