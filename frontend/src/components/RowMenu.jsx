import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Icon from "./Icon.jsx";
import { currentZoom } from "../lib/autoZoom.js";

// D-118: اقدامات انتهای هر ردیف (انتقال به کنسلی‌ها / راکد / حذف کامل) در یک منوی کشویی
// items: [{ label, icon, onClick, danger, title }] — فقط گزینه‌هایی که کاربر اجازه دارد
export default function RowMenu({ items, label = "اقدامات", name = "" }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState(null);
  const btn = useRef(null);
  const menu = useRef(null);
  const list = (items || []).filter(Boolean);

  const place = () => {
    if (!btn.current) return;
    // D-128: با بزرگ‌نمایی خودکار صفحه، مختصات دیده‌شده بر zoom تقسیم می‌شود
    const z = currentZoom();
    const b = btn.current.getBoundingClientRect();
    const r = { top: b.top / z, bottom: b.bottom / z, right: b.right / z };
    const vw = window.innerWidth / z;
    const vh = window.innerHeight / z;
    const h = menu.current?.offsetHeight || 40 * list.length + 12;
    const w = menu.current?.offsetWidth || 200;
    const below = vh - r.bottom > h + 8;
    // لبه‌ی راست منو زیر لبه‌ی راست دکمه (RTL)، ولی هیچ‌وقت بیرون از صفحه
    const left = Math.min(Math.max(8, r.right - w), vw - w - 8);
    setPos({ top: below ? r.bottom + 4 : Math.max(8, r.top - h - 4), left });
  };
  useLayoutEffect(() => { if (open) place(); }, [open, list.length]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => {
      if (menu.current?.contains(e.target) || btn.current?.contains(e.target)) return;
      setOpen(false);
    };
    const esc = (e) => { if (e.key === "Escape") { setOpen(false); btn.current?.focus(); } };
    // با اسکرول صفحه/جدول منو همراه دکمه جابه‌جا می‌شود (بسته نمی‌شود)
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [open]);

  useEffect(() => { if (open && pos) menu.current?.querySelector("button")?.focus(); }, [open, pos]);

  if (!list.length) return null;
  const onKey = (e) => {
    const btns = [...(menu.current?.querySelectorAll("button") || [])];
    const i = btns.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); btns[(i + 1) % btns.length]?.focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length]?.focus(); }
  };
  return (
    <>
      <button ref={btn} type="button" className="btn sm outline row-menu-btn" aria-haspopup="menu" aria-expanded={open}
        aria-label={`${label}${name ? ` ${name}` : ""}`} onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}>
        <Icon name="more" size={16} /><span className="act-label">{label}</span><Icon name="chevronDown" size={14} />
      </button>
      {open && (
        <div ref={menu} role="menu" className="row-menu" onKeyDown={onKey} onClick={(e) => e.stopPropagation()}
          style={{ position: "fixed", top: pos?.top ?? -9999, left: pos?.left ?? 0, visibility: pos ? "visible" : "hidden" }}>
          {list.map((it) => (
            <button key={it.label} type="button" role="menuitem" title={it.title} className={"row-menu-item" + (it.danger ? " danger" : "")}
              onClick={() => { setOpen(false); it.onClick(); }}>
              {it.icon && <Icon name={it.icon} size={16} />}{it.label}
            </button>
          ))}
        </div>
      )}
    </>
  );
}
