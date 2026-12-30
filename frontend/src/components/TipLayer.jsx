// D-200: برچسب کوچکِ کنار هر چیزی که data-tip دارد (۱۰-۱ نام بخش در منوی جمع‌شده، ۱۰-۷ توضیح وضعیت)؛
// با position: fixed تا قاب‌های overflow (مثل منوی جمع‌شده) آن را نبرند.
import { useEffect, useState } from "react";

export default function TipLayer() {
  const [tip, setTip] = useState(null);
  useEffect(() => {
    let cur = null;
    const show = (el) => {
      const text = el.getAttribute("data-tip");
      if (!text) return;
      const z = parseFloat(document.documentElement.style.zoom) || 1;  // D-128: بزرگ‌نمایی خودکار صفحه
      const b = el.getBoundingClientRect();
      const r = { left: b.left / z, top: b.top / z, width: b.width / z, height: b.height / z };
      const side = el.getAttribute("data-tip-side") || "top";
      setTip({ text, side, x: side === "left" ? r.left - 10 : r.left + r.width / 2, y: side === "left" ? r.top + r.height / 2 : r.top - 8 });
    };
    const over = (e) => {
      const el = e.target.closest?.("[data-tip]");
      if (el === cur) return;
      cur = el;
      if (el) show(el); else setTip(null);
    };
    const hide = () => { cur = null; setTip(null); };
    document.addEventListener("mouseover", over);
    document.addEventListener("focusin", over);
    window.addEventListener("scroll", hide, true);
    document.addEventListener("mousedown", hide);
    return () => {
      document.removeEventListener("mouseover", over);
      document.removeEventListener("focusin", over);
      window.removeEventListener("scroll", hide, true);
      document.removeEventListener("mousedown", hide);
    };
  }, []);
  if (!tip) return null;
  return <div className={`tip-layer tip-${tip.side}`} role="tooltip" style={{ left: tip.x, top: tip.y }}>{tip.text}</div>;
}
