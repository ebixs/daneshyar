import { STATUS_BADGE } from "../lib/format.js";
// D-198: ذره‌بینِ همیشه‌پیدا در همه‌ی صفحه‌ها. موس که رویش برود (یا کلیک، یا Ctrl+K) کادر کوچکی کنارش باز می‌شود؛
// با نام، کد ملی، کد موسسه، کد قبلی، تلفن یا شماره‌ی پیگیری جستجو می‌کند و پرونده را مستقیم باز می‌کند.
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import Icon from "./Icon.jsx";
import { api } from "../lib/api.js";
import { CASE_STATUS, faDigits, levelLabel } from "../lib/format.js";

const CASE_BADGE = STATUS_BADGE;

// هر ردیف نتیجه = یک جای قابل باز کردن (پرونده، یا ردیف سنجشِ کسی که پرونده ندارد)
function targets(groups) {
  const out = [];
  for (const g of groups) {
    const cases = g.places.filter((p) => p.kind === "case");
    if (cases.length) {
      for (const c of cases) out.push({ key: `c${c.case_id}`, name: g.name, nid: g.national_id, to: `/cases/${c.case_id}`,
        badge: CASE_BADGE[c.status] || "gray", label: `${levelLabel(c.level)} · ${CASE_STATUS[c.status] || c.status}`, code: c.code });
      continue;
    }
    const s = g.places.find((p) => p.kind === "sanjesh");
    if (s) out.push({ key: `s${s.entry_id}`, name: g.name, nid: g.national_id, to: `/sanjesh?period=${s.period_id}&focus=${s.entry_id}`,
      badge: "yellow", label: `سنجش ${faDigits(s.period_title || "")}`, code: null });
  }
  return out.slice(0, 8);
}

export default function QuickSearch() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState(0);
  const [scrolling, setScrolling] = useState(false);
  const input = useRef(null);
  const closeT = useRef(null);

  const show = () => { clearTimeout(closeT.current); setOpen(true); setTimeout(() => input.current?.focus(), 30); };
  // موس بیرون رفت: اگر چیزی تایپ نشده، کمی بعد بسته شود (تا با لرزش دست بسته نشود)
  const leave = () => { clearTimeout(closeT.current); closeT.current = setTimeout(() => { if (!input.current?.value) setOpen(false); }, 450); };
  const close = () => { setOpen(false); setQ(""); setRows([]); input.current?.blur(); };

  // هنگام اسکرول کوچک و کم‌رنگ می‌شود تا روی محتوا مزاحم نباشد؛ بعد برمی‌گردد
  useEffect(() => {
    let t;
    const on = () => { setScrolling(true); clearTimeout(t); t = setTimeout(() => setScrolling(false), 700); };
    window.addEventListener("scroll", on, { passive: true, capture: true });
    return () => { clearTimeout(t); window.removeEventListener("scroll", on, { capture: true }); };
  }, []);

  useEffect(() => {
    const key = (e) => {
      if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K" || e.key === "ک")) { e.preventDefault(); show(); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  useEffect(() => {
    const t = q.trim();
    if (t.length < 2) { setRows([]); return undefined; }
    setBusy(true);
    const h = setTimeout(() => {
      api.get("/cases/whereis", { q: t }).then((g) => { setRows(targets(g || [])); setSel(0); }).catch(() => setRows([])).finally(() => setBusy(false));
    }, 300);
    return () => clearTimeout(h);
  }, [q]);

  const go = (r) => { if (r) { navigate(r.to); close(); } };
  const onKey = (e) => {
    if (e.key === "Escape") close();
    else if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, rows.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
    else if (e.key === "Enter") { e.preventDefault(); go(rows[sel]); }
  };

  return (
    <div className={"qsearch no-print" + (open ? " open" : "") + (scrolling && !open ? " scrolling" : "")} onMouseEnter={show} onMouseLeave={leave}>
      <button className="qsearch-btn" onClick={() => (open ? close() : show())} aria-label="جستجوی سریع پرونده (Ctrl+K)" aria-expanded={open} title="جستجوی سریع (Ctrl+K)">
        <Icon name="search" size={23} />
      </button>
      {open && (
        <div className="qsearch-box" role="search">
          <input ref={input} className="input" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} onFocus={() => clearTimeout(closeT.current)}
            onBlur={() => { if (!q) leave(); }} placeholder="نام، کد ملی، کد موسسه یا کد قبلی…" aria-label="جستجوی پرونده" />
          {q.trim().length >= 2 && (
            <ul className="qsearch-list" role="listbox">
              {busy && !rows.length && <li className="qsearch-empty">در حال جستجو…</li>}
              {!busy && !rows.length && <li className="qsearch-empty">چیزی پیدا نشد</li>}
              {rows.map((r, i) => (
                <li key={r.key} role="option" aria-selected={i === sel} onMouseEnter={() => setSel(i)} onMouseDown={(e) => { e.preventDefault(); go(r); }}>
                  <span className="qs-name">{r.name}</span>
                  <span className="qs-meta"><span className="ltr">{faDigits(r.code || r.nid || "")}</span><span className={`badge ${r.badge}`}>{r.label}</span></span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
