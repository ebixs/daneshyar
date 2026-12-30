import PageIcon from "../components/PageIcon.jsx";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import Icon from "../components/Icon.jsx";
import { ErrorBox, Field, Loading, Modal, Empty } from "../components/ui.jsx";
import { DateTimePicker, YearSelect } from "../components/DatePicker.jsx";
import { todayJ } from "../lib/jalali.js";
import { api } from "../lib/api.js";
import CloseReason, { closeReasonMissing } from "../components/CloseReason.jsx";
import { useApi } from "../lib/useApi.js";
import { can, isAdmin, useSession } from "../lib/session.jsx";
import PurgeModal from "../components/PurgeModal.jsx";
import WithdrawModal from "../components/WithdrawModal.jsx";
import UniversitySelect from "../components/UniversitySelect.jsx";
import { LEVELS, REG_STATUS, faDigits, faNum, levelLabel, toEnDigits, PASS_RESULTS, FAIL_RESULTS, isPass, isFail } from "../lib/format.js";
import RowMenu from "../components/RowMenu.jsx";
import NoteCloud from "../components/NoteCloud.jsx";
import { useScrollToFocus } from "../lib/focusRow.js";
import SanjeshStats from "../components/SanjeshStats.jsx";
import ColumnFilter, { distinct, matches, norm } from "../components/ColumnFilter.jsx";

const STAGE1 = ["مجاز", "مجوز", "مجازشم", "غیرمجاز"];
const STAGE2 = ["قبول", "مردود"];
const REG_LABEL = { "انجام_شد": "انجام شد", "در_انتظار": "در انتظار", "کنسل_کرده": "کنسل کرده" };
// D-117: ستون‌های جدول سنجش و متن قابل فیلتر هر کدام
const COLS = [
  ["name", "نام و نام خانوادگی", (e) => e.full_name],
  ["nid", "کد ملی", (e) => e.national_id],
  ["idnum", "ش. شناسنامه", (e) => e.id_number || ""],
  ["birth", "سال تولد", (e) => e.birth_year || "", true],
  ["phone", "تماس", (e) => e.phone],
  ["code", "کد موسسه", (e) => e.case_code || ""],
  ["tracking", "ش. پیگیری", (e) => [e.tracking_no, e.tracking_no_ak].filter(Boolean).join(" / ")],
  ["file", "ش. پرونده", (e) => [e.file_no, e.file_no_ak].filter(Boolean).join(" / ")],
  ["level", "مقطع", (e) => (e.level ? levelLabel(e.level) : ""), true, true],
  ["major", "رشته", (e) => [...(e.majors || []), ...(e.majors_ak || [])].join("، ")],
  ["system", "نظام آموزشی", (e) => (e.education_system && e.education_system !== "ندارد" ? e.education_system : ""), true],
  ["uni", "دانشگاه", (e) => e.accepted_university || e.university || "", true],
  ["advisor", "کارشناس", (e) => e.advisor_name, true],
  ["reg", "ثبت‌نام", (e) => REG_LABEL[e.registration_status] || "", true],
  ["r1", "نتیجه دوره اول", (e) => e.result || "", true],
  ["r2", "نتیجه دوره دوم", (e) => e.result2 || "", true],
  ["note", "توضیح", (e) => e.note || ""],
];

const SYSTEMS = ["علمی‌کاربردی", "غیرانتفاعی", "هردو"];
const FILTERS = [
  { key: "all", label: "همه" },
  { key: "incomplete", label: "فقط ناقص‌ها", red: true },
  { key: "alarm", label: "آلارم ۴۲ ساعته", red: true },
  { key: "complete", label: "کامل" },
  { key: "cancelled", label: "کنسل کرده" },
  { key: "accepted", label: "پذیرفته (مجاز / قبول / مجوز)" },
  { key: "rejected", label: "رد (غیرمجاز / مردود)", red: true },
  { key: "noresult", label: "هنوز بدون نتیجه" },
  { key: "moved", label: "رفته به سنجش بعدی" },
];

// D-208: به لیست دیگری منتقل شده ← این‌جا فقط سابقه است (نه جزء لیست، نه آمار)
const isMoved = (e) => !!e.moved_to_period_id && e.moved_to_period_id !== e.period_id;
const isArshad = (period) => period?.season === "سالانه_ارشد";

// کدام خانه‌ها خالی‌اند (برای قرمز کردن، SANJESH.md بخش ۳)
function missingFields(e, period) {
  const m = new Set();
  if (!e.phone) m.add("phone");
  if (!isArshad(period) && !e.level) m.add("level");
  if (!e.majors || e.majors.length === 0) m.add("majors");
  const both = e.education_system === "هردو";  // D-143: دو ثبت‌نام جدا
  if (both && !(e.majors_ak || []).length) m.add("majors");
  if (!e.education_system || e.education_system === "ندارد") m.add("education_system");
  if (!e.advisor_id) m.add("advisor");
  if (e.needs_alarm) {
    if (!e.tracking_no || (both && !e.tracking_no_ak)) m.add("tracking_no");
    if (!e.file_no || (both && !e.file_no_ak)) m.add("file_no");
  }
  return m;
}

const r1Badge = (r) => (!r ? <span className="muted">—</span> : r === "غیرمجاز" ? <span className="badge gray">غیرمجاز</span> : <span className="badge green">{r}</span>);
const r2Badge = (r) => (!r ? <span className="muted">—</span> : r === "مردود" ? <span className="badge gray">مردود</span> : <span className="badge green">قبول</span>);

function hoursLeft(period) {
  if (!period?.results_announce_at) return null;
  return Math.round((new Date(period.results_announce_at) - new Date()) / 3600000);
}

function PeriodModal({ onClose, onSaved }) {
  const [f, setF] = useState({ title: "", season: "بهمن", results_announce_at: "" });
  const [error, setError] = useState(null);
  const save = async () => {
    try {
      const p = await api.post("/sanjesh/periods", { ...f, results_announce_at: f.results_announce_at || null });
      onSaved(p);
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title="دوره‌ی سنجش جدید" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={!f.title}>ساخت دوره</button>
    </>}>
      <ErrorBox error={error} />
      <div className="form-grid">
        <Field label="عنوان" hint="مثلاً «لیست سنجش بهمن ۱۴۰۵»"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="نوع دوره">
          <select className="select" value={f.season} onChange={(e) => setF({ ...f, season: e.target.value })}>
            <option value="مهر">مهر</option><option value="بهمن">بهمن</option><option value="سالانه_ارشد">سالانه ارشد</option>
          </select>
        </Field>
        <Field label="زمان اعلام نتایج" hint="برای آلارم ۴۲ ساعته (به وقت تهران)">
          <DateTimePicker value={f.results_announce_at} onChange={(v) => setF({ ...f, results_announce_at: v })} />
        </Field>
      </div>
    </Modal>
  );
}

function EntryModal({ period, entry, onClose, onSaved }) {
  const { users, user } = useSession();
  const editing = !!entry;
  const [f, setF] = useState(() => ({
    full_name: entry?.full_name || "",
    national_id: entry?.national_id || "",
    phone: entry?.phone || "",
    level: entry?.level || "",
    majors: (entry?.majors || []).join("، "),
    education_system: entry?.education_system || "ندارد",
    same_time_peyvaste: entry?.same_time_peyvaste || false,
    advisor_id: entry?.advisor_id || user?.id || "",
    tracking_no: entry?.tracking_no || "",
    file_no: entry?.file_no || "",
    tracking_no_ak: entry?.tracking_no_ak || "",
    file_no_ak: entry?.file_no_ak || "",
    majors_ak: (entry?.majors_ak || []).join("، "),
    tracking_no_pv: entry?.tracking_no_pv || "",
    file_no_pv: entry?.file_no_pv || "",
    majors_pv: (entry?.majors_pv || []).join("، "),
    registration_status: entry?.registration_status || "در_انتظار",
    case_code: entry?.case_code || "",
    university: entry?.university || "",
    id_number: entry?.id_number || "",
    birth_year: entry?.birth_year || "",
  }));
  const [result, setResult] = useState({ result: entry?.result || "", result2: entry?.result2 || "", accepted_university: entry?.accepted_university || "" });
  // D-144: «هردو»: نتیجه‌ی جدای ثبت‌نام علمی‌کاربردی
  const [resultAk, setResultAk] = useState({ result: entry?.result_ak || "", result2: entry?.result2_ak || "", accepted_university: entry?.accepted_university_ak || "" });
  // D-149: ۰۵ + هم‌زمان پیوسته: نتیجه‌ی جدای پیوسته
  const [resultPv, setResultPv] = useState({ result: entry?.result_pv || "", result2: entry?.result2_pv || "", accepted_university: entry?.accepted_university_pv || "" });
  const pv = f.level === "05" && !!f.same_time_peyvaste;
  const resFailed = result.result === "غیرمجاز" || result.result2 === "مردود";
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      let case_id = entry?.case_id ?? null;
      const code = toEnDigits(f.case_code).trim();
      if (code && code !== entry?.case_code) {
        const found = await api.get("/cases", { q: code, page_size: 5 });
        const hit = found.items.find((c) => c.institute_code === code || c.agency_code === code);
        if (!hit) throw new Error(`پرونده‌ای با کد ${code} پیدا نشد`);
        case_id = hit.id;
      }
      if (!code) case_id = null;
      const body = {
        full_name: f.full_name.trim(),
        national_id: toEnDigits(f.national_id).trim(),
        phone: toEnDigits(f.phone).trim(),
        level: isArshad(period) ? null : f.level || null,
        majors: f.majors.split(/[،,]/).map((s) => s.trim()).filter(Boolean),
        education_system: f.education_system,
        same_time_peyvaste: f.level === "05" ? !!f.same_time_peyvaste : null,
        advisor_id: Number(f.advisor_id),
        tracking_no: toEnDigits(f.tracking_no).trim() || null,
        file_no: toEnDigits(f.file_no).trim() || null,
        // D-143: «هردو»: ثبت‌نام علمی‌کاربردی جدا (خانه‌های بالا = غیرانتفاعی)
        ...(f.education_system === "هردو" || entry?.education_system === "هردو" ? {
          tracking_no_ak: toEnDigits(f.tracking_no_ak).trim() || null,
          file_no_ak: toEnDigits(f.file_no_ak).trim() || null,
          majors_ak: f.majors_ak.split(/[،,]/).map((s) => s.trim()).filter(Boolean),
        } : {}),
        ...(pv || entry?.same_time_peyvaste ? {
          tracking_no_pv: toEnDigits(f.tracking_no_pv).trim() || null,
          file_no_pv: toEnDigits(f.file_no_pv).trim() || null,
          majors_pv: f.majors_pv.split(/[،,]/).map((s) => s.trim()).filter(Boolean),
        } : {}),
        registration_status: f.registration_status,
        university: f.university || null,
        id_number: toEnDigits(f.id_number).trim() || null,
        birth_year: toEnDigits(f.birth_year).trim() || null,
        case_id,
      };
      let saved = editing
        ? await api.patch(`/sanjesh/entries/${entry.id}`, body)
        : await api.post(`/sanjesh/periods/${period.id}/entries`, body);
      const sendResult = async (r, old, side) => {
        if (r.result === (old.result || "") && r.result2 === (old.result2 || "") && r.accepted_university === (old.accepted_university || "")) return null;
        const failed = r.result === "غیرمجاز" || r.result2 === "مردود";
        return api.post(`/sanjesh/entries/${entry.id}/result`, undefined, {
          result: r.result || "-", result2: r.result2 || "-",
          accepted_university: failed ? undefined : r.accepted_university || "",
          ...(side ? { side } : {}),
        });
      };
      if (editing) {
        saved = (await sendResult(result, entry, null)) || saved;
        if (f.education_system === "هردو") {
          saved = (await sendResult(resultAk, { result: entry.result_ak, result2: entry.result2_ak, accepted_university: entry.accepted_university_ak }, "ak")) || saved;
        }
        if (pv && entry.same_time_peyvaste) {
          saved = (await sendResult(resultPv, { result: entry.result_pv, result2: entry.result2_pv, accepted_university: entry.accepted_university_pv }, "pv")) || saved;
        }
      }
      onSaved(saved);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={editing ? "ویرایش داوطلب" : "افزودن داوطلب"} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy || !f.full_name || !f.national_id || !f.advisor_id}>{busy ? "در حال ذخیره…" : "ذخیره"}</button>
    </>}>
      <ErrorBox error={error} />
      <div className="form-grid">
        <Field label="نام و نام خانوادگی"><input className="input" value={f.full_name} onChange={set("full_name")} /></Field>
        <Field label="کد ملی"><input className="input num" inputMode="numeric" value={f.national_id} onChange={set("national_id")} /></Field>
        <Field label="شماره تماس"><input className="input num" inputMode="tel" value={f.phone} onChange={set("phone")} /></Field>
        <Field label="کد موسسه" hint="خالی = «کد موسسه ندارد»"><input className="input num" value={f.case_code} onChange={set("case_code")} /></Field>
        {!isArshad(period) && (
          <Field label="مقطع">
            <select className="select" value={f.level} onChange={set("level")}>
              <option value="">— انتخاب —</option>
              {Object.entries(LEVELS).map(([k, v]) => <option key={k} value={k}>{faDigits(k)} {v}</option>)}
            </select>
          </Field>
        )}
        {f.education_system !== "هردو" && <Field label="رشته(ها)" hint="با ویرگول جدا کنید"><input className="input" value={f.majors} onChange={set("majors")} /></Field>}
        <Field label="نظام آموزشی" hint={f.education_system === "هردو" ? "دو ثبت‌نام جدا: اطلاعات هر نظام پایین جدا ثبت می‌شود" : undefined}>
          <select className="select" value={f.education_system} onChange={set("education_system")}>
            <option value="ندارد">— انتخاب —</option>
            {SYSTEMS.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </Field>
        <Field label="دانشگاه انتخابی" hint="پیش از اعلام نتیجه؛ دانشگاه قبولی پایین در «نتیجه» ثبت می‌شود" group>
          <UniversitySelect system={f.education_system} value={f.university} onChange={(v) => setF({ ...f, university: v })} />
        </Field>
        <Field label="کارشناس">
          <select className="select" value={f.advisor_id} onChange={set("advisor_id")} disabled={!isAdmin(user) && !(editing && entry?.can_edit && entry?.advisor_id !== user?.id)}
            title={isAdmin(user) ? undefined : "هر کارشناس فقط داوطلب خودش را ثبت می‌کند"}>
            <option value="">— انتخاب —</option>
            {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        <Field label="شماره شناسنامه"><input className="input num" value={f.id_number} onChange={set("id_number")} /></Field>
        <Field label="سال تولد" hint="مثلاً ۱۳۸۰"><input className="input num" inputMode="numeric" maxLength={4} value={f.birth_year} onChange={set("birth_year")} /></Field>
        {f.education_system !== "هردو" && <>
          <Field label="شماره‌ی پیگیری سنجش"><input className="input num" value={f.tracking_no} onChange={set("tracking_no")} /></Field>
          <Field label="شماره‌ی پرونده‌ی سنجش"><input className="input num" value={f.file_no} onChange={set("file_no")} /></Field>
        </>}
        <Field label="وضعیت ثبت‌نام">
          <select className="select" value={f.registration_status} onChange={set("registration_status")}>
            {Object.entries(REG_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {f.level === "05" && (
          <label className="check"><input type="checkbox" checked={f.same_time_peyvaste} onChange={set("same_time_peyvaste")} />هم‌زمان در پیوسته هم ثبت‌نام شده</label>
        )}
      </div>
      {/* D-143: «هردو» = دو ثبت‌نام جدا؛ شماره پیگیری، شماره پرونده و رشته‌ی هر نظام جدا ثبت می‌شود */}
      {f.education_system === "هردو" && (
        <div className="form-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))" }}>
          {[["غیرانتفاعی", "", "yellow"], ["علمی‌کاربردی", "_ak", "blue"]].map(([label, sfx, tone]) => (
            <fieldset key={label} className="card" style={{ margin: 0, padding: 12, gap: 8, borderColor: `var(--${tone})` }}>
              <legend style={{ fontWeight: 700, padding: "0 6px" }}>ثبت‌نام {label}</legend>
              <Field label="رشته(ها)" hint="با ویرگول جدا کنید"><input className="input" value={f["majors" + sfx]} onChange={set("majors" + sfx)} /></Field>
              <Field label="شماره‌ی پیگیری سنجش"><input className="input num" value={f["tracking_no" + sfx]} onChange={set("tracking_no" + sfx)} /></Field>
              <Field label="شماره‌ی پرونده‌ی سنجش"><input className="input num" value={f["file_no" + sfx]} onChange={set("file_no" + sfx)} /></Field>
            </fieldset>
          ))}
        </div>
      )}
      {/* D-149: ثبت‌نام هم‌زمان پیوسته (قرارداد ۰۵) با شماره‌ها و رشته‌ی خودش */}
      {pv && (
        <fieldset className="card" style={{ margin: 0, padding: 12, gap: 8, borderColor: "var(--green)" }}>
          <legend style={{ fontWeight: 700, padding: "0 6px" }}>ثبت‌نام هم‌زمان کارشناسی پیوسته</legend>
          <div className="form-grid">
            <Field label="رشته(ها)ی پیوسته" hint="خالی = همان رشته‌های بالا"><input className="input" value={f.majors_pv} onChange={set("majors_pv")} /></Field>
            <Field label="شماره‌ی پیگیری سنجش پیوسته"><input className="input num" value={f.tracking_no_pv} onChange={set("tracking_no_pv")} /></Field>
            <Field label="شماره‌ی پرونده‌ی سنجش پیوسته"><input className="input num" value={f.file_no_pv} onChange={set("file_no_pv")} /></Field>
          </div>
        </fieldset>
      )}
      {editing && pv && entry?.same_time_peyvaste && (
        <ResultBlock title="نتیجه‌ی سنجش پیوسته" tone="green" system={f.education_system === "هردو" ? undefined : f.education_system} value={resultPv} onChange={setResultPv} />
      )}
      {editing && (f.education_system === "هردو" ? <>
        {/* D-144: نتیجه‌ی هر نظام جدا */}
        <ResultBlock title="نتیجه‌ی سنجش غیرانتفاعی" tone="yellow" system="غیرانتفاعی" value={result} onChange={setResult} />
        <ResultBlock title="نتیجه‌ی سنجش علمی‌کاربردی" tone="blue" system="علمی‌کاربردی" value={resultAk} onChange={setResultAk} />
      </> : <ResultBlock title={pv ? "نتیجه‌ی سنجش کاردانی (کاردانی، کارشناسی)" : "نتیجه‌ی سنجش"} system={f.education_system} value={result} onChange={setResult} />)}
    </Modal>
  );
}

// نتیجه‌ی سنجش (دوره‌ی اول، دوره‌ی دوم، دانشگاه پذیرفته‌شده). D-144: برای «هردو» دو بار، هر نظام جدا
function ResultBlock({ title, tone, system, value, onChange }) {
  const failed = value.result === "غیرمجاز" || value.result2 === "مردود";
  return (
    <fieldset style={{ border: `1px solid var(--${tone || "line"})`, borderRadius: 12, padding: 16 }}>
      <legend style={{ fontWeight: 800, padding: "0 6px" }}>{title}</legend>
      <div className="form-grid">
        <Field label="نتیجه‌ی دوره‌ی اول">
          <select className="select" value={value.result} onChange={(e) => onChange({ ...value, result: e.target.value })}>
            <option value="">— هنوز اعلام نشده —</option>
            {STAGE1.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </Field>
        <Field label="نتیجه‌ی دوره‌ی دوم">
          <select className="select" value={value.result2} onChange={(e) => onChange({ ...value, result2: e.target.value })}>
            <option value="">— هنوز اعلام نشده —</option>
            {STAGE2.map((r) => <option key={r} value={r}>{r === "مردود" ? "مردود (قبول نشده)" : r}</option>)}
          </select>
        </Field>
        {(value.result || value.result2) && !failed && (
          <Field label="دانشگاه / واحد پذیرفته‌شده" group><UniversitySelect system={system} value={value.accepted_university} onChange={(v) => onChange({ ...value, accepted_university: v })} /></Field>
        )}
      </div>
      {failed && <p className="muted" style={{ margin: "8px 0 0" }}>رکورد همین دوره می‌ماند؛ داوطلب در دوره‌ی سنجش بعد دوباره ثبت‌نام می‌شود (D-71).</p>}
    </fieldset>
  );
}

// D-88: داوطلب «مجاز» که پرونده دارد → لیست خدمات فعال (دوره‌ی خدمت تازه)
// D-109: حذف کل یک لیست سنجش (تکراری / اشتباهی) — فقط مدیر و دسترسی کل
function DeletePeriodModal({ period, onClose, onDone }) {
  const pv = useApi(() => api.get(`/sanjesh/periods/${period.id}/delete-preview`), [period.id]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try {
      await api.del(`/sanjesh/periods/${period.id}`);
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  const x = pv.data;
  return (
    <Modal title={`حذف «${faDigits(period.title)}»`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn danger" disabled={!x || busy} onClick={go}>{busy ? "در حال حذف…" : "حذف کامل این لیست"}</button>
    </>}>
      <ErrorBox error={error || pv.error} />
      {!x ? <Loading /> : (
        <>
          <div className="alarm red"><Icon name="warn" /><div className="txt"><strong>این کار برگشت ندارد.</strong>
            <span>لیست «{faDigits(x.title)}» با همه‌ی {faNum(x.entries)} ردیفش پاک می‌شود.</span></div></div>
          <ul style={{ margin: 0, paddingInlineStart: 20, lineHeight: 2 }}>
            <li>پرونده‌ها، اشخاص، قراردادها و دوره‌های خدمت دست نمی‌خورند ({faNum(x.with_case)} ردیف به پرونده وصل است).</li>
            {x.transferred > 0 && <li>{faNum(x.transferred)} نفر از این لیست به خدمات منتقل شده‌اند؛ دوره‌ی خدمتشان می‌ماند.</li>}
            <li>اگر لیست تکراری است، مطمئن شوید لیست درست جداگانه هست.</li>
          </ul>
        </>
      )}
    </Modal>
  );
}

// D-151: «انتقال به سنجش بعدی»: انتخاب یک لیست سنجش دیگر؛ اگر شخص آنجا هست روی همان ردیف می‌نشیند و جاهای خالی پر می‌شود
function MoveNextModal({ period, entry, periods, onClose, onDone }) {
  const choices = periods.filter((p) => p.id !== period.id);
  const [pid, setPid] = useState(entry.moved_to_period_id && entry.moved_to_period_id !== period.id ? entry.moved_to_period_id : "");
  const [q, setQ] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const shown = choices.filter((p) => !q || norm(p.title).includes(norm(q)));
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      setDone(await api.post(`/sanjesh/entries/${entry.id}/move-next`, { period_id: Number(pid) }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const target = choices.find((p) => p.id === Number(pid));
  if (done) {
    return (
      <Modal title="انتقال به سنجش بعدی انجام شد" onClose={() => onDone(null)} actions={<>
        <button className="btn" onClick={() => onDone(null)}>ماندن در همین لیست</button>
        <button className="btn primary" onClick={() => onDone(done)}>رفتن به {faDigits(target?.title || "لیست مقصد")}</button>
      </>}>
        <p style={{ margin: 0 }}>
          {done.merged
            ? <><strong>{done.full_name}</strong> از قبل در «{faDigits(target?.title)}» بود؛ روی همان ردیف نشست و فقط جاهای خالی‌اش پر شد.</>
            : <><strong>{done.full_name}</strong> در «{faDigits(target?.title)}» ثبت شد (ثبت‌نام «در انتظار»، بدون نتیجه و شماره‌ی پیگیری/پرونده).</>}
        </p>
        <p className="muted" style={{ margin: 0 }}>از این‌جا به بعد در این لیست و آمارش شمرده نمی‌شود. ردیفش با نتیجه برای سابقه می‌ماند: فیلتر «رفته به سنجش بعدی».</p>
      </Modal>
    );
  }
  return (
    <Modal title={`انتقال ${entry.full_name} به سنجش بعدی`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy || !pid}>{busy ? "در حال انتقال…" : "انتقال"}</button>
    </>}>
      <ErrorBox error={error} />
      <p className="muted" style={{ margin: 0 }}>لیست سنجشی را که این شخص باید در آن ثبت شود انتخاب کنید. اگر آنجا از قبل ردیف دارد (همان کد ملی)،
        ردیف تکراری ساخته نمی‌شود: روی همان می‌نشیند و جاهای خالی‌اش (رشته، تلفن، مقطع، نظام، دانشگاه و…) از این ردیف پر می‌شود.</p>
      {choices.length > 5 && <input className="input" placeholder="جستجوی لیست سنجش…" value={q} onChange={(e) => setQ(e.target.value)} />}
      {!choices.length ? <Empty>لیست سنجش دیگری نیست؛ اول لیست بعدی را بسازید (مدیر یا دسترسی کل).</Empty> : (
        <div role="radiogroup" aria-label="لیست سنجش مقصد" style={{ display: "grid", gap: 6, maxHeight: 280, overflowY: "auto" }}>
          {shown.map((p) => (
            <label key={p.id} className="check" style={{ margin: 0, padding: "8px 10px", border: "1px solid var(--line-2)", borderRadius: 8,
              background: Number(pid) === p.id ? "var(--blue-50)" : undefined }}>
              <input type="radio" name="next-period" checked={Number(pid) === p.id} onChange={() => setPid(p.id)} />
              {faDigits(p.title)}{p.id === entry.moved_to_period_id && <span className="badge blue" style={{ marginInlineStart: 6 }}>قبلاً به این منتقل شده</span>}
            </label>
          ))}
          {!shown.length && <span className="muted">چیزی پیدا نشد.</span>}
        </div>
      )}
    </Modal>
  );
}

// D-154: ادغام لیست تکراری در لیست دیگر (فقط مدیر و دسترسی کل)
function MergePeriodModal({ period, target, onClose, onDone }) {
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await api.post(`/sanjesh/periods/${period.id}/merge-into`, { target_id: target.id }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="ادغام لیست سنجش" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={run} disabled={busy}>{busy ? "در حال ادغام…" : "ادغام"}</button>
    </>}>
      <ErrorBox error={error} />
      <p style={{ margin: 0 }}>همه‌ی ردیف‌های «<strong>{faDigits(period.title)}</strong>» به «<strong>{faDigits(target.title)}</strong>» می‌روند.
        کسی که با همان کد ملی آنجا هست تکراری نمی‌شود: روی همان ردیف می‌نشیند و فقط جاهای خالی‌اش پر می‌شود.</p>
      <p className="muted" style={{ margin: 0 }}>بعد از ادغام «{faDigits(period.title)}» حذف می‌شود و نام «{faDigits(target.title)}» می‌ماند.
        ورود دوباره‌ی اکسل هم دیگر لیست تکراری نمی‌سازد. اگر می‌خواهید نام این لیست بماند، از لیست دیگر ادغام کنید.</p>
    </Modal>
  );
}

// D-162: «تشکیل پرونده» از لیست سنجش: ادامه با پرونده‌ی قبلی (همان کد، اگر قرارداد پوشش می‌دهد) یا پرونده‌ی تازه با نوع قرارداد
const CONTRACT_LEVELS = [["02", "کاردانی"], ["03", "کارشناسی"], ["05", "کاردانی، کارشناسی"], ["06", "کارشناسی پیوسته"], ["04", "کارشناسی ارشد"], ["01", "دیپلم"], ["07", "مهارت"]];
function FormCaseModal({ entry, onClose, onDone }) {
  const opts = useApi(() => api.get(`/sanjesh/entries/${entry.id}/case-options`), [entry.id]);
  const [choice, setChoice] = useState(null);
  const [f, setF] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const o = opts.data;
  useEffect(() => {
    if (!o) return;
    setChoice(o.suggest.mode === "continue" ? `c${o.suggest.case_id}` : "new");
    setF({ contract_level: o.suggest.contract_level || o.level || "", entry_year: o.entry_year, entry_term: o.entry_term, issue_code: true });
  }, [o]);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = choice === "new"
        ? { mode: "new", contract_level: f.contract_level, entry_year: Number(f.entry_year), entry_term: f.entry_term, issue_code: f.issue_code }
        : { mode: "continue", case_id: Number(choice.slice(1)) };
      onDone(await api.post(`/sanjesh/entries/${entry.id}/form-case`, body));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const STATUS = { SANJESH: "در سنجش", ACTIVE: "فعال", GRADUATED: "فارغ‌التحصیل", CANCELLED: "کنسل", DORMANT: "راکد" };
  return (
    <Modal title={`تشکیل پرونده برای ${entry.full_name}`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy || !choice || (choice === "new" && !f?.contract_level)}>{busy ? "در حال ثبت…" : "تشکیل پرونده"}</button>
    </>}>
      <ErrorBox error={error || opts.error} />
      {!o || !f ? <p className="muted">در حال بررسی پرونده‌های قبلی…</p> : <>
        <p className="muted" style={{ margin: 0 }}>مقطع این سنجش: <strong>{o.level_name || "—"}</strong>. اگر قرارداد قبلی همین مقطع را پوشش می‌دهد (مثلاً کاردانی‌کارشناسی که کاردانی‌اش تمام شده)، با همان کد ادامه بدهید؛ وگرنه پرونده‌ی تازه.</p>
        {o.ambiguous && <div className="alarm yellow">بیش از یک پرونده‌ی قبلی این مقطع را پوشش می‌دهد؛ خودتان انتخاب کنید.</div>}
        <div role="radiogroup" aria-label="نوع تشکیل پرونده" style={{ display: "grid", gap: 6 }}>
          {o.cases.map((c) => (
            <label key={c.case_id} className="check" style={{ margin: 0, padding: "8px 10px", border: "1px solid var(--line-2)", borderRadius: 8, opacity: c.covers ? 1 : 0.6 }}>
              <input type="radio" name="fc" disabled={!c.covers} checked={choice === `c${c.case_id}`} onChange={() => setChoice(`c${c.case_id}`)} />
              <span>ادامه با پرونده‌ی <span className="ltr">{faDigits(c.code || "بدون کد")}</span> — قرارداد {c.level_name} ({STATUS[c.status] || c.status})
                {!c.covers && <span className="muted"> · این مقطع را پوشش نمی‌دهد</span>}</span>
            </label>
          ))}
          <label className="check" style={{ margin: 0, padding: "8px 10px", border: "1px solid var(--line-2)", borderRadius: 8 }}>
            <input type="radio" name="fc" checked={choice === "new"} onChange={() => setChoice("new")} />
            <span>پرونده‌ی تازه با قرارداد تازه {o.cases.length ? "(کد تازه)" : ""}</span>
          </label>
        </div>
        {choice === "new" && o.cases.some((c) => c.covers && ["ACTIVE", "SANJESH"].includes(c.status)) && (
          <div className="alarm yellow" style={{ margin: 0 }}><span>این شخص همین حالا پرونده‌ی فعالی دارد که این مقطع را پوشش می‌دهد. پرونده‌ی تازه فقط وقتی درست است که <strong>قرارداد کاغذی تازه</strong> بسته شده باشد؛ وگرنه «ادامه با پرونده‌ی …» را بزنید تا یک نفر دو پرونده نشود.</span></div>
        )}
        {choice === "new" && (
          <div className="form-grid">
            <Field label="نوع قرارداد *" hint="از روی قرارداد کاغذی؛ کد بر اساس همین صادر می‌شود">
              <select className="select" value={f.contract_level} onChange={(e) => setF({ ...f, contract_level: e.target.value })}>
                <option value="">— انتخاب کنید —</option>
                {CONTRACT_LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </Field>
            <Field label="صدور کد موسسه">
              <label className="check" style={{ margin: 0 }}><input type="checkbox" checked={f.issue_code} onChange={(e) => setF({ ...f, issue_code: e.target.checked })} />همین حالا کد صادر شود</label>
            </Field>
            {f.issue_code && <>
              <Field label="سال"><YearSelect min={1400} value={f.entry_year} onChange={(v) => setF({ ...f, entry_year: v })} /></Field>
              <Field label="ورودی"><select className="select" value={f.entry_term} onChange={(e) => setF({ ...f, entry_term: e.target.value })}><option>مهر</option><option>بهمن</option></select></Field>
            </>}
          </div>
        )}
      </>}
    </Modal>
  );
}

function TransferModal({ period, entry, onClose, onDone }) {
  // D-144: «هردو»: نتیجه‌ی هر نظام جداست؛ اگر در هر دو قبول شده، اینجا انتخاب می‌شود کدام قبولی نهایی است
  // D-149: ۰۵ + پیوسته هم چند ثبت‌نام دارد: «پذیرش نهایی» کاردانی‌کارشناسی یا پیوسته
  const multi = entry.education_system === "هردو" || (entry.level === "05" && entry.same_time_peyvaste);
  const both = multi;
  const sides = multi ? (entry.passed_sides || []) : [];
  const SIDE = {
    ga: { label: entry.education_system === "هردو" ? "غیرانتفاعی" : "کاردانی، کارشناسی", uni: entry.accepted_university, majors: entry.majors || [], r: entry.result2 || entry.result },
    main: { label: entry.level === "05" ? "کاردانی، کارشناسی" : "همین ثبت‌نام", uni: entry.accepted_university, majors: entry.majors || [], r: entry.result2 || entry.result },
    ak: { label: "علمی‌کاربردی", uni: entry.accepted_university_ak, majors: entry.majors_ak || [], r: entry.result2_ak || entry.result_ak },
    pv: { label: "کارشناسی پیوسته", uni: entry.accepted_university_pv, majors: entry.majors_pv?.length ? entry.majors_pv : entry.majors || [], r: entry.result2_pv || entry.result_pv },
  };
  const [side, setSide] = useState(sides.length === 1 ? sides[0] : "");
  const pick = (sd) => (sd ? SIDE[sd] : { uni: entry.accepted_university, majors: entry.majors || [] });
  const [f, setF] = useState(() => ({
    entry_year: todayJ()[0],
    entry_term: period.season === "بهمن" ? "بهمن" : "مهر",
    accepted_university: (both ? (sides.length === 1 ? pick(sides[0]).uni : "") : entry.accepted_university) || "",
    major: (both ? (sides.length === 1 ? pick(sides[0]).majors[0] : "") : (entry.majors || [])[0]) || "",
    university_student_id: "",
  }));
  const [cr, setCr] = useState({ reason: "", note: "" });  // D-161
  const choose = (sd) => {
    setSide(sd);
    setF((x) => ({ ...x, accepted_university: pick(sd).uni || "", major: pick(sd).majors[0] || "" }));
  };
  const sideMajors = both ? (side ? pick(side).majors : []) : [];
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/sanjesh/entries/${entry.id}/to-services`, {
        entry_year: Number(f.entry_year), entry_term: f.entry_term,
        accepted_university: f.accepted_university.trim() || null, major: f.major.trim() || null,
        university_student_id: toEnDigits(f.university_student_id).trim() || null,
        ...(both && side ? { side } : {}),
        ...(entry.open_period ? { close_previous_reason: cr.reason, close_previous_note: cr.note.trim() || null } : {}),
      });
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const noUni = !["01", "07"].includes(entry.level) && !f.accepted_university.trim();
  const need = [both && !side && "انتخاب پذیرش نهایی", noUni && "دانشگاه", !f.major.trim() && "رشته",
    closeReasonMissing(entry.open_period, cr.reason, cr.note) && "دلیل بستن دوره‌ی قبلی"].filter(Boolean);
  return (
    <Modal title={`انتقال ${entry.full_name} به لیست خدمات`} onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={busy || need.length > 0}>{busy ? "در حال انتقال…" : "انتقال به لیست خدمات"}</button>
    </>}>
      <ErrorBox error={error} />
      <CloseReason openPeriod={entry.open_period} value={cr.reason} note={cr.note} onChange={(reason, note) => setCr({ reason, note })} />
      {both && (
        <Field label="پذیرش نهایی" hint={sides.length > 1 ? "در بیش از یک ثبت‌نام قبول شده؛ کدام وارد لیست خدمات شود؟" : "فقط در همین ثبت‌نام قبول شده"}>
          <select className="select" value={side} onChange={(e) => choose(e.target.value)} disabled={sides.length < 2}>
            {sides.length > 1 && <option value="">— انتخاب کنید —</option>}
            {sides.map((sd) => <option key={sd} value={sd}>{SIDE[sd].label}{SIDE[sd].uni ? ` · ${SIDE[sd].uni}` : ""} ({SIDE[sd].r})</option>)}
          </select>
        </Field>
      )}
      <p className="muted" style={{ margin: 0 }}>{!both && <>نتیجه: <strong>{entry.result2 || entry.result}</strong>. </>} با انتقال، برای پرونده‌ی <span className="ltr">{entry.case_code}</span> یک دوره‌ی خدمت تازه ساخته می‌شود و پرونده از «در سنجش» به «فعال (خدمات)» می‌رود.
        {entry.case_level === "05" && " برای کاردانی، کارشناسی: بار اول کاردانی، بار دوم کارشناسی."}</p>
      <div className="form-grid">
        <Field label="سال ورود">
          <YearSelect min={1400} value={f.entry_year} onChange={(v) => setF({ ...f, entry_year: v })} />
        </Field>
        <Field label="ورودی">
          <select className="select" value={f.entry_term} onChange={(e) => setF({ ...f, entry_term: e.target.value })}><option>مهر</option><option>بهمن</option></select>
        </Field>
        <Field label="دانشگاه / واحد پذیرفته‌شده" group><UniversitySelect system={both ? (["غیرانتفاعی", "علمی‌کاربردی"].includes(SIDE[side]?.label) ? SIDE[side].label : entry.education_system === "هردو" ? undefined : entry.education_system) : entry.education_system} value={f.accepted_university} onChange={(v) => setF({ ...f, accepted_university: v })} /></Field>
        <Field label="رشته *" hint={both && side ? `رشته‌های ثبت‌نام ${SIDE[side].label}: ${sideMajors.join("، ") || "—"}` : undefined}>
          <input className="input" list={both ? "tr-majors" : undefined} value={f.major} onChange={(e) => setF({ ...f, major: e.target.value })} />
          {both && <datalist id="tr-majors">{sideMajors.map((m) => <option key={m} value={m} />)}</datalist>}
        </Field>
        <Field label="شماره دانشجویی" hint="اگر هنوز ندارد خالی بگذارید"><input className="input num" value={f.university_student_id} onChange={(e) => setF({ ...f, university_student_id: e.target.value })} /></Field>
      </div>
      {need.length > 0 && <div className="alarm yellow" style={{ fontSize: 13 }}><span>بدون {need.join(" و ")} به لیست خدمات منتقل نمی‌شود.</span></div>}
    </Modal>
  );
}

// زمان اعلام نتایج بارها تمدید می‌شود (D-82)؛ آلارم ۴۲ ساعته از همین زمان حساب می‌شود
function PeriodEditModal({ period, onClose, onDone }) {
  const [f, setF] = useState({ title: period.title, results_announce_at: (period.results_announce_at || "").slice(0, 16) });
  const [error, setError] = useState(null);
  const save = async () => {
    try {
      await api.patch(`/sanjesh/periods/${period.id}`, { title: f.title, results_announce_at: f.results_announce_at || null });
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Modal title="ویرایش دوره‌ی سنجش" onClose={onClose} actions={<>
      <button className="btn" onClick={onClose}>انصراف</button>
      <button className="btn primary" onClick={save} disabled={!f.title}>ذخیره</button>
    </>}>
      <ErrorBox error={error} />
      <p className="muted" style={{ margin: 0 }}>اگر سازمان سنجش زمان اعلام نتایج را تمدید یا جابه‌جا کرد، همین‌جا عوض کنید تا آلارم ۴۲ ساعته درست بماند. <Link to="/news?filter=important">اطلاعیه‌های مهم سنجش</Link></p>
      <div className="form-grid">
        <Field label="عنوان"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="زمان اعلام نتایج" hint="به وقت تهران">
          <DateTimePicker value={f.results_announce_at} onChange={(v) => setF({ ...f, results_announce_at: v })} />
        </Field>
      </div>
    </Modal>
  );
}

export default function Sanjesh() {
  const [params, setParams] = useSearchParams();
  const periods = useApi(() => api.get("/sanjesh/periods"), []);
  const [periodId, setPeriodId] = useState(() => Number(params.get("period")) || null);  // D-130: از «کلیک روی وضعیت»
  const focus = Number(params.get("focus")) || null;
  const navigate = useNavigate();
  useEffect(() => {
    const p = Number(params.get("period"));
    if (p && p !== periodId) setPeriodId(p);
  }, [params.get("period")]); // eslint-disable-line react-hooks/exhaustive-deps
  const filter = params.get("filter") || "all";
  const [q, setQ] = useState("");
  const [modal, setModal] = useState(null); // {type:'period'} | {type:'entry', entry}
  const { user: me } = useSession();
  const owner = !!me?.is_owner; // D-101: حذف کامل فقط مالک سامانه

  const sorted = useMemo(() => [...(periods.data || [])].sort((a, b) => b.id - a.id), [periods.data]);
  useEffect(() => {
    if (!periodId && sorted.length) setPeriodId(sorted[0].id);
  }, [sorted, periodId]);
  const period = sorted.find((p) => p.id === periodId);

  const entries = useApi(() => (periodId ? api.get(`/sanjesh/periods/${periodId}/entries`) : Promise.resolve([])), [periodId]);
  const orphans = useApi(() => api.get("/sanjesh/orphans"), []);  // D-188
  const everyone = entries.data || [];
  const all = everyone.filter((e) => !isMoved(e));
  const counts = {
    all: all.length,
    incomplete: all.filter((e) => !e.is_complete).length,
    alarm: all.filter((e) => e.needs_alarm).length,
    complete: all.filter((e) => e.is_complete).length,
    cancelled: all.filter((e) => e.registration_status === "کنسل_کرده").length,
    accepted: all.filter((e) => e.passed).length,
    rejected: all.filter((e) => e.failed).length,
    noresult: all.filter((e) => !e.result && !e.result2 && !e.result_ak && !e.result2_ak).length,
    moved: everyone.length - all.length,
  };
  // D-117: فیلتر هر ستون
  const [colF, setColF] = useState({});
  const setCol = (k, v) => setColF((c) => ({ ...c, [k]: v }));
  const cols = COLS.filter(([k]) => !(k === "level" && isArshad(period)));
  const opts = useMemo(() => Object.fromEntries(cols.filter((c) => c[3]).map(([k, , get]) => [k, distinct(all.map(get))])), [all, period]); // eslint-disable-line react-hooks/exhaustive-deps
  const anyCol = Object.values(colF).some(Boolean);
  const resultFilter = params.get("result") || "";
  const setResultFilter = (v) => {
    const next = new URLSearchParams(params);
    if (v) next.set("result", v); else next.delete("result");
    setParams(next, { replace: true });
  };
  const needle = toEnDigits(q).trim();
  // جستجو منتقل‌شده‌ها را هم پیدا می‌کند تا کسی «گم» به نظر نرسد
  const shown = everyone.filter((e) => {
    if (focus && e.id === focus) return true;  // D-130: همان نفری که دنبالش آمدیم همیشه دیده شود
    if (isMoved(e) ? filter !== "moved" && !(needle && filter === "all") : filter === "moved") return false;
    if (filter === "incomplete" && e.is_complete) return false;
    if (filter === "alarm" && !e.needs_alarm) return false;
    if (filter === "complete" && !e.is_complete) return false;
    if (filter === "cancelled" && e.registration_status !== "کنسل_کرده") return false;
    if (filter === "accepted" && !e.passed) return false;
    if (filter === "rejected" && !e.failed) return false;
    if (filter === "noresult" && (e.result || e.result2 || e.result_ak || e.result2_ak)) return false;
    if (resultFilter && (resultFilter === "—" ? (e.result || e.result2 || e.result_ak || e.result2_ak || e.result_pv || e.result2_pv)
      : ![e.result, e.result2, e.result_ak, e.result2_ak, e.result_pv, e.result2_pv].includes(resultFilter))) return false;
    for (const [k, , get] of cols) if (colF[k] && !matches(get(e), colF[k])) return false;
    // D-122: جستجو در نام، کد ملی، تماس، کد موسسه، شماره پیگیری/پرونده و شماره شناسنامه (بی‌توجه به ی/ک، نیم‌فاصله و ارقام)
    if (needle && !norm([e.full_name, e.national_id, e.phone, e.case_code, e.tracking_no, e.file_no, e.tracking_no_ak, e.file_no_ak, e.id_number].filter(Boolean).join("|")).includes(norm(q))) return false;
    return true;
  });
  const hl = hoursLeft(period);
  useScrollToFocus(focus, shown.some((e) => e.id === focus));

  const [undoErr, setUndoErr] = useState(null);
  const undoMove = async (e) => {
    if (!window.confirm(`انتقال «${e.full_name}» لغو شود و دوباره جزء همین لیست باشد؟ ردیفش در «${faDigits(e.moved_to_title || "لیست بعدی")}» پاک نمی‌شود؛ اگر لازم نیست، همان‌جا جداگانه رسیدگی کنید.`)) return;
    setUndoErr(null);
    try { await api.post(`/sanjesh/entries/${e.id}/undo-move`); entries.reload(); } catch (x) { setUndoErr(x); }
  };
  const setFilter = (key) => {
    const next = new URLSearchParams(params);
    if (key === "all") next.delete("filter"); else next.set("filter", key);
    setParams(next, { replace: true });
  };

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>سنجش</h1></div>
        <button className="btn no-print" onClick={() => window.print()}>چاپ / PDF</button>
        {isAdmin(me) && <button className="btn outline no-print" onClick={() => setModal({ type: "period" })}>+ دوره‌ی جدید</button>}
        <button className="btn primary no-print" disabled={!period} onClick={() => setModal({ type: "entry" })}><Icon name="plus" size={18} />افزودن داوطلب</button>
      </header>

      <ErrorBox error={periods.error} />
      {(orphans.data || []).length > 0 && (
        <div className="alarm red no-print" style={{ alignItems: "flex-start" }}>
          <Icon name="warn" />
          <div className="txt">
            <strong>{faNum(orphans.data.length)} پرونده «در سنجش» هستند ولی در هیچ لیست سنجشی ثبت نشده‌اند؛ برای همین این‌جا دیده نمی‌شوند</strong>
            <span>مرحله‌ی آخر ثبت‌نام («ثبت در لیست سنجش») زده نشده. پرونده را باز کنید و «ثبت در یک دوره‌ی سنجش» را بزنید:</span>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
              {orphans.data.map((o) => (
                <Link key={o.case_id} className="badge red" to={`/cases/${o.case_id}`} title={`${levelLabel(o.level)} · ${o.advisor || ""} · ${faDigits(o.created_at)}`}>
                  {o.full_name}{o.code ? ` (${faDigits(o.code)})` : ""}
                </Link>
              ))}
            </div>
          </div>
        </div>
      )}
      {periods.loading && !periods.data && <Loading />}
      {periods.data && sorted.length === 0 && (
        <div className="card"><Empty>هنوز دوره‌ی سنجشی ساخته نشده. {isAdmin(me) ? "با «+ دوره‌ی جدید» اولین لیست را بسازید." : "ساخت لیست سنجش با مدیر یا دسترسی کل است."}</Empty></div>
      )}

      {period && (
        <>
          <div className="tabs no-print" role="tablist" aria-label="دوره‌های سنجش">
            {sorted.map((p) => (
              <button key={p.id} role="tab" className="tab" aria-selected={p.id === periodId} onClick={() => setPeriodId(p.id)}>{faDigits(p.title)}</button>
            ))}
          </div>

          {/* D-154: لیست تکراری (همان فصل، سال و نوع) ← ادغام در یکدیگر */}
          {isAdmin(me) && (period.similar || []).length > 0 && (
            <div className="alarm yellow no-print" style={{ alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              <Icon name="warn" size={16} />
              <span style={{ flex: 1 }}>این لیست با {period.similar.map((x) => `«${faDigits(x.title)}»`).join(" و ")} تکراری به نظر می‌رسد (همان فصل و سال).
                ادغام کنید تا یک لیست بماند؛ ردیف‌های همان کد ملی یکی می‌شوند.</span>
              {period.similar.map((x) => (
                <button key={x.id} className="btn sm outline" style={{ minHeight: 30 }} onClick={() => setModal({ type: "mergePeriod", target: x })}>
                  ادغام این لیست در «{faDigits(x.title)}»</button>
              ))}
            </div>
          )}
          <section aria-label="خلاصه‌ی دوره" style={{ display: "flex", flexWrap: "wrap", gap: 16 }}>
            <div className="card" style={{ flex: "2 1 320px", flexDirection: "row", flexWrap: "wrap", alignItems: "center" }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 4, marginInlineEnd: "auto" }}>
                <strong style={{ fontSize: 17 }}>{faDigits(period.title)}</strong>
                <span className="muted" style={{ fontSize: 13 }}>
                  {period.results_announce_at
                    ? "اعلام نتایج: " + new Date(period.results_announce_at).toLocaleString("fa-IR-u-ca-persian", { dateStyle: "long", timeStyle: "short" })
                    : "زمان اعلام نتایج هنوز ثبت نشده"}
                  {" "}<button className="btn sm no-print" style={{ minHeight: 28, marginInlineStart: 6 }} onClick={() => setModal({ type: "editPeriod" })}>ویرایش / تمدید</button>
                  {can(me, "sanjesh_delete_list") && <button className="btn sm danger outline no-print" style={{ minHeight: 28, marginInlineStart: 6 }} onClick={() => setModal({ type: "deletePeriod" })}>حذف این لیست</button>}
                </span>
              </div>
              {hl !== null && hl > 0 && hl <= 42 && (
                <span className="badge red" style={{ fontSize: 13, padding: "8px 14px" }}><Icon name="clock" size={16} />{faDigits(hl)} ساعت مانده — {faNum(counts.alarm)} نفر بدون شماره</span>
              )}
              {hl !== null && hl > 42 && <span className="badge blue" style={{ fontSize: 13, padding: "8px 14px" }}>{faDigits(Math.round(hl / 24))} روز تا اعلام نتایج</span>}
            </div>
            {[["کل داوطلبان", counts.all], ["کامل", counts.complete, "var(--green)"], ["ناقص", counts.incomplete, "var(--red-ink)"], ["کنسل کرده", counts.cancelled]].map(([l, n, c]) => (
              <div key={l} className="card" style={{ flex: "1 1 120px", gap: 4, ...(l === "ناقص" && n ? { background: "var(--red-50)", borderColor: "#F5C2C2" } : {}) }}>
                <span className="muted" style={{ fontSize: 13 }}>{l}</span>
                <strong style={{ fontSize: 26, color: c }}>{faNum(n)}</strong>
              </div>
            ))}
          </section>

          {/* D-146: آمار این لیست سنجش */}
          <SanjeshStats periodId={period.id} reloadKey={entries.data} />

          <section className="card" aria-label="فهرست داوطلبان">
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }} className="no-print">
              {FILTERS.filter((fl) => fl.key !== "moved" || counts.moved || filter === "moved").map((fl) => (
                <button key={fl.key} className={"chip" + (fl.red ? " red" : "")} aria-pressed={filter === fl.key} onClick={() => setFilter(fl.key)}>
                  {fl.label}<span className="chip-n">{faNum(counts[fl.key])}</span>
                </button>
              ))}
              <label className="sr-only" htmlFor="sres">نتیجه</label>
              <select id="sres" className="select" style={{ width: "auto", marginInlineStart: "auto" }} value={resultFilter} onChange={(e) => setResultFilter(e.target.value)} title="فیلتر بر اساس نتیجه‌ی دقیق">
                <option value="">نتیجه: همه</option>
                <optgroup label="دوره‌ی اول">{STAGE1.map((r) => <option key={r} value={r}>{r} ({faNum(all.filter((e) => e.result === r).length)})</option>)}</optgroup>
                <optgroup label="دوره‌ی دوم">{STAGE2.map((r) => <option key={r} value={r}>{r} ({faNum(all.filter((e) => e.result2 === r).length)})</option>)}</optgroup>
                <option value="—">بدون نتیجه ({faNum(counts.noresult)})</option>
              </select>
              <div className="search" style={{ minWidth: 220 }}>
                <Icon name="search" size={16} />
                <label className="sr-only" htmlFor="sq">جستجو در این لیست</label>
                <input id="sq" type="search" placeholder="نام، کد ملی، تماس، کد موسسه یا شماره پیگیری…" value={q} onChange={(e) => setQ(e.target.value)} />
              </div>
            </div>
            <ErrorBox error={entries.error || undoErr} />
            {anyCol && <button className="btn sm outline" style={{ alignSelf: "flex-start" }} onClick={() => setColF({})}>پاک کردن فیلتر ستون‌ها ({faNum(shown.length)} ردیف)</button>}
            {entries.loading && !entries.data ? <Loading /> : !everyone.length ? <Empty>این دوره هنوز داوطلبی ندارد.</Empty> : (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      {cols.map(([k, label]) => <th key={k} scope="col">{label}</th>)}
                      <th scope="col" className="no-print" title="ورود به پرونده">ورود به پرونده</th>
                      <th scope="col" className="no-print">لیست خدمات</th>
                      <th scope="col" className="no-print">اقدامات</th>
                    </tr>
                    <tr className="filter-row no-print">
                      {cols.map(([k, label]) => <th key={k}><ColumnFilter label={label} value={colF[k]} onChange={(v) => setCol(k, v)} options={opts[k]} /></th>)}
                      <th /><th /><th />
                    </tr>
                  </thead>
                  <tbody>
                    {!shown.length && <tr><td colSpan={cols.length + 2} className="muted" style={{ textAlign: "center", padding: 20 }}>ردیفی با این فیلترها نیست.</td></tr>}
                    {shown.map((e) => {
                      const miss = missingFields(e, period);
                      const moved = isMoved(e);
                      const cancelled = moved || e.registration_status === "کنسل_کرده";
                      const cell = (k, v, ltr) => (
                        <td className={(!cancelled && miss.has(k) ? "cell-missing " : "") + (ltr && v ? "ltr" : "")}>{!cancelled && miss.has(k) ? "خالی" : v || "—"}</td>
                      );
                      // D-143: «هردو»: هر نظام یک خط (غ = غیرانتفاعی، ع = علمی‌کاربردی)
                      const both = (k, ga, ak, ltr) => (
                        <td className={!cancelled && miss.has(k) ? "cell-missing" : ""} style={{ lineHeight: 1.7 }}>
                          {[["غ", ga, "غیرانتفاعی"], ["ع", ak, "علمی‌کاربردی"]].map(([t, v, title]) => (
                            <div key={t} title={title} style={{ whiteSpace: "nowrap" }}><span className="muted" style={{ fontSize: 11 }}>{t}: </span>
                              <span className={ltr && v ? "ltr" : v ? "" : "muted"}>{v || "خالی"}</span></div>
                          ))}
                        </td>
                      );
                      return (
                        <tr key={e.id} data-st={cancelled && !moved ? "CANCELLED" : e.failed ? "FAILED" : e.passed ? "PASSED" : "SANJESH"} className={"clickable" + (cancelled && !moved ? " row-red" : "") + (e.id === focus ? " row-focus" : "")} tabIndex={0}
                          onClick={() => setModal({ type: "entry", entry: e })}
                          onKeyDown={(ev) => ev.key === "Enter" && setModal({ type: "entry", entry: e })}>
                          <td style={{ fontWeight: 600 }}>{e.full_name}</td>
                          <td className="ltr">{e.national_id}</td>
                          <td className={e.id_number ? "ltr" : "muted"}>{e.id_number || "—"}</td>
                          <td className={e.birth_year ? "" : "muted"}>{e.birth_year ? faDigits(e.birth_year) : "—"}</td>
                          {cell("phone", e.phone, true)}
                          <td className={e.case_code ? "ltr" : "muted"}>{e.case_code || "کد موسسه ندارد"}</td>
                          {e.education_system === "هردو" ? both("tracking_no", e.tracking_no, e.tracking_no_ak, true) : cell("tracking_no", e.tracking_no, true)}
                          {e.education_system === "هردو" ? both("file_no", e.file_no, e.file_no_ak, true) : cell("file_no", e.file_no, true)}
                          {!isArshad(period) && cell("level", e.level ? levelLabel(e.level) : "")}
                          {e.education_system === "هردو" ? both("majors", (e.majors || []).join("، "), (e.majors_ak || []).join("، ")) : cell("majors", (e.majors || []).join("، "))}
                          <td className={!cancelled && miss.has("education_system") ? "cell-missing" : ""}>
                            {!cancelled && miss.has("education_system") ? "خالی" : (
                              <span style={{ display: "inline-flex", gap: 4, flexWrap: "wrap" }}>{e.education_system}
                                {e.same_time_peyvaste && <span className="badge blue" style={{ fontSize: 11 }}>+ پیوسته</span>}</span>
                            )}
                          </td>
                          <td>{e.accepted_university || (e.university ? <span title="دانشگاه انتخابی (هنوز نتیجه ندارد)">{e.university}</span> : <span className="muted">—</span>)}</td>
                          {cell("advisor", e.advisor_name)}
                          <td>{moved ? <span className="badge" title="در این لیست فقط سابقه است و در آمار شمرده نمی‌شود">رفته به سنجش بعدی</span> : cancelled ? <span className="badge solid-red">کنسل کرده</span>
                            : e.registration_status === "انجام_شد" ? <span className="badge green">انجام شد</span>
                            : <span className="badge yellow">در انتظار</span>}</td>
                          {e.education_system === "هردو" || (e.level === "05" && e.same_time_peyvaste) ? <>
                            {/* D-144/D-149: غ = غیرانتفاعی، ع = علمی‌کاربردی، ک = کاردانی‌کارشناسی، پ = پیوسته */}
                            {[[["result", "result_ak", "result_pv"], r1Badge], [["result2", "result2_ak", "result2_pv"], r2Badge]].map(([[a, b, c], badge]) => (
                              <td key={a} style={{ lineHeight: 1.9 }}>{[
                                ...(e.education_system === "هردو" ? [["غ", e[a]], ["ع", e[b]]] : [["ک", e[a]]]),
                                ...(e.level === "05" && e.same_time_peyvaste ? [["پ", e[c]]] : []),
                              ].map(([t, r]) => <div key={t} style={{ whiteSpace: "nowrap" }}><span className="muted" style={{ fontSize: 11 }}>{t}: </span>{badge(r)}</div>)}</td>
                            ))}
                          </> : <>
                            <td>{r1Badge(e.result)}</td>
                            <td>{r2Badge(e.result2)}</td>
                          </>}
                          <td onClick={(ev) => ev.stopPropagation()} style={{ textAlign: "center" }}><NoteCloud entry={e} onSaved={() => entries.reload()} /></td>
                          <td className="no-print" onClick={(ev) => ev.stopPropagation()} style={{ textAlign: "center" }}>
                            {e.case_id ? <button type="button" className="open-case" title="ورود به پرونده" aria-label={`ورود به پرونده‌ی ${e.full_name}`} onClick={() => navigate(`/cases/${e.case_id}`)}>🗂️</button>
                              : e.can_form_case ? <button type="button" className="btn sm" title="تشکیل پرونده (ادامه با کد قبلی یا پرونده‌ی تازه)" onClick={() => setModal({ type: "formCase", entry: e })}>تشکیل</button>
                              : <span className="muted" title="هنوز پرونده ندارد">—</span>}</td>
                          <td className="no-print" onClick={(ev) => ev.stopPropagation()}>
                            {e.transferred_period_id ? <span className="badge blue">منتقل شد</span>
                              : !e.passed ? <span className="muted">—</span>
                              : !e.case_id ? (e.can_form_case ? <button className="btn primary sm" onClick={() => setModal({ type: "formCase", entry: e })}>تشکیل پرونده</button>
                                : <span className="muted" style={{ fontSize: 12 }}>اول پرونده بسازید</span>)
                              : !e.can_transfer && ["SANJESH", "ACTIVE"].includes(e.case_status) ? <span className="muted" style={{ fontSize: 12 }} title="انتقال به لیست خدمات با مدیر، دسترسی کل یا کارشناس ستادیِ دانشگاه قبولی است">قبول — منتظر انتقال</span>
                              : e.case_status === "SANJESH" ? <button className="btn primary sm" onClick={() => setModal({ type: "transfer", entry: e })}>انتقال به لیست خدمات</button>
                              : ["ACTIVE", "GRADUATED"].includes(e.case_status) ? <button className="btn sm" title="مثلاً مرحله‌ی کارشناسیِ ۰۵ (اگر قرارداد پوشش ندهد، سامانه می‌گوید)" onClick={() => setModal({ type: "transfer", entry: e })}>دوره‌ی خدمت جدید</button>
                              : <Link className="btn sm" to={`/cases/${e.case_id}`}>پروفایل</Link>}
                          </td>
                          <td className="no-print" onClick={(ev) => ev.stopPropagation()}>
                            {e.withdraw_pending && <span className="badge yellow" title="منتظر تأیید مدیر یا دسترسی کل">در انتظار تأیید</span>}
                            {!e.withdraw_pending && e.case_status === "DORMANT" && <span className="badge">راکد</span>}{" "}
                            {moved && <button type="button" className="badge blue" style={{ border: 0, cursor: "pointer", marginBottom: 4 }}
                              title="رفتن به ردیف همین شخص در لیست بعدی" onClick={() => navigate(`/sanjesh?period=${e.moved_to_period_id}`)}>
                              سنجش بعدی: {faDigits(e.moved_to_title || "")}</button>}{" "}
                            <RowMenu name={e.full_name} items={[
                              e.can_form_case && { label: "تشکیل پرونده", icon: "folder", title: "ادامه با پرونده‌ی قبلی (همان کد) یا پرونده‌ی تازه با نوع قرارداد", onClick: () => setModal({ type: "formCase", entry: e }) },
                              moved && e.can_move_next && { label: "لغو انتقال (برگشت به این لیست)", icon: "refresh", title: "دوباره جزء همین لیست و آمارش می‌شود", onClick: () => undoMove(e) },
                              e.can_move_next && { label: "انتقال به سنجش بعدی", icon: "refresh", title: "ثبت این شخص در یک لیست سنجش دیگر", onClick: () => setModal({ type: "moveNext", entry: e }) },
                              !e.withdraw_pending && e.case_status !== "DORMANT" && { label: "انتقال (کنسلی)", icon: "userX", danger: true, title: "کنسلی / انصراف قطعی", onClick: () => setModal({ type: "withdraw", entry: e, space: "cancel" }) },
                              !e.withdraw_pending && e.case_status !== "DORMANT" && { label: "راکد", icon: "pause", title: "فریز موقت، مثلاً مشمول سربازی", onClick: () => setModal({ type: "withdraw", entry: e, space: "dormant" }) },
                              owner && { label: "حذف کامل", icon: "trash", danger: true, title: "حذف کامل این شخص از سامانه (فقط مالک سامانه)", onClick: () => setModal({ type: "purge", entry: e }) },
                            ]} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <div style={{ display: "flex", flexWrap: "wrap", gap: 18, fontSize: 12 }} className="muted">
              <span>خانه‌ی قرمز = فیلد اجباری خالی (ردیف ناقص)</span>
              <span>کنسلی / انصراف قطعی: دکمه‌ی «انتقال» (با تأیید مدیر، به صفحه‌ی «کنسلی / انصرافی» می‌رود) · فریز موقت (مثلاً سربازی): دکمه‌ی «راکد»</span>
              <span>روی هر ردیف بزنید تا ویرایش یا نتیجه ثبت شود</span>
              <span>داوطلب «مجاز» با دکمه‌ی «انتقال به لیست خدمات» وارد خدمات فعال می‌شود</span>
            </div>
          </section>
        </>
      )}

      {modal?.type === "period" && (
        <PeriodModal onClose={() => setModal(null)} onSaved={async (p) => { setModal(null); await periods.reload(); setPeriodId(p.id); }} />
      )}
      {modal?.type === "editPeriod" && period && (
        <PeriodEditModal period={period} onClose={() => setModal(null)} onDone={() => { setModal(null); periods.reload(); }} />
      )}
      {modal?.type === "transfer" && period && (
        <TransferModal period={period} entry={modal.entry} onClose={() => setModal(null)} onDone={() => { setModal(null); entries.reload(); }} />
      )}
      {modal?.type === "formCase" && period && (
        <FormCaseModal entry={modal.entry} onClose={() => setModal(null)} onDone={() => { setModal(null); entries.reload(); }} />
      )}
      {modal?.type === "moveNext" && period && (
        <MoveNextModal period={period} entry={modal.entry} periods={sorted} onClose={() => setModal(null)}
          onDone={(dest) => { setModal(null); entries.reload(); if (dest) navigate(`/sanjesh?period=${dest.period_id}&focus=${dest.id}`); }} />
      )}
      {modal?.type === "mergePeriod" && period && (
        <MergePeriodModal period={period} target={modal.target} onClose={() => setModal(null)}
          onDone={async (r) => { setModal(null); await periods.reload(); setPeriodId(r.target_id); }} />
      )}
      {modal?.type === "deletePeriod" && period && (
        <DeletePeriodModal period={period} onClose={() => setModal(null)} onDone={async () => { setModal(null); setPeriodId(null); await periods.reload(); }} />
      )}
      {modal?.type === "withdraw" && (
        <WithdrawModal name={modal.entry.full_name} entryId={modal.entry.id} space={modal.space} onClose={() => setModal(null)} onDone={() => { setModal(null); entries.reload(); }} />
      )}
      {modal?.type === "purge" && (
        <PurgeModal base={`/sanjesh/entries/${modal.entry.id}`} title={`حذف کامل ${modal.entry.full_name}`} onClose={() => setModal(null)}
          onDone={() => { setModal(null); entries.reload(); window.dispatchEvent(new Event("approvals-changed")); }} />
      )}
      {modal?.type === "entry" && period && (
        <EntryModal period={period} entry={modal.entry} onClose={() => setModal(null)} onSaved={() => { setModal(null); entries.reload(); }} />
      )}
    </>
  );
}
