import { useEffect } from "react";

// D-130: بعد از رسیدن از «کلیک روی وضعیت»، ردیفِ همان نفر وسط صفحه می‌آید و چند لحظه پررنگ می‌شود.
export function useScrollToFocus(focusKey, ready) {
  useEffect(() => {
    if (!focusKey || !ready) return undefined;
    let tries = 0;
    let t;
    const go = () => {
      const row = document.querySelector("tr.row-focus");
      if (row) {
        row.scrollIntoView({ block: "center", behavior: "smooth" });
        row.querySelector("a, button")?.focus({ preventScroll: true });
      } else if (tries++ < 20) {
        t = setTimeout(go, 100);
      }
    };
    t = setTimeout(go, 80);
    return () => clearTimeout(t);
  }, [focusKey, ready]);
}
