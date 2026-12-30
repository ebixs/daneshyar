// D-199: نمودارهای داشبورد (۵-۱ کارهای امروز من، ۵-۳ روند، ۵-۴ وضعیت‌ها، ۵-۶ امسال/پارسال، ۵-۷ جذب کارشناس‌ها)
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { faDigits, faNum } from "../lib/format.js";

const TONE = { red: "var(--red)", yellow: "#C48A00", blue: "var(--blue)", gray: "#6B7785" };
const MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];

export function MyTasks({ tasks }) {
  return (
    <div className="tasks">
      {tasks.map((t) => (
        <Link key={t.key} to={t.to} className={"task" + (t.count ? "" : " zero")}>
          <span>{t.label}</span>
          <b style={{ background: TONE[t.tone] || "var(--blue)" }}>{t.count ? faNum(t.count) : "✓"}</b>
        </Link>
      ))}
    </div>
  );
}

// ۱۰-۶: با موس روی نمودار کوچک، نقطه‌ی هر ماه و عددش دیده می‌شود
function Spark({ values, color, labels }) {
  const mx = Math.max(...values), mn = Math.min(...values);
  const n = Math.max(values.length - 1, 1);
  // راست‌به‌چپ: قدیمی‌ترین ماه سمت راست
  const pt = values.map((y, i) => [100 - (i / n) * 100, 32 - ((y - mn) / (mx - mn || 1)) * 28]);
  const line = pt.map(([x, y]) => `${x},${y}`).join(" ");
  return (
    <span className="spark">
      <svg viewBox="0 0 100 36" preserveAspectRatio="none" aria-hidden="true">
        <polyline points={`100,36 ${line} 0,36`} fill={color} opacity=".10" stroke="none" />
        <polyline points={line} fill="none" stroke={color} strokeWidth="2.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      </svg>
      {pt.map(([x, y], i) => (
        <span key={i} className="sp-pt" style={{ left: `${x}%`, top: `${(y / 36) * 100}%`, "--c": color }} data-tip={`${labels?.[i] || ""}: ${faNum(values[i])}`} />
      ))}
    </span>
  );
}

export function TrendCards({ trend, months }) {
  const items = [
    ["پرونده‌ی تازه این ماه", trend.new_cases, "var(--blue)", true, "/cases"],
    ["ثبت در سنجش این ماه", trend.sanjesh, "#C48A00", true, "/sanjesh"],
    ["فارغ‌التحصیل این ماه", trend.graduated, "var(--green)", true, "/graduates"],
    ["کنسلی این ماه", trend.cancelled, "var(--red)", false, "/withdrawals"],
  ];
  return (
    <section className="grid-kpi" aria-label="روند ۶ ماه اخیر">
      {items.map(([label, v, color, upGood, to]) => {
        const now = v[v.length - 1] || 0, prev = v[v.length - 2] || 0, d = now - prev;
        const good = d === 0 ? null : (d > 0) === upGood;
        return (
          <Link key={label} to={to} className="card kpi trend" style={{ textDecoration: "none", color: "inherit", "--tc": color }}>
            <span className="label">{label}</span>
            <span className="value">{faNum(now)}</span>
            <span className="delta" style={{ color: good == null ? "var(--muted)" : good ? "var(--green)" : "var(--red)" }}>
              {d === 0 ? "بدون تغییر نسبت به ماه قبل" : `${faNum(Math.abs(d))}${d > 0 ? "+" : "−"} نسبت به ماه قبل`}
            </span>
            <Spark values={v} color={color} labels={months} />
          </Link>
        );
      })}
    </section>
  );
}

const ST = [
  ["ACTIVE", "در خدمت", "var(--blue)", "/cases?status=ACTIVE"],
  ["SANJESH", "در سنجش", "#F0B400", "/cases?status=SANJESH"],
  ["GRADUATED", "فارغ‌التحصیل", "var(--green)", "/graduates"],
  ["DORMANT", "راکد", "#8A96A1", "/dormant"],
  ["CANCELLED", "کنسلی / انصراف", "var(--red)", "/withdrawals"],
];
export function StatusDonut({ cases }) {
  const vals = { ACTIVE: cases.active, SANJESH: cases.in_sanjesh, GRADUATED: cases.graduated, DORMANT: cases.dormant || 0, CANCELLED: cases.cancelled || 0 };
  const tot = Object.values(vals).reduce((a, b) => a + b, 0);
  let acc = 0;
  const bg = tot ? `conic-gradient(${ST.map(([k, , c]) => { const f = acc; acc += (vals[k] / tot) * 100; return `${c} ${f}% ${acc}%`; }).join(",")})` : "var(--soft)";
  return (
    <div className="donut">
      <div className="donut-ring" style={{ background: bg }} role="img" aria-label={ST.map(([k, t]) => `${t} ${vals[k]}`).join("، ")}>
        <div><span><b style={{ fontSize: 26 }}>{faNum(tot)}</b><br /><small className="muted">پرونده</small></span></div>
      </div>
      <div className="legend">
        {ST.map(([k, t, c, to]) => (
          <Link key={k} to={to}><i style={{ background: c }} />{t}: <b>{faNum(vals[k])}</b>
            <span className="muted" style={{ fontSize: 12 }}>{tot ? `(${faDigits(Math.round((vals[k] * 100) / tot))}٪)` : ""}</span></Link>
        ))}
      </div>
    </div>
  );
}

// ۵-۶: خط امسال در برابر خط‌چین پارسال؛ پهنای واقعی کارت را می‌گیرد
export function YearsLine({ years, thisYear }) {
  const ref = useRef(null);
  const [w, setW] = useState(520);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(() => setW(Math.max(280, el.clientWidth)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const a = years[String(thisYear)] || [], b = years[String(thisYear - 1)] || [];
  const H = 220, top = 20, base = 180, pad = 34;
  const max = Math.max(1, ...a, ...b);
  const X = (i) => w - pad - i * ((w - 2 * pad) / 11);
  const Y = (v) => base - (v / max) * (base - top);
  const nowM = new Intl.DateTimeFormat("en-u-ca-persian", { month: "numeric" }).format(new Date());
  const lastIdx = Math.max(0, Number(String(nowM).replace(/\D/g, "")) - 1);
  const cur = a.slice(0, lastIdx + 1);
  return (
    <div ref={ref}>
      <svg viewBox={`0 0 ${w} ${H}`} width="100%" height={H} role="img"
        aria-label={`ثبت‌نام ماهانه ${thisYear}: ${cur.map((v, i) => `${MONTHS[i]} ${v}`).join("، ")}`}>
        {[0, 1, 2, 3].map((i) => <line key={i} x1={pad} x2={w - pad} y1={base - i * ((base - top) / 3)} y2={base - i * ((base - top) / 3)} stroke="var(--line)" />)}
        <polyline points={b.map((v, i) => `${X(i)},${Y(v)}`).join(" ")} fill="none" stroke="var(--muted)" strokeWidth="2" strokeDasharray="5 4" />
        <polyline points={cur.map((v, i) => `${X(i)},${Y(v)}`).join(" ")} fill="none" stroke="var(--blue)" strokeWidth="3" strokeLinejoin="round" />
        {cur.map((v, i) => <circle key={i} cx={X(i)} cy={Y(v)} r="4" fill="var(--blue)"><title>{`${MONTHS[i]}: ${v}`}</title></circle>)}
        {cur.length > 0 && <text x={X(cur.length - 1)} y={Y(cur[cur.length - 1]) - 10} textAnchor="middle" fontSize="13" fontWeight="800" fill="var(--ink)">{faDigits(cur[cur.length - 1])}</text>}
        {MONTHS.map((m, i) => (w > 620 || i % 2 === 0) && <text key={m} x={X(i)} y={base + 24} textAnchor="middle" fontSize="11" fill="var(--muted)">{m}</text>)}
      </svg>
      <div className="legend" style={{ flexDirection: "row", gap: 18 }}>
        <span><i style={{ background: "var(--blue)" }} />{faDigits(thisYear)}</span>
        <span><i style={{ background: "var(--muted)" }} />{faDigits(thisYear - 1)}</span>
      </div>
    </div>
  );
}

export function AdvisorBars({ advisors }) {
  const rows = advisors.filter((a) => a.recruited_this_year > 0).slice(0, 8);
  if (!rows.length) return <span className="muted">امسال هنوز جذبی ثبت نشده.</span>;
  const max = Math.max(...rows.map((r) => r.recruited_this_year));
  return (
    <div className="hbars">
      {rows.map((r, i) => (
        <div key={r.user_id} className="r">
          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={r.name}>{r.name}</span>
          <i className={i === 0 ? "top" : ""} style={{ width: `${(r.recruited_this_year / max) * 100}%` }} />
          <b>{faNum(r.recruited_this_year)}</b>
        </div>
      ))}
    </div>
  );
}
