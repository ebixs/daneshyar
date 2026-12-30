import PageIcon from "../components/PageIcon.jsx";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBox, Field, Empty } from "../components/ui.jsx";
import { FinanceForm, PlanPreview, emptyFinance, financeToRequest } from "../components/Finance.jsx";
import Icon from "../components/Icon.jsx";
import { ContractNo, EducationFields, PersonInput, cleanEducation, idSeriesError, normIdSeries } from "../components/PersonFields.jsx";
import { stageLevel } from "../lib/education.js";
import { api } from "../lib/api.js";
import { useApi } from "../lib/useApi.js";
import { matchPeriod } from "../lib/sanjeshMatch.js";
import { isAdmin, useSession } from "../lib/session.jsx";
import {
  CASE_STATUS, CONTRACT_TYPE_FOR_LEVEL, DIRECT_LEVELS, DOC_STATUS, LEVELS, caseCode, faDigits, levelLabel, toEnDigits,
} from "../lib/format.js";

const STEPS = ["بررسی فرد تکراری", "مقطع و نظام", "فرم ثبت‌نام", "صدور کد موسسه و پوشه", "بخش مالی", "مدارک", "تأیید و چاپ"];
const jalaliYear = () => Number(new Intl.DateTimeFormat("en-u-ca-persian", { year: "numeric" }).format(new Date()).replace(/\D/g, ""));
const NEEDS_SYSTEM = (level) => !["01", "07", "04"].includes(level); // دیپلم، مهارت و ارشد نظام جدا ندارند

// اعتبارسنجی کد ملی ایران (رقم کنترل)
function validNationalId(id) {
  if (!/^\d{10}$/.test(id) || /^(\d)\1{9}$/.test(id)) return false;
  const sum = id.slice(0, 9).split("").reduce((s, d, i) => s + Number(d) * (10 - i), 0);
  const r = sum % 11;
  const check = Number(id[9]);
  return r < 2 ? check === r : check === 11 - r;
}

const PERSON_SECTIONS = [
  { key: "identity", title: "مشخصات هویتی", fields: [["first_name", "نام", true], ["last_name", "نام خانوادگی", true], ["father_name", "نام پدر"], ["issued_from", "صادره از"], ["id_number", "شماره شناسنامه"], ["id_series", "سری و سریال شناسنامه"], ["birth_date", "تاریخ تولد"], ["phone_mobile", "تلفن همراه", true, "09123456789"]] },
  { key: "contact", title: "تماس و نشانی", fields: [["phone_landline", "تلفن ثابت"], ["province", "استان"], ["city", "شهر"], ["postal_code", "کد پستی"], ["address", "نشانی"], ["email", "ایمیل"]] },
  { key: "extra", title: "دین، سهمیه و نظام وظیفه", fields: [["religion", "دین"], ["quota", "سهمیه"], ["military_service_code", "کد نظام وظیفه"]] },
  { key: "education", title: "سوابق تحصیلی و انتخاب رشته (مثل تقاضانامه‌ی سنجش)", fields: [] },
];



// D-88: پرونده‌ی تازه (به‌جز دیپلم و مهارت) اول «در سنجش» است؛ همین‌جا در لیست یک دوره‌ی سنجش ثبت می‌شود
function SanjeshEnroll({ caseRec, person, plan }) {
  const periods = useApi(() => api.get("/sanjesh/periods"), []);
  const sorted = [...(periods.data || [])].sort((a, b) => b.id - a.id);
  const [f, setF] = useState({ period_id: "", majors: "", phone: person.phone_mobile || "", tracking_no: "", file_no: "" });
  const [done, setDone] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  // D-148: لیست سنجش از روی سال/ورودی کد و مقطع (ارشد ← لیست سالانه‌ی ارشد همان سال)؛ اگر نبود، خودتان انتخاب کنید
  const { ce, match, want } = matchPeriod(sorted, caseRec, plan.level);
  const pid = f.period_id || "";  // D-149: کاربر خودش از لیست‌های موجود انتخاب می‌کند (پیشنهاد از روی کد علامت می‌خورد)
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const period = sorted.find((p) => String(p.id) === String(pid));
      const e = await api.post(`/sanjesh/periods/${pid}/entries`, {
        full_name: `${person.first_name} ${person.last_name}`.trim(),
        national_id: caseRec.national_id || toEnDigits(person.national_id || ""),
        phone: toEnDigits(f.phone).trim(),
        person_id: caseRec.person_id, case_id: caseRec.id,
        level: period?.season === "سالانه_ارشد" ? null : plan.level,
        majors: f.majors.split(/[،,]/).map((x) => x.trim()).filter(Boolean),
        education_system: NEEDS_SYSTEM(plan.level) ? plan.education_system : "ندارد",
        same_time_peyvaste: plan.level === "05" ? !!plan.same_time_peyvaste : null,
        advisor_id: Number(plan.advisor_id),
        tracking_no: toEnDigits(f.tracking_no).trim() || null,
        file_no: toEnDigits(f.file_no).trim() || null,
      });
      setDone({ entry: e, period });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (done) return (
    <div className="alarm green"><Icon name="check" /><div className="txt"><strong>{done.entry?.merged
      ? `از قبل در «${faDigits(done.period?.title)}» بود؛ به همان ردیف وصل شد و فقط خانه‌های خالی پر شد.`
      : `در «${faDigits(done.period?.title)}» ثبت شد.`}</strong>
      <span>بعد از اعلام نتیجه‌ی «مجاز»، از صفحه‌ی سنجش دکمه‌ی «انتقال به لیست خدمات» را بزنید.</span></div>
      <Link className="btn sm" to="/sanjesh">رفتن به سنجش</Link></div>
  );
  return (
    <fieldset style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 16 }}>
      <legend style={{ fontWeight: 800, padding: "0 6px" }}>ثبت در لیست سنجش</legend>
      <div className="alarm yellow" style={{ marginTop: 0 }}><Icon name="warn" /><span>تا «ثبت در لیست سنجش» زده نشود، این داوطلب در صفحه‌ی سنجش دیده نمی‌شود (D-188).</span></div>
      <ErrorBox error={error} />
      {periods.data && sorted.length === 0 ? (
        <p className="muted" style={{ margin: 0 }}>هنوز دوره‌ی سنجشی ساخته نشده؛ ساخت لیست سنجش با مدیر یا دسترسی کل است (صفحه‌ی <Link to="/sanjesh">سنجش</Link>).</p>
      ) : (
        <>
          <div className="form-grid">
            <Field label="دوره‌ی سنجش *" hint={match ? `پیشنهاد از روی کد: ${faDigits(match.title)}` : undefined}>
              <select className="select" value={pid} onChange={(e) => setF({ ...f, period_id: e.target.value })}>
                <option value="">— لیست سنجش را انتخاب کنید —</option>
                {sorted.map((p) => <option key={p.id} value={p.id}>{faDigits(p.title)}{match?.id === p.id ? " (پیشنهاد از روی کد)" : ""}</option>)}
              </select>
            </Field>
            <Field label="رشته(ها)" hint="با ویرگول جدا کنید"><input className="input" value={f.majors} onChange={(e) => setF({ ...f, majors: e.target.value })} /></Field>
            <Field label="شماره تماس"><input className="input num" inputMode="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
            <Field label="شماره‌ی پیگیری سنجش" hint="اگر هنوز ندارد خالی بماند"><input className="input num" value={f.tracking_no} onChange={(e) => setF({ ...f, tracking_no: e.target.value })} /></Field>
            <Field label="شماره‌ی پرونده‌ی سنجش"><input className="input num" value={f.file_no} onChange={(e) => setF({ ...f, file_no: e.target.value })} /></Field>
          </div>
          {ce && !match && periods.data && (
            <div className="alarm yellow" style={{ margin: 0 }}><Icon name="warn" /><div className="txt">
              <strong>لیست سنجش {faDigits(want)} هنوز ساخته نشده</strong>
              <span>ساخت لیست سنجش جدید با مدیر یا دسترسی کل است؛ یا اگر عمداً لیست دیگری است، از فهرست بالا انتخاب کنید.</span></div></div>
          )}
          <div><button className="btn primary" disabled={busy || !pid || !f.phone} onClick={save}>{busy ? "در حال ثبت…" : "ثبت در لیست سنجش"}</button></div>
        </>
      )}
    </fieldset>
  );
}

// D-165: پیش از ساخت شخص تازه: کسی با همین نام در سامانه هست؟ (جلوی ثبت دوباره‌ی یک نفر با کد ملی دیگر)
function SimilarNames({ name }) {
  const [m, setM] = useState([]);
  useEffect(() => {
    setM([]);
    if (name.trim().length < 5) return undefined;
    const t = setTimeout(() => api.get("/data-quality/similar", { name }).then((r) => setM(r.matches || [])).catch(() => {}), 500);
    return () => clearTimeout(t);
  }, [name]);
  if (!m.length) return null;
  return (
    <div className="alarm yellow"><Icon name="warn" /><div className="txt">
      <strong>با همین نام {faDigits(m.length)} نفر در سامانه هست. اگر همین شخص است، با کد ملی خودش جستجو کنید تا دو بار ثبت نشود.</strong>
      <span>{m.slice(0, 5).map((p) => (
        <span key={p.person_id} style={{ display: "inline-block", marginInlineEnd: 12 }}>{p.name} <span className="ltr muted">{faDigits(p.national_id)}</span>
          {p.cases?.[0] && <> · <Link to={`/cases/${p.cases[0].case_id}`} target="_blank">پرونده</Link></>}</span>
      ))}</span>
    </div></div>
  );
}

export default function Register() {
  const { users, user } = useSession();
  const agencies = useApi(() => api.get("/agencies"), []);
  const [step, setStep] = useState(0);
  const [status, setStatus] = useState({}); // step -> done | skipped
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  // وضعیت ویزارد
  const [nid, setNid] = useState("");
  const [existing, setExisting] = useState(null); // {person, cases}
  const [closePrev, setClosePrev] = useState(false); // D-112
  const hasActive = !!existing?.cases?.some((c) => c.status === "ACTIVE");
  const [checked, setChecked] = useState(false);
  // D-128: کارشناس جذب = خود کاربر؛ فقط مدیر و دسترسی کل برای کارشناس دیگر ثبت‌نام می‌کنند
  const pickAdvisor = isAdmin(user);
  const [plan, setPlan] = useState({ level: "", education_system: "ندارد", agency_id: "", same_time_peyvaste: false, advisor_id: user?.id || "" });
  const [person, setPerson] = useState({ gender: "" });
  const [skipped, setSkipped] = useState({});
  const [caseRec, setCaseRec] = useState(null);
  const [codeForm, setCodeForm] = useState({ year: jalaliYear(), entry: "01" });
  const [finance, setFinance] = useState(emptyFinance());
  const [contract, setContract] = useState(null);
  const [docs, setDocs] = useState([]);

  const go = (n, mark) => {
    if (mark) setStatus((s) => ({ ...s, [step]: mark }));
    setError(null);
    setStep(n);
  };
  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(e);
      return null;
    } finally {
      setBusy(false);
    }
  };

  // ---- مرحله ۱
  const checkPerson = () => run(async () => {
    const id = toEnDigits(nid).trim();
    try {
      const p = await api.get(`/people/by-national-id/${id}`);
      const cases = await api.get(`/people/${p.id}/cases`);
      setExisting({ person: p, cases });
      setPerson(p);
    } catch (e) {
      if (e.status !== 404) throw e;
      setExisting(null);
      setPerson({ national_id: id, gender: "" });
    }
    setChecked(true);
  });

  // ---- مرحله ۳: ساخت/به‌روزرسانی شخص و ساخت پرونده
  const savePersonAndCase = () => run(async () => {
    const body = {};
    PERSON_SECTIONS.forEach((sec) => {
      if (skipped[sec.key]) return; // بخش ردشده ذخیره نمی‌شود و روی چاپ خالی می‌ماند
      sec.fields.forEach(([k]) => { if (person[k]) body[k] = String(person[k]).trim(); });
    });
    if (body.id_series) body.id_series = normIdSeries(body.id_series);
    if (!skipped.education) {
      const edu = cleanEducation(person.education_info);
      if (edu) body.education_info = edu;
    }
    ["birth_date", "phone_mobile", "phone_landline", "postal_code", "id_number"].forEach((k) => { if (body[k]) body[k] = toEnDigits(body[k]); });
    if (person.gender) body.gender = person.gender;
    let p;
    if (existing) {
      p = await api.patch(`/people/${existing.person.id}`, body);
    } else {
      p = await api.post("/people", { ...body, national_id: toEnDigits(nid).trim() });
    }
    const c = await api.post("/cases", {
      person_id: p.id,
      level: plan.level,
      education_system: NEEDS_SYSTEM(plan.level) ? plan.education_system : "ندارد",
      advisor_id: Number(plan.advisor_id),
      agency_id: plan.agency_id ? Number(plan.agency_id) : null,
      same_time_peyvaste: plan.level === "05" ? !!plan.same_time_peyvaste : null,
      close_previous: !!(existing && closePrev),
    });
    setCaseRec(c);
    setStatus((s) => ({ ...s, 2: Object.values(skipped).some(Boolean) ? "skipped" : "done" }));
    setStep(3);
  });

  // ---- مرحله ۴
  const allocate = () => run(async () => {
    const c = await api.post(`/cases/${caseRec.id}/allocate-code`, { year: Number(codeForm.year), entry: caseRec.agency_id ? null : codeForm.entry });
    setCaseRec(c);
  });
  const makeFolder = () => run(async () => setCaseRec(await api.post(`/cases/${caseRec.id}/create-folder`)));

  // ---- مرحله ۵
  const contractType = CONTRACT_TYPE_FOR_LEVEL(plan.level);
  const saveContract = () => run(async () => {
    setContract(await api.post(`/cases/${caseRec.id}/contracts`, financeToRequest(finance, contractType)));
    setDocs(await api.get(`/cases/${caseRec.id}/documents`));
    go(5, "done");
  });
  const toDocs = async (mark) => {
    if (caseRec) setDocs(await api.get(`/cases/${caseRec.id}/documents`).catch(() => []));
    go(5, mark);
  };
  const setDoc = (d, st) => run(async () => {
    const nd = await api.patch(`/cases/${caseRec.id}/documents/${d.id}`, { status: st });
    setDocs((list) => list.map((x) => (x.id === nd.id ? nd : x)));
  });

  const resetAll = () => {
    setStep(0); setStatus({}); setNid(""); setExisting(null); setChecked(false);
    setPlan({ level: "", education_system: "ندارد", agency_id: "", same_time_peyvaste: false, advisor_id: user?.id || "" });
    setPerson({ gender: "" }); setSkipped({}); setCaseRec(null); setFinance(emptyFinance()); setContract(null); setDocs([]); setError(null);
  };

  const nidOk = validNationalId(toEnDigits(nid).trim());
  const advisorId = pickAdvisor ? (plan.advisor_id || user?.id || "") : (user?.id || "");
  const code = caseCode(caseRec);

  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow">
          <h1>ثبت‌نام جدید</h1>
          {caseRec && (
            <span className="muted">{person.first_name} {person.last_name} · {levelLabel(plan.level)}
              {code && <> · کد <span className="ltr" style={{ color: "var(--blue)", fontWeight: 700 }}>{code}</span></>}
              {contract && <> · قرارداد <ContractNo value={contract.contract_no} /></>}</span>
          )}
        </div>
        {step > 0 && <button className="btn no-print" onClick={resetAll}>شروع دوباره</button>}
      </header>

      <ol className="stepper" aria-label="مراحل ثبت‌نام">
        {STEPS.map((label, i) => (
          <li key={label} aria-current={i === step ? "step" : undefined}
            className={i === step ? "current" : status[i] === "done" ? "done" : status[i] === "skipped" ? "skipped" : ""}>
            <span className="dot" aria-hidden="true">{status[i] === "done" && i !== step ? "✓" : status[i] === "skipped" && i !== step ? "!" : faDigits(i + 1)}</span>
            <span style={{ display: "flex", flexDirection: "column" }}>{label}{status[i] === "skipped" && <span style={{ fontSize: 11, color: "var(--yellow-ink)", fontWeight: 500 }}>رد شد</span>}</span>
          </li>
        ))}
      </ol>

      <ErrorBox error={error} />

      {/* ---------------- ۱. فرد تکراری ---------------- */}
      {step === 0 && (
        <section className="card" style={{ maxWidth: 760 }}>
          <h2>۱. بررسی فرد تکراری</h2>
          <p className="muted" style={{ margin: 0 }}>اول کد ملی را وارد کنید تا اگر این شخص قبلاً پرونده داشته، پیدا شود (فاز ۱۶).</p>
          <form style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); if (nidOk) checkPerson(); }}>
            <Field label="کد ملی" error={nid && !nidOk ? "کد ملی معتبر نیست (۱۰ رقم با رقم کنترل درست)" : null}>
              <input className="input num" inputMode="numeric" maxLength={10} value={nid} onChange={(e) => { setNid(e.target.value); setChecked(false); }} style={{ width: 220 }} />
            </Field>
            <button className="btn primary" disabled={!nidOk || busy}>بررسی</button>
          </form>
          {checked && !existing && (
            <div className="alarm green"><Icon name="check" /><div className="txt"><strong>این کد ملی در سامانه نیست.</strong><span>یک شخص جدید ساخته می‌شود.</span></div>
              <button className="btn primary" onClick={() => { setPlan((p) => ({ ...p, advisor_id: advisorId })); go(1, "done"); }}>ادامه</button></div>
          )}
          {checked && existing && (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div className="alarm yellow"><Icon name="warn" /><div className="txt">
                <strong>{existing.person.first_name} {existing.person.last_name} قبلاً در سامانه است.</strong>
                <span>خدمات فقط طبق قرارداد است. اگر قرارداد فعلی این مقطع را پوشش می‌دهد (مثل ۰۵: کاردانی بعد کارشناسی) از پروفایل همان پرونده «دوره‌ی خدمت جدید» بزنید. مقطع جدید (مثلاً کاردانی ← کارشناسی، یا بعد از کارشناسی ← ارشد) قرارداد و کد موسسه‌ی جدید می‌خواهد و پرونده‌ی فعال قبلی فارغ‌التحصیل اعلام می‌شود.</span></div></div>
              {existing.cases.length > 0 && (
                <div className="table-wrap"><table className="data">
                  <thead><tr><th>کد موسسه</th><th>مقطع</th><th>وضعیت</th><th></th></tr></thead>
                  <tbody>{existing.cases.map((c) => (
                    <tr key={c.id}><td className="ltr">{caseCode(c) || "بدون کد"}</td><td>{levelLabel(c.level)}</td><td>{CASE_STATUS[c.status]}</td>
                      <td><Link className="btn sm" to={`/cases/${c.id}`}>پروفایل این پرونده</Link></td></tr>
                  ))}</tbody>
                </table></div>
              )}
              {hasActive && (
                <label className="check"><input type="checkbox" checked={closePrev} onChange={(e) => setClosePrev(e.target.checked)} />
                  قرارداد قبلی تمام است؛ پرونده‌ی فعال قبلی ({existing.cases.filter((c) => c.status === "ACTIVE").map((c) => caseCode(c) || "بدون کد").join("، ")}) فارغ‌التحصیل اعلام شود</label>
              )}
              <div><button className="btn primary" disabled={hasActive && !closePrev} onClick={() => { setPlan((p) => ({ ...p, advisor_id: advisorId })); go(1, "done"); }}>پرونده‌ی جدید (قرارداد و کد جدید) برای همین شخص</button></div>
            </div>
          )}
        </section>
      )}

      {/* ---------------- ۲. مقطع و نظام ---------------- */}
      {step === 1 && (
        <section className="card" style={{ maxWidth: 900 }}>
          <h2>۲. مقطع و نظام</h2>
          <div className="form-grid">
            <Field label="مقطع">
              <select className="select" value={plan.level} onChange={(e) => setPlan({ ...plan, level: e.target.value })}>
                <option value="">— انتخاب —</option>
                {Object.entries(LEVELS).map(([k, v]) => <option key={k} value={k}>{faDigits(k)} {v}</option>)}
              </select>
            </Field>
            {NEEDS_SYSTEM(plan.level) && (
              <Field label="نظام آموزشی">
                <select className="select" value={plan.education_system} onChange={(e) => setPlan({ ...plan, education_system: e.target.value })}>
                  <option value="ندارد">— انتخاب —</option><option>علمی‌کاربردی</option><option>غیرانتفاعی</option><option>هردو</option>
                </select>
              </Field>
            )}
            <Field label="موسسه یا نمایندگی">
              <select className="select" value={plan.agency_id} onChange={(e) => setPlan({ ...plan, agency_id: e.target.value })}>
                <option value="">موسسه</option>
                {(agencies.data || []).map((a) => <option key={a.id} value={a.id}>نمایندگی {a.name} ({faDigits(a.code)})</option>)}
              </select>
            </Field>
            <Field label="کارشناس جذب">
              <select className="select" value={plan.advisor_id} disabled={!pickAdvisor} title={pickAdvisor ? undefined : "هر کارشناس فقط دانشجوی خودش را ثبت‌نام می‌کند"} onChange={(e) => setPlan({ ...plan, advisor_id: e.target.value })}>
                <option value="">— انتخاب —</option>
                {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
              </select>
            </Field>
          </div>
          {plan.level === "05" && (
            <label className="check"><input type="checkbox" checked={plan.same_time_peyvaste} onChange={(e) => setPlan({ ...plan, same_time_peyvaste: e.target.checked })} />هم‌زمان در سنجش کارشناسی پیوسته هم ثبت‌نام شود (D-19، D-62)</label>
          )}
          {users.length === 0 && <div className="alarm yellow">هنوز کاربری ساخته نشده؛ از پایین منوی کناری «+ کاربر جدید» بزنید.</div>}
          <div style={{ display: "flex", gap: 10, borderTop: "1px solid var(--line)", paddingTop: 12 }}>
            <button className="btn" onClick={() => go(0)}>مرحله‌ی قبل</button>
            {/* تازه‌کار نمی‌داند چرا «ادامه» خاکستری است */}
            <span className="muted" style={{ marginInlineStart: "auto", alignSelf: "center", fontSize: 12 }}>
              {!plan.level ? "مقطع را انتخاب کنید" : !plan.advisor_id ? "کارشناس جذب را انتخاب کنید" : NEEDS_SYSTEM(plan.level) && plan.education_system === "ندارد" ? "نظام آموزشی را انتخاب کنید" : ""}</span>
            <button className="btn primary" disabled={!plan.level || !plan.advisor_id || (NEEDS_SYSTEM(plan.level) && plan.education_system === "ندارد")} onClick={() => go(2, "done")}>ادامه</button>
          </div>
        </section>
      )}

      {/* ---------------- ۳. فرم ثبت‌نام ---------------- */}
      {step === 2 && (
        <section className="card" style={{ maxWidth: 1000 }}>
          <h2>۳. فرم ثبت‌نام</h2>
          <p className="muted" style={{ margin: 0 }}>هر بخش را می‌شود پر کرد یا رد کرد؛ بخش ردشده روی فرم چاپی خالی می‌ماند (D-16). نام و نام خانوادگی اجباری است.</p>
          {PERSON_SECTIONS.map((sec) => (
            <fieldset key={sec.key} style={{ border: "1px solid var(--line)", borderRadius: 12, padding: 16, opacity: skipped[sec.key] ? 0.55 : 1 }}>
              <legend style={{ fontWeight: 800, padding: "0 6px" }}>{sec.title}</legend>
              {sec.key !== "identity" && (
                <label className="check"><input type="checkbox" checked={!!skipped[sec.key]} onChange={(e) => setSkipped({ ...skipped, [sec.key]: e.target.checked })} />این بخش فعلاً رد شود</label>
              )}
              {sec.key === "education" ? (
                <EducationFields value={person.education_info} disabled={skipped.education} stage={plan.level ? stageLevel(plan.level, []) : undefined} onChange={(v) => setPerson({ ...person, education_info: v })} />
              ) : <div className="form-grid">
                {sec.fields.map(([k, l, req, ph]) => (
                  <Field key={k} label={l + (req ? " *" : "")} error={k === "id_series" ? idSeriesError(person[k], existing?.person?.id_series) : null}>
                    <PersonInput k={k} value={person[k]} ph={ph} disabled={skipped[sec.key]} onChange={(v) => setPerson({ ...person, [k]: v })} />
                  </Field>
                ))}
                {sec.key === "identity" && (
                  <Field label="جنسیت">
                    <select className="select" value={person.gender || ""} onChange={(e) => setPerson({ ...person, gender: e.target.value })}><option value="">—</option><option>مرد</option><option>زن</option></select>
                  </Field>
                )}
              </div>}
            </fieldset>
          ))}
          {!existing && <SimilarNames name={`${person.first_name || ""} ${person.last_name || ""}`} />}
          <div style={{ display: "flex", gap: 10, borderTop: "1px solid var(--line)", paddingTop: 12 }}>
            <button className="btn" onClick={() => go(1)}>مرحله‌ی قبل</button>
            <span className="muted" style={{ marginInlineStart: "auto", alignSelf: "center", fontSize: 12 }}>
              {!person.first_name ? "نام را بنویسید" : !person.last_name ? "نام خانوادگی را بنویسید" : !(person.phone_mobile || "").trim() ? "تلفن همراه را بنویسید" : idSeriesError(person.id_series, existing?.person?.id_series) ? "سری و سریال شناسنامه را درست کنید" : ""}</span>
            <button className="btn primary" disabled={busy || !person.first_name || !person.last_name || !(person.phone_mobile || "").trim() || !!idSeriesError(person.id_series, existing?.person?.id_series)} onClick={savePersonAndCase}>
              {busy ? "در حال ذخیره…" : "ذخیره و تشکیل پرونده"}
            </button>
          </div>
        </section>
      )}

      {/* ---------------- ۴. صدور کد موسسه و پوشه ---------------- */}
      {step === 3 && caseRec && (
        <section className="card" style={{ maxWidth: 760 }}>
          <h2>۴. صدور کد موسسه و پوشه</h2>
          {!code ? (
            <>
              <p className="muted" style={{ margin: 0 }}>کد فقط با زدن «تأیید و صدور کد» گرفته می‌شود و بعد از آن هرگز عوض نمی‌شود (D-12، D-53). اگر داوطلب می‌خواهد اول در سنجش قبول شود، این مرحله را رد کنید.</p>
              <div className="form-grid">
                <Field label="سال"><input className="input num" type="number" value={codeForm.year} onChange={(e) => setCodeForm({ ...codeForm, year: e.target.value })} /></Field>
                {!caseRec.agency_id && (
                  <Field label="ورودی">
                    <select className="select" value={codeForm.entry} onChange={(e) => setCodeForm({ ...codeForm, entry: e.target.value })}><option value="01">مهر</option><option value="02">بهمن</option></select>
                  </Field>
                )}
              </div>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                <button className="btn" onClick={() => go(6, "skipped")}>فعلاً کد نمی‌خواهد</button>
                <button className="btn primary" style={{ marginInlineStart: "auto" }} disabled={busy} onClick={allocate}>تأیید و صدور کد موسسه</button>
              </div>
            </>
          ) : (
            <>
              <div className="alarm green"><Icon name="check" /><div className="txt"><strong>کد موسسه صادر شد: <span className="ltr">{code}</span></strong></div></div>
              {caseRec.folder_path ? (
                <div className="alarm green"><Icon name="folder" /><div className="txt"><strong>پوشه ساخته شد</strong><span className="ltr" style={{ direction: "rtl", wordBreak: "break-all" }}>{caseRec.folder_path}</span></div></div>
              ) : (
                <div className="alarm blue"><Icon name="folder" /><div className="txt"><strong>پوشه‌ی پرونده هنوز ساخته نشده</strong><span>اگر ساخت شکست بخورد، کد سوخته نمی‌شود؛ فقط دوباره امتحان کنید (D-65).</span></div>
                  <button className="btn primary sm" disabled={busy} onClick={makeFolder}>ساخت پوشه</button></div>
              )}
              <div style={{ display: "flex", gap: 10 }}>
                <button className="btn primary" style={{ marginInlineStart: "auto" }} onClick={() => { setFinance(emptyFinance()); go(4, caseRec.folder_path ? "done" : "skipped"); }}>ادامه</button>
              </div>
            </>
          )}
        </section>
      )}

      {/* ---------------- ۵. بخش مالی ---------------- */}
      {step === 4 && caseRec && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "flex-start" }}>
          <section className="card" style={{ flex: "3 1 460px" }}>
            <h2>۵. بخش مالی قرارداد ({contractType.replace(/_/g, " ")})</h2>
            <p className="muted" style={{ margin: 0 }}>همه‌ی مبالغ به ریال؛ تعداد اقساط و تاریخ پایان را سامانه خودش حساب می‌کند (D-23، D-30).</p>
            <FinanceForm value={finance} onChange={setFinance} contractType={contractType} />
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", borderTop: "1px solid var(--line)", paddingTop: 12 }}>
              <button className="btn" onClick={() => toDocs("skipped")}>رد کردن این بخش</button>
              <button className="btn primary" style={{ marginInlineStart: "auto" }} disabled={busy} onClick={saveContract}>ذخیره و مرحله‌ی بعد</button>
            </div>
          </section>
          <aside className="card" style={{ flex: "2 1 320px" }} aria-label="پیش‌نمایش برنامه‌ی اقساط">
            <h2>پیش‌نمایش برنامه‌ی اقساط</h2>
            <PlanPreview value={finance} contractType={contractType} />
          </aside>
        </div>
      )}

      {/* ---------------- ۶. مدارک ---------------- */}
      {step === 5 && caseRec && (
        <section className="card" style={{ maxWidth: 760 }}>
          <h2>۶. مدارک</h2>
          <p className="muted" style={{ margin: 0 }}>نبودن مدرک مانع ثبت‌نام نیست؛ ناقص‌ها قرمز می‌مانند و بعداً از پروفایل قابل تغییرند (D-17، D-75).</p>
          {docs.length === 0 ? <Empty>چک‌لیست مدارکی تعریف نشده.</Empty> : docs.map((d) => (
            <div key={d.id} className={"doc-row" + (d.status === "MISSING" ? " missing" : "")}>
              <span style={{ marginInlineEnd: "auto", fontWeight: 600 }}>{d.doc_type}</span>
              <label className="sr-only" htmlFor={`rd-${d.id}`}>وضعیت {d.doc_type}</label>
              <select id={`rd-${d.id}`} className="select" style={{ width: "auto", minHeight: 38 }} value={d.status} onChange={(e) => setDoc(d, e.target.value)}>
                {Object.entries(DOC_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </div>
          ))}
          <div style={{ display: "flex", gap: 10, borderTop: "1px solid var(--line)", paddingTop: 12 }}>
            <button className="btn" onClick={() => go(4)}>مرحله‌ی قبل</button>
            <button className="btn primary" style={{ marginInlineStart: "auto" }} onClick={() => go(6, docs.some((d) => d.status === "MISSING") ? "skipped" : "done")}>ادامه</button>
          </div>
        </section>
      )}

      {/* ---------------- ۷. تأیید و چاپ ---------------- */}
      {step === 6 && caseRec && (
        <section className="card" style={{ maxWidth: 900 }}>
          <h2>۷. تأیید و چاپ</h2>
          <div className="alarm green"><Icon name="checkCircle" /><div className="txt"><strong>پرونده‌ی {person.first_name} {person.last_name} ثبت شد.</strong>
            <span>{code ? <>کد <span className="ltr">{code}</span></> : "بدون کد (منتظر سنجش)"}{contract ? <> · قرارداد <ContractNo value={contract.contract_no} /></> : ""}</span></div></div>
          {caseRec.status === "SANJESH" ? (
            <>
              <div className="alarm blue"><Icon name="clock" /><div className="txt"><strong>وضعیت پرونده: در سنجش</strong>
                <span>پرونده‌ی تازه اول در لیست سنجش است، نه در خدمات فعال. بعد از قبولی (مجاز) با یک دکمه به لیست خدمات منتقل می‌شود.</span></div></div>
              <SanjeshEnroll caseRec={caseRec} person={{ ...person, national_id: nid }} plan={plan} />
            </>
          ) : (
            <div className="alarm blue"><Icon name="check" /><div className="txt"><strong>وضعیت پرونده: فعال (خدمات)</strong><span>دیپلم و مهارت بدون سنجش مستقیم وارد لیست خدمات می‌شوند.</span></div></div>
          )}
          <div className="alarm yellow"><Icon name="clock" /><div className="txt"><strong>منتظر تأیید مالی و تأیید مدیر</strong>
            <span>تا هر دو تأیید نشود، ثبت‌نام نهایی نیست و در آلارم‌ها می‌ماند (D-72).</span></div></div>
          {docs.some((d) => d.status === "MISSING") && <div className="alarm red"><Icon name="warn" /><div className="txt"><strong>{faDigits(docs.filter((d) => d.status === "MISSING").length)} مدرک ناقص</strong><span>در «کسری مدارک» پیگیری می‌شود.</span></div></div>}
          <p className="muted" style={{ margin: 0 }}>فرم ثبت‌نام و قرارداد (Word/PDF با سربرگ موسسه) از پروفایل پرونده ساخته می‌شوند.</p>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }} className="no-print">
            <Link className="btn primary" to={`/cases/${caseRec.id}`}>رفتن به پروفایل</Link>
            <button className="btn" onClick={() => window.print()}>چاپ خلاصه</button>
            <button className="btn" onClick={resetAll}>ثبت‌نام بعدی</button>
          </div>
        </section>
      )}
    </>
  );
}
