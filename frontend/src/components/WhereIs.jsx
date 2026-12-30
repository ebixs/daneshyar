import { STATUS_BADGE, PERIOD_BADGE } from "../lib/format.js";
// D-142: «این فرد کجاهای سامانه هست؟» — کنار جستجوی پرونده‌ها: همه‌ی پرونده‌ها، دوره‌های خدمت، ردیف‌های سنجش،
// و کنسلی/راکدِ هر نفر، با هشدار ثبت تکراری (هم‌نام با کد ملی دیگر، دو پرونده‌ی هم‌مقطع).
import { useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBox, Modal } from "./ui.jsx";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { CASE_STATUS, REG_STATUS, faDigits, faNum, levelLabel } from "../lib/format.js";
import Icon from "./Icon.jsx";

const CASE_BADGE = STATUS_BADGE;

function Place({ p }) {
  if (p.kind === "case") {
    return (
      <Link className={`badge ${CASE_BADGE[p.status] || ""}`} to={`/cases/${p.case_id}`} title="باز کردن پرونده">
        پرونده‌ی {levelLabel(p.level)}{p.code ? ` · ${faDigits(p.code)}` : ""} — {CASE_STATUS[p.status] || p.status}
      </Link>
    );
  }
  if (p.kind === "period") {
    return (
      <Link className={`badge ${PERIOD_BADGE[p.status] || ""}`} to={`/cases/${p.case_id}`} style={{ opacity: 0.9 }} title="دوره‌ی خدمت">
        دوره‌ی {levelLabel(p.level)} {p.entry_term} {faDigits(p.entry_year)}{p.university ? ` · ${p.university}` : ""}{p.major ? ` · ${p.major}` : ""} — {p.status}
      </Link>
    );
  }
  if (p.kind === "sanjesh") {
    const dormant = p.withdrawal_space === "dormant";
    // D-182: سنجشِ کنسل‌شده / منتقل‌شده به سنجش بعدی / مردود رنگ و عنوان جدا دارد (نه «مجاز»)
    const failed = ["مردود", "غیرمجاز"].includes(p.result2 || p.result);
    const old = !p.withdrawn && (p.moved_to_period_id || p.registration_status === "کنسل_کرده" || failed);
    const oldLabel = p.moved_to_period_id ? `سنجش کنسل‌شده — رفت به ${faDigits(p.moved_to_title || "سنجش بعدی")}`
      : p.registration_status === "کنسل_کرده" ? "سنجش کنسل‌شده" : "سنجش مردود";
    const st = p.withdrawn ? (dormant ? "راکد" : "کنسلی") : old ? oldLabel
      : p.result || REG_STATUS[p.registration_status] || p.registration_status;
    // D-145: ردیفِ کنسلی/راکد دیگر در لیست سنجش نیست؛ به همان ردیف در صفحه‌ی کنسلی‌ها یا راکدها برده می‌شود
    const to = p.withdrawn && p.withdrawal_id ? `/${dormant ? "dormant" : "withdrawals"}?w=${p.withdrawal_id}` : `/sanjesh?period=${p.period_id}&focus=${p.entry_id}`;
    return (
      <Link className={`badge ${p.withdrawn ? "red" : old ? "purple" : "yellow"}`} to={to}
        title={p.withdrawn ? `رفتن به همین نفر در ${dormant ? "راکدها" : "کنسلی‌ها"}` : old ? `${oldLabel} (نتیجه‌ی ثبت‌شده: ${p.result2 || p.result || "—"})` : "ردیف سنجش"}>
        {old && <s style={{ textDecorationThickness: 1 }}>سنجش</s>}{old ? "" : "سنجش"}: {faDigits(p.period_title || "")} · {p.education_system}{p.majors?.length ? ` · ${p.majors.join("، ")}` : ""}
        {p.file_no ? ` · پرونده ${faDigits(p.file_no)}` : ""}{p.tracking_no ? ` · پیگیری ${faDigits(p.tracking_no)}` : ""}
        {p.education_system === "هردو" && (p.file_no_ak || p.tracking_no_ak || p.majors_ak?.length) ? ` · علمی‌کاربردی: ${[p.majors_ak?.join("، "), p.file_no_ak && `پرونده ${faDigits(p.file_no_ak)}`, p.tracking_no_ak && `پیگیری ${faDigits(p.tracking_no_ak)}`].filter(Boolean).join(" · ")}` : ""} — {st}
      </Link>
    );
  }
  return (
    <Link className="badge red" to={`/${p.space === "dormant" ? "dormant" : "withdrawals"}?w=${p.id}`}>
      {p.space === "dormant" ? "راکد" : "کنسلی / انصراف"}: {p.type}{p.status === "PENDING" ? " (در انتظار تأیید)" : ""}
    </Link>
  );
}

const isTemp = (n) => String(n || "").toUpperCase().startsWith("TMP");

// D-153: دو ثبتِ یک نفر یکی می‌شوند؛ جاهای خالی هر کدام از دیگری پر می‌شود (فقط مدیر و دسترسی کل)
function MergeModal({ g, other, onClose, onDone }) {
  const nids = [g.national_id, other];
  const [keep, setKeep] = useState(nids.find((n) => !isTemp(n)) || g.national_id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await api.post("/people/merge", { nids, keep_nid: keep }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const both = nids.every((n) => !isTemp(n));
  return (
    <Modal title={`ادغام دو ثبتِ ${g.name || "این نفر"}`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={run} disabled={busy}>{busy ? "در حال ادغام…" : "ادغام و یکی کردن"}</button>
    </>}>
      <ErrorBox error={error} />
      <p style={{ margin: 0 }}>این دو ثبت یکی می‌شوند: جاهای خالی هر کدام از دیگری پر می‌شود، همه‌ی پرونده‌ها، ردیف‌های سنجش و کنسلی/راکدها
        به یک نفر می‌رسند و دو ردیف سنجشِ یک دوره یکی می‌شوند. این کار برگشت ندارد.</p>
      <div role="radiogroup" aria-label="کد ملی ماندنی" style={{ display: "grid", gap: 6 }}>
        <strong style={{ fontSize: 13 }}>کدام کد ملی بماند؟</strong>
        {nids.map((n) => (
          <label key={n} className="check" style={{ margin: 0 }}>
            <input type="radio" name="keep-nid" checked={keep === n} onChange={() => setKeep(n)} />
            <span className="ltr">{faDigits(n)}</span>{isTemp(n) ? <span className="muted"> (موقت)</span> : <span className="badge green" style={{ marginInlineStart: 6 }}>واقعی</span>}
          </label>
        ))}
      </div>
      {both && <div className="alarm yellow" style={{ fontSize: 13 }}><span>هر دو کد ملی واقعی‌اند؛ مطمئن شوید هر دو مال یک نفر است و کد ملی درست را انتخاب کنید.</span></div>}
    </Modal>
  );
}

export default function WhereIs({ q }) {
  const res = useApi(() => api.get("/cases/whereis", { q }), [q]);
  const [merge, setMerge] = useState(null);
  const [done, setDone] = useState(null);
  const [error, setError] = useState(null);
  // D-202: «دو نفر جدا هستند» — هشدار هم‌نامی برای این جفت دیگر نمی‌آید
  const markDistinct = async (g, other) => {
    if (!window.confirm(`«${g.name}» با کد ملی ${faDigits(g.national_id)} و کد ملی ${faDigits(other)} دو نفر جدا هستند؟
هشدار «شاید تکراری» برای این دو دیگر نمی‌آید.`)) return;
    setError(null);
    try { await api.post("/people/distinct", { nids: [g.national_id, other] }); res.reload(); } catch (e) { setError(e); }
  };
  const rows = res.data || [];
  if (!rows.length) return null;
  return (
    <section className="card" aria-labelledby="whereis-h" style={{ gap: 10 }}>
      <div className="card-head">
        <h2 id="whereis-h" style={{ fontSize: 15 }}><Icon name="search" size={16} /> «{q}» در کجاهای سامانه هست</h2>
        <span className="muted" style={{ fontSize: 12 }}>{faNum(rows.length)} نفر · پرونده‌ها، دوره‌های خدمت، سنجش، کنسلی و راکد</span>
      </div>
      {done && <div className="alarm" style={{ fontSize: 13, background: "var(--green-50)", color: "var(--green)" }}>
        <Icon name="checkCircle" size={14} />ادغام شد: کد ملی {faDigits(done.national_id)} ماند{done.moved_cases ? ` · ${faNum(done.moved_cases)} پرونده منتقل شد` : ""}
        {done.merged_entries ? ` · ${faNum(done.merged_entries)} ردیف سنجش یکی شد` : ""}{done.filled?.length ? ` · ${faNum(done.filled.length)} خانه‌ی خالی پر شد` : ""}</div>}
      <ErrorBox error={error} />
      {merge && <MergeModal g={merge.g} other={merge.other} onClose={() => setMerge(null)}
        onDone={(r) => { setMerge(null); setDone(r); res.reload(); window.dispatchEvent(new Event("cases-changed")); }} />}
      {rows.map((g) => (
        <div key={`${g.national_id}-${g.name}`} style={{ borderTop: "1px solid var(--line)", paddingTop: 8 }}>
          <div style={{ display: "flex", gap: 8, alignItems: "baseline", flexWrap: "wrap" }}>
            <strong>{g.name || "بدون نام"}</strong>
            <span className="muted ltr" style={{ fontSize: 12 }}>{g.national_id ? faDigits(g.national_id) : "بدون کد ملی"}</span>
          </div>
          {g.warnings.map((w) => (
            <div key={w} className="alarm yellow" style={{ padding: "4px 10px", margin: "6px 0", fontSize: 12, alignItems: "center" }}>
              <Icon name="warn" size={14} /><span style={{ flex: 1 }}>{w}</span>
              {g.can_merge && w.startsWith("هم‌نام") && (g.duplicates || []).map((d) => (
                <button key={d} type="button" className="btn sm outline" style={{ minHeight: 28 }} onClick={() => setMerge({ g, other: d })}
                  title="دو ثبت این نفر را یکی کن">ادغام با <span className="ltr">{faDigits(d)}</span></button>
              ))}
              {g.can_merge && w.startsWith("هم‌نام") && g.national_id && (g.duplicates || []).map((d) => (
                <button key={`x${d}`} type="button" className="btn sm" style={{ minHeight: 28 }} onClick={() => markDistinct(g, d)}
                  title="بررسی کردم؛ این دو، دو نفر جدا هستند">جدا هستند از <span className="ltr">{faDigits(d)}</span></button>
              ))}
            </div>
          ))}
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
            {g.places.map((p, i) => <Place key={i} p={p} />)}
          </div>
        </div>
      ))}
    </section>
  );
}
