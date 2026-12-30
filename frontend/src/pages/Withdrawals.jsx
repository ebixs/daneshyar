import PageIcon from "../components/PageIcon.jsx";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import { norm } from "../components/ColumnFilter.jsx";
import UniversitySelect from "../components/UniversitySelect.jsx";
import { Empty, ErrorBox, Field, Loading, Modal } from "../components/ui.jsx";
import { api } from "../lib/api.js";
import { YearSelect } from "../components/DatePicker.jsx";
import { useApi } from "../lib/useApi.js";
import { can, isAdmin, useSession } from "../lib/session.jsx";
import { LEVELS, faDateTime, faDigits, faNum, levelLabel } from "../lib/format.js";
import { useScrollToFocus } from "../lib/focusRow.js";

// D-108: فضای «کنسلی / انصرافی» — درخواست‌ها، کنسلی‌ها و برگشت به خدمات یا سنجش (فقط مدیر / دسترسی کل)
const TEXT = {
  cancel: { title: "کنسلی / انصرافی", main: "کنسلی‌ها و انصرافی‌ها", approve: "تأیید و انتقال به کنسلی‌ها",
    intro: "کسی که کنسل، انصراف یا فسخ کرده، با تأیید مدیر یا دسترسی کل از لیست‌های سنجش و خدمات برداشته می‌شود و این‌جا می‌ماند؛ کل پوشه‌اش به «سال/کنسلی ها» می‌رود. برگشت فقط برای مدیر و دسترسی کل.",
    effect: "با تأیید، پرونده و ردیف‌های سنجش این فرد از همه‌ی لیست‌ها برداشته و پوشه‌اش به «کنسلی ها» منتقل می‌شود.",
    back: "پرونده و ردیف‌های سنجش این فرد دوباره در لیست‌ها دیده می‌شوند و پوشه‌اش از «کنسلی ها» به جای قبلی برمی‌گردد." },
  dormant: { title: "راکد", main: "راکدها", approve: "تأیید و ارسال به راکد",
    intro: "کسانی که موقتاً نه در سنجش‌اند، نه در خدمات و نه کنسلی (مثلاً وسط دوره مشمول سربازی شده‌اند) تا روشن شدن تکلیفشان این‌جا نگه داشته می‌شوند؛ کل پوشه‌شان به «سال/راکد ها» می‌رود و با برگشت سر جایش برمی‌گردد. ورود و برگشت با تأیید مدیر یا دسترسی کل.",
    effect: "با تأیید، این فرد موقتاً از لیست‌های سنجش و خدمات برداشته و راکد می‌شود؛ کل پوشه‌اش به «سال/راکد ها» می‌رود، دوره‌ی خدمتش باز می‌ماند و اقساطش از «سررسید اقساط» کنار می‌رود تا برگردد.",
    back: "پرونده و ردیف‌های سنجش این فرد دوباره در لیست‌ها دیده می‌شوند و از «راکد» بیرون می‌آید." },
};
const tabsFor = (space) => [["APPROVED", TEXT[space].main], ["PENDING", "در انتظار تأیید"], ["HISTORY", "برگشت‌داده‌شده / ردشده"]];
const KIND_BADGE = { "کنسلی": "red", "انصراف": "yellow", "فسخ": "red", "سربازی": "blue", "بیماری / درمان": "blue", "مالی": "yellow" };
const SYSTEMS = ["علمی‌کاربردی", "غیرانتفاعی", "ندارد"];

function DecideModal({ w, onClose, onDone }) {
  const T = TEXT[w.space || "cancel"];
  const [note, setNote] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const go = async (decision) => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/withdrawals/${w.id}/decide`, { decision, note: note.trim() || null });
      window.dispatchEvent(new Event("approvals-changed"));
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Modal title={`بررسی ${w.kind} ${w.full_name}`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>بستن</button>
      <button className="btn danger outline" disabled={busy} onClick={() => go("REJECTED")}>رد درخواست</button>
      <button className="btn danger" disabled={busy} onClick={() => go("APPROVED")}>{T.approve}</button>
    </>}>
      <ErrorBox error={error} />
      <div className="kv-list">
        <div><span className="muted">{w.space === "dormant" ? "راکد به دلیل:" : "نوع:"}</span> <strong>{w.kind}</strong> ({w.source === "sanjesh" ? "از لیست سنجش" : "از لیست خدمات"})</div>
        <div><span className="muted">دلیل:</span> {w.reason}</div>
        <div><span className="muted">درخواست‌دهنده:</span> {w.requested_by || "—"} · {faDateTime(w.requested_at)}</div>
        {w.has_letter && <div><button className="btn sm" onClick={() => api.download(`/withdrawals/${w.id}/letter`, null, { open: true })}><Icon name="file" size={15} />دیدن نامه</button></div>}
      </div>
      <div className="alarm yellow" style={{ fontSize: 13 }}><span>{T.effect}</span></div>
      <Field label="یادداشت (اختیاری)"><input className="input" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
    </Modal>
  );
}

const pick = (...xs) => xs.find((x) => x && x !== "ندارد") || xs.find(Boolean) || "";

function RestoreModal({ w, onClose, onDone }) {
  const T = TEXT[w.space || "cancel"];
  const periods = useApi(() => api.get("/sanjesh/periods"), []);
  const info = useApi(() => api.get(w.legacy ? `/withdrawals/legacy/${w.case_id}/restore-info` : `/withdrawals/${w.id}/restore-info`), [w.id, w.case_id]);
  const hasCase = !!w.case_id;
  const [f, setF] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const reopenable = (info.data?.periods || []).filter((p) => p.reopen);
  // پیش‌فرض‌ها از آخرین دوره‌ی خدمت و آخرین ردیف سنجش؛ کاربر هر چیزی را می‌تواند اصلاح کند
  useEffect(() => {
    if (!info.data || f) return;
    const d = info.data;
    const last = [...(d.periods || [])].reverse().find((p) => p.reopen) || (d.periods || []).slice(-1)[0] || {};
    const sj = d.sanjesh || {};
    setF({
      reason: "", target: hasCase ? "services" : "sanjesh", period_mode: reopenable.length ? "reopen" : "new",
      entry_year: String(last.entry_year || ""), entry_term: last.entry_term || "مهر",
      level: last.level || d.case_level || sj.level || "", education_system: pick(last.education_system, sj.education_system, d.case_system),
      major: last.major || (sj.majors || [])[0] || "", accepted_university: last.accepted_university || sj.accepted_university || "",
      university_student_id: last.university_student_id || "",
      sanjesh_period_id: String(sj.period_id || ""), s_level: sj.level || last.level || d.case_level || "", s_system: pick(sj.education_system, last.education_system, d.case_system),
      s_majors: (sj.majors || []).join("، ") || last.major || "", s_university: sj.accepted_university || "",
    });
  }, [info.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k, v) => setF({ ...f, [k]: v });
  const sorted = useMemo(() => [...(periods.data || [])].sort((a, b) => b.id - a.id), [periods.data]);
  if (!f) {
    return <Modal title={`برگشت ${w.full_name}`} onClose={onClose} actions={<button className="btn" onClick={onClose}>بستن</button>}>
      <ErrorBox error={info.error} />{!info.error && <Loading />}</Modal>;
  }
  const svc = f.target === "services";
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { reason: f.reason.trim(), target: f.target };
      if (svc) {
        Object.assign(body, { period_mode: f.period_mode, entry_year: Number(f.entry_year), entry_term: f.entry_term, level: f.level || null,
          education_system: f.education_system || null, major: f.major.trim() || null, accepted_university: f.accepted_university || null,
          university_student_id: f.university_student_id.trim() || null });
      } else {
        Object.assign(body, { sanjesh_period_id: Number(f.sanjesh_period_id), level: f.s_level || null, education_system: f.s_system || null,
          majors: f.s_majors.split(/[،,]/).map((x) => x.trim()).filter(Boolean), accepted_university: f.s_university || null });
      }
      await api.post(w.legacy ? `/withdrawals/legacy/${w.case_id}/restore` : `/withdrawals/${w.id}/restore`, body);
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  const missing = svc
    ? [!(f.entry_year.length === 4) && "سال ورود", !f.level && "مقطع", !f.education_system && "نظام آموزشی", !f.major.trim() && "رشته", !f.accepted_university && !["01", "07"].includes(f.level) && "دانشگاه"]
    : [!f.sanjesh_period_id && "دوره‌ی سنجش", !f.s_level && "مقطع", !f.s_system && "نظام آموزشی", !f.s_majors.trim() && "رشته"];
  const need = missing.filter(Boolean);
  const ok = f.reason.trim().length >= 3 && need.length === 0;
  return (
    <Modal title={`برگشت ${w.full_name}`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" disabled={!ok || busy} onClick={go}>{busy ? "در حال برگشت…" : "تأیید و برگشت"}</button>
    </>}>
      <ErrorBox error={error || periods.error} />
      {info.data.code && <div className="muted" style={{ fontSize: 13 }}>کد موسسه همان قبلی می‌ماند: <strong className="ltr">{faDigits(info.data.code)}</strong></div>}
      <Field label="برگشت به" group>
        <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
          <label className="check" style={{ margin: 0, opacity: hasCase ? 1 : 0.5 }}>
            <input type="radio" name="tgt" disabled={!hasCase} checked={svc} onChange={() => set("target", "services")} />لیست خدمات (پرونده‌ها)
          </label>
          <label className="check" style={{ margin: 0 }}><input type="radio" name="tgt" checked={!svc} onChange={() => set("target", "sanjesh")} />لیست سنجش</label>
        </div>
        {!hasCase && <span className="hint">این داوطلب پرونده ندارد؛ فقط به سنجش برمی‌گردد.</span>}
      </Field>

      {svc ? (
        <>
          <Field label="کجای خدمات" group>
            <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
              <label className="check" style={{ margin: 0, opacity: reopenable.length ? 1 : 0.5 }}>
                <input type="radio" name="pm" disabled={!reopenable.length} checked={f.period_mode === "reopen"} onChange={() => set("period_mode", "reopen")} />
                ادامه‌ی همان دوره‌ی قبلی{reopenable.length ? ` (ورودی ${faDigits(reopenable.slice(-1)[0].entry_term)} ${faDigits(reopenable.slice(-1)[0].entry_year)})` : ""}
              </label>
              <label className="check" style={{ margin: 0 }}><input type="radio" name="pm" checked={f.period_mode === "new"} onChange={() => set("period_mode", "new")} />دوره‌ی خدمت تازه (ورودی جدید)</label>
            </div>
            {!reopenable.length && <span className="hint">دوره‌ی خدمت قبلی‌ای برای ادامه نیست.</span>}
          </Field>
          <div className="form-grid">
            <Field label="سال ورود"><YearSelect value={f.entry_year} onChange={(v) => set("entry_year", v)} /></Field>
            <Field label="نوبت"><select className="select" value={f.entry_term} onChange={(e) => set("entry_term", e.target.value)}><option>مهر</option><option>بهمن</option></select></Field>
            <Field label="مقطع"><select className="select" value={f.level} onChange={(e) => set("level", e.target.value)}>
              <option value="">— انتخاب —</option>{Object.entries(LEVELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="نظام آموزشی"><select className="select" value={f.education_system} onChange={(e) => set("education_system", e.target.value)}>
              <option value="">— انتخاب —</option>{SYSTEMS.map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Field label="رشته"><input className="input" value={f.major} onChange={(e) => set("major", e.target.value)} /></Field>
            <Field label="دانشگاه"><UniversitySelect value={f.accepted_university} system={f.education_system} onChange={(v) => set("accepted_university", v)} /></Field>
            <Field label="شماره دانشجویی (اختیاری)"><input className="input num" value={f.university_student_id} onChange={(e) => set("university_student_id", e.target.value)} /></Field>
          </div>
        </>
      ) : (
        <>
          <Field label="کدام دوره‌ی سنجش">
            <select className="select" value={f.sanjesh_period_id} onChange={(e) => set("sanjesh_period_id", e.target.value)}>
              <option value="">— انتخاب دوره —</option>
              {sorted.map((p) => <option key={p.id} value={p.id}>{faDigits(p.title)}</option>)}
            </select>
          </Field>
          <div className="form-grid">
            <Field label="مقطع"><select className="select" value={f.s_level} onChange={(e) => set("s_level", e.target.value)}>
              <option value="">— انتخاب —</option>{Object.entries(LEVELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="نظام آموزشی"><select className="select" value={f.s_system} onChange={(e) => set("s_system", e.target.value)}>
              <option value="">— انتخاب —</option>{SYSTEMS.map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Field label="رشته(ها)" hint="با ویرگول جدا کنید"><input className="input" value={f.s_majors} onChange={(e) => set("s_majors", e.target.value)} /></Field>
            <Field label="دانشگاه (اگر قبول شده)"><UniversitySelect value={f.s_university} system={f.s_system} onChange={(v) => set("s_university", v)} /></Field>
          </div>
        </>
      )}
      <Field label="دلیل برگشت (اجباری)"><textarea className="input" rows={3} value={f.reason} onChange={(e) => set("reason", e.target.value)} /></Field>
      {need.length > 0 && <div className="alarm yellow" style={{ fontSize: 13 }}><span>برای کامل بودن اطلاعات این‌ها را پر کنید: {need.join("، ")}</span></div>}
      <div className="alarm blue" style={{ fontSize: 13 }}><span>{T.back} برگشت فقط با تأیید مدیر / دسترسی کل است؛ همین دکمه همان تأیید است.</span></div>
    </Modal>
  );
}

export default function Withdrawals({ space = "cancel" }) {
  const { user } = useSession();
  const admin = can(user, "withdraw_decide");
  const T = TEXT[space];
  const TABS = tabsFor(space);
  const list = useApi(() => api.get("/withdrawals", { space }), [space]);
  const [tab, setTab] = useState("APPROVED");
  const [q, setQ] = useState("");
  const [modal, setModal] = useState(null);
  const [error, setError] = useState(null);
  const rows = list.data || [];
  // D-130: از «کلیک روی وضعیت» پرونده: همان نفر در همین لیست
  const [params] = useSearchParams();
  const focus = Number(params.get("focus")) || null;
  const wid = Number(params.get("w")) || null;  // D-145: از جستجوی «کجاهای سامانه»: همان ردیف کنسلی/راکد (حتی بدون پرونده)
  const focusRow = wid ? rows.find((r) => r.id === wid) || null
    : focus ? rows.find((r) => r.case_id === focus && r.status === "APPROVED") || rows.find((r) => r.case_id === focus) : null;
  useEffect(() => {
    if (focusRow) setTab(["RESTORED", "REJECTED"].includes(focusRow.status) ? "HISTORY" : focusRow.status);
  }, [focusRow?.id, focusRow?.case_id]); // eslint-disable-line react-hooks/exhaustive-deps
  useScrollToFocus(focus || wid, !!focusRow);
  const inTab = (r) => (tab === "HISTORY" ? ["RESTORED", "REJECTED"].includes(r.status) : r.status === tab);
  const shown = rows.filter(inTab).filter((r) => !q || norm(`${r.full_name} ${r.national_id || ""} ${r.code || ""} ${r.major || ""} ${r.phone || ""}`).includes(norm(q)));
  const count = (t) => rows.filter((r) => (t === "HISTORY" ? ["RESTORED", "REJECTED"].includes(r.status) : r.status === t)).length;
  const done = () => { setModal(null); list.reload(); };
  const letterUrl = (r) => (r.id ? `/withdrawals/${r.id}/letter` : `/withdrawals/legacy/${r.case_id}/letter`);
  const openLetter = (r) => api.download(letterUrl(r), { v: Date.now() }, { open: true }).catch(setError);
  // D-183: عوض کردن، چرخاندن (فقط عکس) و حذف نامه — مدیر و دسترسی کل
  const isImg = (r) => /\.(jpe?g|png|webp|tiff?|bmp)$/i.test(r.letter_name || "");
  const letterAct = async (r, fn) => {
    setError(null);
    setLetterBusy(r.id ?? `legacy-${r.case_id}`);
    try { await fn(); list.reload(); } catch (e) { setError(e); } finally { setLetterBusy(null); }
  };
  const rotateLetter = (r, deg) => letterAct(r, async () => {
    await api.post(`${letterUrl(r)}/rotate`, null, { deg });
    await api.download(letterUrl(r), { v: Date.now() }, { open: true });
  });
  const deleteLetter = (r) => {
    if (!window.confirm(`نامه‌ی ${r.full_name} حذف شود؟ (فایل به پوشه‌ی «حذف‌شده» می‌رود و برگشت‌پذیر است)`)) return;
    letterAct(r, () => api.del(letterUrl(r)));
  };
  // D-131: نامه‌ای که موقع ثبت گذاشته نشده، بعداً فقط مدیر و دسترسی کل اضافه می‌کنند
  const canAddLetter = ["مدیر", "دسترسی_کل"].includes(user?.role);
  const [letterBusy, setLetterBusy] = useState(null);
  const addLetter = async (r, file) => {
    if (!file) return;
    setError(null);
    setLetterBusy(r.id ?? `legacy-${r.case_id}`);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api.upload(r.id ? `/withdrawals/${r.id}/letter` : `/withdrawals/legacy/${r.case_id}/letter`, fd);
      list.reload();
    } catch (e) {
      setError(e);
    } finally {
      setLetterBusy(null);
    }
  };

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>{T.title}</h1>
          <span className="muted">{T.intro}</span></div>
        <button className="btn" onClick={() => api.download("/reports/withdrawals.xlsx", { space }).catch(setError)}><Icon name="download" size={16} />خروجی اکسل</button>
      </header>
      <ErrorBox error={error || list.error} />
      <div className="status-tabs" role="tablist" aria-label="وضعیت">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" className="status-tab" aria-selected={tab === k} onClick={() => setTab(k)}>
            {label}<span className="nav-count" style={{ position: "static", marginInlineStart: 6 }}>{faNum(count(k))}</span>
          </button>
        ))}
      </div>
      <section className="card">
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <div className="search" style={{ flex: "0 1 320px" }}><Icon name="search" size={16} /><input className="input" placeholder="نام، کد ملی یا کد موسسه…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        </div>
        {list.loading && !list.data ? <Loading /> : !shown.length ? <Empty>{tab === "PENDING" ? "درخواستی منتظر تأیید نیست." : "موردی نیست."}</Empty> : (
          <div className="table-wrap">
            <table className="data" style={{ minWidth: 1500 }}>
              <thead><tr>
                <th scope="col">نام و نام خانوادگی</th><th scope="col">کد موسسه</th><th scope="col">کد ملی</th><th scope="col">سال تولد</th>
                {space === "dormant" && <th scope="col">خدمت قبلی</th>}<th scope="col">رشته</th><th scope="col">تماس</th><th scope="col">ش. پرونده</th>
                <th scope="col">ش. شناسنامه</th><th scope="col">از لیست</th><th scope="col">مقطع</th>
                <th scope="col">{space === "dormant" ? "دلیل راکد" : "نوع"}</th><th scope="col">توضیح</th><th scope="col">تاریخ ثبت</th><th scope="col">کارشناس</th><th scope="col">ثبت / تأیید</th>
                <th scope="col">نامه</th><th scope="col" className="no-print"><span className="sr-only">کارها</span></th>
              </tr></thead>
              <tbody>{shown.map((r) => (
                <tr key={r.id ?? `legacy-${r.case_id}`} className={focusRow && r === focusRow ? "row-focus" : undefined}>
                  <td style={{ fontWeight: 600 }}>{r.case_id ? <Link to={`/cases/${r.case_id}`}>{r.full_name}</Link> : r.full_name}</td>
                  <td className="ltr">{r.code || "—"}</td>
                  <td className="ltr">{r.national_id || <span className="muted">—</span>}</td>
                  <td>{r.birth_year ? faDigits(r.birth_year) : "—"}</td>
                  {space === "dormant" && <td>{r.prev_service || "—"}</td>}
                  <td style={{ maxWidth: 160, whiteSpace: "normal" }}>{r.major || "—"}</td>
                  <td className="ltr">{r.phone || "—"}</td>
                  <td className="ltr">{r.file_no || "—"}</td>
                  <td className="ltr">{r.id_number || "—"}</td>
                  <td style={{ maxWidth: 180, whiteSpace: "normal", fontSize: 12 }}>{r.from_list || "—"}</td>
                  <td>{r.level ? levelLabel(r.level) : r.level_text || "—"}</td>
                  <td><span className={`badge ${KIND_BADGE[r.kind] || "gray"}`}>{r.kind}</span>{r.legacy && <span className="badge gray" style={{ marginInlineStart: 4 }}>قدیمی</span>}
                    {r.imported && <span className="badge gray" style={{ marginInlineStart: 4 }} title="از شیت اکسل موسسه">اکسل</span>}</td>
                  <td style={{ maxWidth: 260, whiteSpace: "normal" }}>{r.reason}
                    {r.status === "RESTORED" && <div className="muted" style={{ fontSize: 12 }}>برگشت: {r.restore_reason} ({r.restore_target?.target === "sanjesh" ? `سنجش · ${r.restore_target?.sanjesh_period}` : "خدمات"}) · {r.restored_by}</div>}
                    {r.status === "REJECTED" && <div className="muted" style={{ fontSize: 12 }}>رد شد{r.decision_note ? `: ${r.decision_note}` : ""} · {r.decided_by}</div>}
                  </td>
                  <td className="ltr">{faDigits(r.withdraw_date || "") || (r.requested_at ? faDateTime(r.requested_at) : "—")}</td>
                  <td>{r.advisor || "—"}</td>
                  <td style={{ fontSize: 12 }}>{r.requested_by || (r.imported ? "ورود از اکسل" : "—")}{r.decided_by && r.status !== "REJECTED" ? <div className="muted">تأیید: {r.decided_by}</div> : null}</td>
                  <td>{r.has_letter ? (
                    <div style={{ display: "flex", gap: 4, alignItems: "center", flexWrap: "nowrap" }}>
                      <button className="btn sm" onClick={() => openLetter(r)}><Icon name="file" size={15} />نامه</button>
                      {canAddLetter && (letterBusy === (r.id ?? `legacy-${r.case_id}`) ? <span className="muted">…</span> : <>
                        {isImg(r) && <button className="btn sm outline" title="چرخاندن ۹۰ درجه (ساعت‌گرد)" aria-label={`چرخاندن نامه‌ی ${r.full_name}`}
                          onClick={() => rotateLetter(r, 90)}><Icon name="refresh" size={14} /></button>}
                        <label className="btn sm outline" style={{ cursor: "pointer" }} title="عوض کردن نامه (فایل تازه)">
                          <Icon name="upload" size={14} />
                          <input type="file" className="sr-only" accept=".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff,.heic,.doc,.docx"
                            aria-label={`عوض کردن نامه‌ی ${r.full_name}`} onChange={(e) => { addLetter(r, e.target.files[0]); e.target.value = ""; }} />
                        </label>
                        <button className="btn sm outline" title="حذف نامه" aria-label={`حذف نامه‌ی ${r.full_name}`}
                          onClick={() => deleteLetter(r)}><Icon name="trash" size={14} /></button>
                      </>)}
                    </div>)
                    : canAddLetter && ["APPROVED", "PENDING"].includes(r.status) && (r.id || r.case_id) ? (
                      <label className="btn sm outline" style={{ cursor: "pointer", whiteSpace: "nowrap" }} title="افزودن نامه (PDF، عکس یا Word)">
                        <Icon name="upload" size={14} />{letterBusy === (r.id ?? `legacy-${r.case_id}`) ? "…" : "+ نامه"}
                        <input type="file" className="sr-only" accept=".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff,.heic,.doc,.docx"
                          aria-label={`افزودن نامه برای ${r.full_name}`} onChange={(e) => { addLetter(r, e.target.files[0]); e.target.value = ""; }} />
                      </label>)
                    : <span className="muted">—</span>}</td>
                  <td className="no-print">
                    {r.status === "PENDING" && (admin ? <button className="btn sm primary" onClick={() => setModal({ type: "decide", w: r })}>بررسی و تأیید</button>
                      : <span className="badge yellow">منتظر مدیر</span>)}
                    {r.status === "APPROVED" && admin && r.person_id && <button className="btn sm" onClick={() => setModal({ type: "restore", w: r })}><Icon name="undo" size={15} />برگشت</button>}
                  </td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </section>
      {modal?.type === "decide" && <DecideModal w={modal.w} onClose={() => setModal(null)} onDone={done} />}
      {modal?.type === "restore" && <RestoreModal w={modal.w} onClose={() => setModal(null)} onDone={done} />}
    </>
  );
}

export { DecideModal };
