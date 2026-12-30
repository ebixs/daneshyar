// D-146: آمار هر لیست سنجش — فشرده و خوانا: نرخ قبولی، ثبت‌نام، نتیجه‌ها، و به تفکیک مقطع / نظام / دانشگاه.
// هر میله: طول = تعداد ثبت‌نام (آبی روشن)، بخش پررنگ = قبول‌شده‌ها. «هردو» در هر نظام جدا شمرده می‌شود.
import { useState } from "react";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { faNum, levelLabel } from "../lib/format.js";

const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);
const KEY = "sanjesh_stats_open";
const TOTAL_FILL = "color-mix(in srgb, var(--blue) 28%, white)";  // ثبت‌نام: آبیِ کم‌رنگ ولی دیدنی

function Bars({ title, rows, label }) {
  const max = Math.max(1, ...rows.map((r) => r.total));
  return (
    <div style={{ minWidth: 0 }}>
      <div className="muted" style={{ fontSize: 12, fontWeight: 700, marginBottom: 6 }}>{title}</div>
      <div style={{ display: "grid", gap: 5 }}>
        {rows.map((r) => {
          const decided = r.passed + r.failed;
          const tip = `${label(r.key)}: ${faNum(r.total)} ثبت‌نام · ${faNum(r.passed)} قبول · ${faNum(r.failed)} رد · ${faNum(r.total - decided)} بدون نتیجه`;
          return (
            <div key={r.key} title={tip} style={{ display: "grid", gridTemplateColumns: "minmax(70px, 34%) 1fr auto", gap: 8, alignItems: "center", fontSize: 12 }}>
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{label(r.key)}</span>
              <span style={{ display: "flex", height: 10, background: "var(--ground)", borderRadius: 4, overflow: "hidden" }}>{/* از راست (کنار نام) شروع می‌شود */}
                <span style={{ display: "flex", height: "100%", width: `${(100 * r.total) / max}%`, background: TOTAL_FILL, borderRadius: 4 }}>
                  <span style={{ width: `${pct(r.passed, r.total)}%`, background: "var(--blue)", borderRadius: 4 }} />
                </span>
              </span>
              <span style={{ whiteSpace: "nowrap", color: "var(--ink-2)" }}>
                {faNum(r.total)}<span className="muted"> · قبول {faNum(r.passed)}{decided ? ` (${faNum(pct(r.passed, decided))}٪)` : ""}</span>
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function SanjeshStats({ periodId, reloadKey }) {
  const st = useApi(() => api.get(`/sanjesh/periods/${periodId}/stats`), [periodId, reloadKey]);
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(KEY) !== "0"; } catch { return true; } });
  const toggle = (e) => {
    const v = e.currentTarget.open;
    setOpen(v);
    try { localStorage.setItem(KEY, v ? "1" : "0"); } catch { /* ignore */ }
  };
  const s = st.data;
  if (!s) return null;
  const R = s.results;
  const seg = [["قبول", R.passed, "var(--green)"], ["رد (غیرمجاز / مردود)", R.failed, "var(--red)"], ["بدون نتیجه", R.pending, "var(--line-2)"]];
  return (
    <details className="card" open={open} onToggle={toggle} style={{ gap: 12 }} aria-label="آمار این لیست سنجش">
      <summary style={{ cursor: "pointer", display: "flex", gap: 14, alignItems: "baseline", flexWrap: "wrap", listStyle: "revert" }}>
        <strong style={{ fontSize: 15 }}>آمار این لیست</strong>
        <span><strong style={{ fontSize: 20, color: "var(--green)" }}>{s.pass_rate === null ? "—" : `${faNum(s.pass_rate)}٪`}</strong> <span className="muted" style={{ fontSize: 12 }}>نرخ قبولی</span></span>
        <span className="muted" style={{ fontSize: 13 }}>
          {faNum(s.total)} داوطلب · {faNum(R.passed)} قبول · {faNum(R.failed)} رد · {faNum(R.pending)} بدون نتیجه · {faNum(s.transferred)} منتقل به خدمات
        </span>
      </summary>

      {/* نتیجه: یک میله‌ی ۱۰۰٪ */}
      <div>
        <div style={{ display: "flex", height: 14, gap: 2, borderRadius: 4, overflow: "hidden" }} role="img"
          aria-label={seg.map(([l, n]) => `${l} ${n}`).join("، ")}>
          {seg.filter(([, n]) => n > 0).map(([l, n, c]) => (
            <span key={l} title={`${l}: ${faNum(n)} (${faNum(pct(n, s.total))}٪)`} style={{ flex: n, background: c }} />
          ))}
          {!s.total && <span style={{ flex: 1, background: "var(--ground)" }} />}
        </div>
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 12, marginTop: 6 }}>
          {seg.map(([l, n, c]) => (
            <span key={l} style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
              <span style={{ width: 10, height: 10, borderRadius: 3, background: c }} aria-hidden="true" />{l}: <strong>{faNum(n)}</strong>
              <span className="muted">({faNum(pct(n, s.total))}٪)</span>
            </span>
          ))}
        </div>
      </div>

      {/* ثبت‌نام */}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", fontSize: 12 }}>
        <span className="badge green">ثبت‌نام انجام شد {faNum(s.registration["انجام_شد"] || 0)}</span>
        <span className="badge yellow">در انتظار ثبت‌نام {faNum(s.registration["در_انتظار"] || 0)}</span>
        <span className="badge">کنسل کرده {faNum(s.registration["کنسل_کرده"] || 0)}</span>
        {s.withdrawn.cancel > 0 && <span className="badge red">رفته به کنسلی‌ها {faNum(s.withdrawn.cancel)}</span>}
        {s.withdrawn.dormant > 0 && <span className="badge">راکد {faNum(s.withdrawn.dormant)}</span>}
        {s.moved > 0 && <span className="badge" title="در آمار این لیست شمرده نمی‌شوند">رفته به سنجش بعدی {faNum(s.moved)}</span>}
        {s.both_systems > 0 && <span className="badge blue">ثبت‌نام در هر دو نظام {faNum(s.both_systems)}</span>}
      </div>

      <div style={{ display: "grid", gap: 18, gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
        <Bars title="مقطع" rows={s.by_level} label={(k) => levelLabel(k)} />
        <Bars title={s.both_systems ? "نظام آموزشی («هردو» در هر نظام جدا)" : "نظام آموزشی"} rows={s.by_system} label={(k) => k} />
        <Bars title="دانشگاه (قبولی یا انتخابی)" rows={s.by_university} label={(k) => k} />
      </div>
      <div className="muted" style={{ fontSize: 11, display: "flex", gap: 12, flexWrap: "wrap" }}>
        <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: TOTAL_FILL, verticalAlign: "middle" }} /> ثبت‌نام</span>
        <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: "var(--blue)", verticalAlign: "middle" }} /> قبول‌شده</span>
        <span>درصد = قبول از کسانی که نتیجه‌شان آمده</span>
      </div>
    </details>
  );
}
