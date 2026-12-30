import { useEffect, useState } from "react";
import { api } from "../lib/api.js";
import { faDigits, faNum, parseAmount, rial, toEnDigits, toman, todayJalali } from "../lib/format.js";
import { ErrorBox, Field } from "./ui.jsx";
import Icon from "./Icon.jsx";
import DatePicker from "./DatePicker.jsx";

// بخش مالی قرارداد — دقیقاً هفت سؤال D-23 به همین ترتیب
export const emptyFinance = (contractDate) => ({
  total_amount: "",
  discount: "0",
  prepay_amount: "",
  prepay_date: "",
  payment_ref: "",
  normal_installment: "",
  installment_day: "",
  contract_date: contractDate || todayJalali(),
  extra_payments: [], // D-118: [{ title, amount, date }]
  first_offset: "1", // D-119: اولین قسط چند ماه بعد (۰ = همان ماه)
  interval_months: "1", // D-175: ۱ هر ماه، ۲ یک ماه در میان، ۳ دو ماه در میان
  freeze: false, // D-175/D-187: تنفس تا جواب سنجش (انتخابی، همه‌ی قراردادها)
  freeze_amount: "200,000,000", // ۲۰ میلیون تومان
  resume_date: "",
});

export const INTERVALS = [["1", "هر ماه"], ["2", "یک ماه در میان (هر ۲ ماه)"], ["3", "دو ماه در میان (هر ۳ ماه)"]];

const MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];
const isSeparate = (title) => String(title || "").includes("سنجش"); // D-119: هزینه سنجش جدا از مبلغ قرارداد
// تاریخ مبنای اقساط: آخرین پیش‌پرداخت (هزینه سنجش حساب نیست)، وگرنه تاریخ قرارداد
const anchorDate = (f) => {
  const ds = [parseAmount(f.prepay_amount) ? f.prepay_date : null,
    ...(f.extra_payments || []).filter((x) => !isSeparate(x.title) && parseAmount(x.amount)).map((x) => x.date)]
    .map((d) => toEnDigits(d || "").trim()).filter((d) => /^\d{4}\/\d{2}\/\d{2}$/.test(d)).sort();
  return ds.length ? ds[ds.length - 1] : toEnDigits(f.contract_date || "").trim();
};
const monthAfter = (date, k) => {
  const m = /^(\d{4})\/(\d{2})/.exec(date || "");
  if (!m) return "";
  const idx = Number(m[1]) * 12 + Number(m[2]) - 1 + k;
  return `${MONTHS[idx % 12]} ${faDigits(Math.floor(idx / 12))}`;
};

// D-118: عنوان پرداخت‌های دیگر پیش از اقساط (با «+» اضافه می‌شوند)
export const PAYMENT_TITLES = ["پیش‌پرداخت دوم", "پیش‌پرداخت سوم", "پیش‌پرداخت چهارم", "پیش‌پرداخت پنجم", "هزینه سنجش", "سایر"];

// D-155: شناسه‌ی پرداخت دقیقاً ۴ یا ۶ رقم (D-23)؛ خطا همان‌جا و به فارسی، پیش از ذخیره
export function refError(v) {
  const d = toEnDigits(v || "").trim();
  if (!d) return null;
  if (!/^\d+$/.test(d)) return "شناسه‌ی پرداخت فقط عدد است";
  if (d.length !== 4 && d.length !== 6) return `شناسه‌ی پرداخت ${d.length.toLocaleString("fa-IR")} رقم است؛ باید دقیقاً ۴ یا ۶ رقم باشد`;
  return null;
}

export function financeToRequest(f, contractType, { preview = false } = {}) {
  const bad = refError(f.payment_ref);
  if (bad && !preview) throw new Error(bad);
  const prepay = parseAmount(f.prepay_amount);
  return {
    contract_type: contractType,
    contract_date: toEnDigits(f.contract_date).trim(),
    total_amount: parseAmount(f.total_amount),
    discount: parseAmount(f.discount),
    prepay_amount: prepay,
    prepay_date: prepay > 0 ? toEnDigits(f.prepay_date).trim() || null : null,
    payment_ref: (!bad && toEnDigits(f.payment_ref).trim()) || null,
    normal_installment: parseAmount(f.normal_installment) || null,
    installment_day: Number(f.installment_day) || null,
    first_offset: f.first_offset === undefined || f.first_offset === "" ? 1 : Number(f.first_offset),
    interval_months: Number(f.interval_months) || 1,
    ...(f.freeze
      ? { freeze_amount: parseAmount(f.freeze_amount) || null, resume_date: toEnDigits(f.resume_date || "").trim() || null }
      : {}),
    extra_payments: (f.extra_payments || [])
      .map((x) => {
        const title = (x.title === "سایر" ? x.custom : x.title || "").trim() || "سایر";
        const ref = toEnDigits(x.ref || "").trim();  // D-189: شناسه‌ی همین پیش‌پرداخت
        return { title, amount: parseAmount(x.amount), date: toEnDigits(x.date || "").trim(), separate: isSeparate(title),
          ...(ref && !refError(ref) && !isSeparate(title) ? { ref } : {}) };
      })
      .filter((x) => x.amount > 0),
  };
}

const nextTitle = (list) => PAYMENT_TITLES.find((t) => t !== "سایر" && !list.some((x) => x.title === t)) || "سایر";

// همان برچسب‌های EXC_LABELS موتور اقساط (برای ردیف‌های ذخیره‌شده که فقط کد دلیل دارند)
const EXC_LABELS = {
  amount_higher: "مبلغ بیشتر از قسط عادی",
  amount_lower: "مبلغ کمتر از قسط عادی",
  date_esfand: "تاریخ به ۱۵ اسفند اصلاح شد",
  date_farvardin: "تاریخ به ۱۵ فروردین اصلاح شد",
  freeze_fill: "تکمیل مبلغ پیش از تنفس",
  after_freeze: "ادامه‌ی اقساط بعد از تنفس (جواب سنجش)",
};

const fmtTyping = (s) => {
  const n = parseAmount(s);
  return n ? rial(n) : "";
};

export function FinanceForm({ value, onChange, contractType }) {
  const set = (k, money) => (e) => onChange({ ...value, [k]: money ? fmtTyping(e.target.value) : e.target.value });
  return (
    <div className="form-grid">
      <Field label="۰. تاریخ قرارداد">
        <DatePicker value={value.contract_date} onChange={(v) => onChange({ ...value, contract_date: v })} clearable={false} ariaLabel="تاریخ قرارداد" />
      </Field>
      <Field label="۱. مبلغ کل قرارداد (ریال)" hint={toman(parseAmount(value.total_amount))}>
        <input className="input num" inputMode="numeric" value={value.total_amount} onChange={set("total_amount", true)} />
      </Field>
      <Field label="۲. تخفیف مدیریت (ریال)" hint={parseAmount(value.discount) ? `${toman(parseAmount(value.discount))} · در قرارداد چاپ می‌شود` : "۰ یعنی تخفیف ندارد؛ در قرارداد چیزی چاپ نمی‌شود"}>
        <input className="input num" inputMode="numeric" value={value.discount} onChange={set("discount", true)} />
      </Field>
      <Field label="۳. مبلغ پیش‌پرداخت (ریال)" hint={toman(parseAmount(value.prepay_amount))}>
        <input className="input num" inputMode="numeric" value={value.prepay_amount} onChange={set("prepay_amount", true)} />
      </Field>
      <Field label="۴. تاریخ پیش‌پرداخت">
        <DatePicker value={value.prepay_date} onChange={(v) => onChange({ ...value, prepay_date: v })} disabled={!parseAmount(value.prepay_amount)} ariaLabel="تاریخ پیش‌پرداخت" />
      </Field>
      <Field label="۵. شناسه‌ی پرداخت" hint="دقیقاً ۴ یا ۶ رقم" error={refError(value.payment_ref)}>
        <input className="input num" inputMode="numeric" maxLength={6} value={value.payment_ref} onChange={set("payment_ref")} />
      </Field>
      <Field label="۶. مبلغ هر قسط (ریال)" hint={toman(parseAmount(value.normal_installment))}>
        <input className="input num" inputMode="numeric" value={value.normal_installment} onChange={set("normal_installment", true)} />
      </Field>
      <Field label="۷. روز پرداخت اقساط" hint="فقط ۱ تا ۲۹؛ ۳۰ و ۳۱ مجاز نیست">
        <select className="select" value={value.installment_day} onChange={set("installment_day")}>
          <option value="">— انتخاب —</option>
          {Array.from({ length: 29 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{faDigits(d)} هر ماه</option>)}
        </select>
      </Field>
      <Field label="۸. شروع اولین قسط" hint={`از تاریخ آخرین پیش‌پرداخت (${faDigits(anchorDate(value) || "—")})`}>
        <select className="select" value={value.first_offset ?? "1"} onChange={set("first_offset")}>
          {[0, 1, 2, 3, 4, 5, 6].map((k) => (
            <option key={k} value={String(k)}>{k === 0 ? "همین ماه" : `${faDigits(k)} ماه بعد`}{monthAfter(anchorDate(value), k) ? ` — ${monthAfter(anchorDate(value), k)}` : ""}</option>
          ))}
        </select>
      </Field>
      <Field label="۹. فاصله‌ی اقساط" hint={value.interval_months && value.interval_months !== "1" ? "اقساط با همین فاصله و در همان «روز پرداخت اقساط» چیده می‌شوند" : undefined}>
        <select className="select" value={value.interval_months || "1"} onChange={set("interval_months")}>
          {INTERVALS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </Field>
      <FreezeFields value={value} onChange={onChange} />
      <ExtraPayments value={value} onChange={onChange} />
    </div>
  );
}

// D-175/D-187: تنفس (انتخابی، همه‌ی قراردادها) — بعد از پرداخت مبلغ مشخص (پیش‌پرداخت + اقساط)، اقساط تا جواب سنجش متوقف و از تاریخ انتخابی ادامه
function FreezeFields({ value, onChange }) {
  const on = !!value.freeze;
  const prepaid = parseAmount(value.prepay_amount) + (value.extra_payments || []).filter((x) => !isSeparate(x.title)).reduce((a, x) => a + parseAmount(x.amount), 0);
  const target = parseAmount(value.freeze_amount);
  return (
    <div style={{ gridColumn: "1 / -1", display: "flex", flexDirection: "column", gap: 8, borderTop: "1px dashed var(--line-2, #d9dde3)", paddingTop: 10 }}>
      <label style={{ display: "flex", gap: 8, alignItems: "center", fontWeight: 700, fontSize: 14 }}>
        <input type="checkbox" checked={on} onChange={(e) => onChange({ ...value, freeze: e.target.checked })} />
        تنفس (فریز) اقساط تا جواب سنجش (قبولی)
      </label>
      <span className="muted" style={{ fontSize: 12 }}>
        بعد از اینکه جمع پرداختی (پیش‌پرداخت + اقساط) به مبلغ زیر رسید، اقساط متوقف می‌شود و از «تاریخ ادامه» دوباره شروع می‌شود.
        اگر پیش‌پرداخت کمتر است، از ماه بعد قسط عادی می‌دهد تا این مبلغ کامل شود (قسط آخرِ پیش از تنفس ممکن است کمتر باشد).
        تاریخ ادامه را بعد از جواب سنجش هم می‌شود عوض کرد.
      </span>
      {on && (
        <div className="form-grid">
          <Field label="مبلغ پیش از تنفس (ریال)" hint={`${toman(target)}${prepaid && target ? ` · پیش‌پرداخت ${toman(prepaid)}؛ ${prepaid >= target ? "کامل است، قسطی پیش از تنفس نیست" : `${toman(target - prepaid)} با قسط`}` : ""}`}>
            <input className="input num" inputMode="numeric" value={value.freeze_amount} onChange={(e) => onChange({ ...value, freeze_amount: fmtTyping(e.target.value) })} />
          </Field>
          <Field label="ادامه‌ی اقساط از تاریخ" hint="اولین «روز پرداخت اقساط» از این تاریخ به بعد">
            <DatePicker value={value.resume_date} onChange={(v) => onChange({ ...value, resume_date: v })} ariaLabel="تاریخ ادامه‌ی اقساط" />
          </Field>
        </div>
      )}
    </div>
  );
}

// D-118: پیش‌پرداخت دوم/سوم/… و هزینه سنجش — هر کدام با «+»؛ همه از مانده کم و بعد قسط‌بندی می‌شود
function ExtraPayments({ value, onChange }) {
  const list = value.extra_payments || [];
  const put = (next) => onChange({ ...value, extra_payments: next });
  const upd = (i, patch) => put(list.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const add = () => put([...list, { title: nextTitle(list), custom: "", amount: "", date: value.prepay_date || todayJalali() }]);
  const sum = list.filter((x) => !isSeparate(x.title)).reduce((a, x) => a + parseAmount(x.amount), 0);
  const fees = list.filter((x) => isSeparate(x.title)).reduce((a, x) => a + parseAmount(x.amount), 0);
  return (
    <div style={{ gridColumn: "1 / -1", display: "flex", flexDirection: "column", gap: 8, borderTop: "1px dashed var(--line-2, #d9dde3)", paddingTop: 10 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <strong style={{ fontSize: 14 }}>پرداخت‌های دیگر پیش از اقساط</strong>
        <span className="muted" style={{ fontSize: 12 }}>پیش‌پرداخت دوم و سوم، … از مانده‌ی قرارداد کم می‌شوند؛ «هزینه سنجش» جدا از مبلغ قرارداد است و فقط ثبت و در فیش چاپ می‌شود</span>
        <button type="button" className="btn sm" style={{ marginInlineStart: "auto" }} onClick={add} disabled={list.length >= 10}><Icon name="plus" size={15} />افزودن پرداخت</button>
      </div>
      {list.map((x, i) => (
        <div key={i} className="extra-pay" style={{ display: "grid", gridTemplateColumns: "minmax(150px, 1.1fr) minmax(140px, 1fr) minmax(140px, 1fr) minmax(110px, 0.7fr) auto", gap: 8, alignItems: "start" }}>
          <Field label={`عنوان پرداخت ${faDigits(i + 1)}`}>
            <select className="select" value={x.title} onChange={(e) => upd(i, { title: e.target.value })}>
              {PAYMENT_TITLES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            {x.title === "سایر" && <input className="input" style={{ marginTop: 6 }} placeholder="عنوان دلخواه" maxLength={40} value={x.custom || ""} onChange={(e) => upd(i, { custom: e.target.value })} />}
          </Field>
          <Field label="مبلغ (ریال)" hint={`${toman(parseAmount(x.amount))}${isSeparate(x.title) ? " · جدا از قرارداد" : ""}`}>
            <input className="input num" inputMode="numeric" value={x.amount} onChange={(e) => upd(i, { amount: fmtTyping(e.target.value) })} />
          </Field>
          <Field label="تاریخ پرداخت">
            <DatePicker value={x.date} onChange={(v) => upd(i, { date: v })} clearable={false} ariaLabel={`تاریخ ${x.title}`} />
          </Field>
          {isSeparate(x.title) ? <div /> : (
            <Field label="شناسه" hint={refError(x.ref) || "۴ یا ۶ رقم؛ در متن قرارداد"}>
              <input className="input num" inputMode="numeric" maxLength={6} value={x.ref || ""} onChange={(e) => upd(i, { ref: e.target.value })} />
            </Field>
          )}
          <button type="button" className="btn sm danger outline" style={{ marginTop: 30 }} aria-label={`حذف ${x.title}`} title="حذف این پرداخت" onClick={() => put(list.filter((_, j) => j !== i))}><Icon name="trash" size={15} /></button>
        </div>
      ))}
      {list.length > 0 && (
        <div className="muted" style={{ fontSize: 13 }}>
          جمع پیش‌پرداخت‌ها (از قرارداد کم می‌شود): <strong className="ltr">{rial(parseAmount(value.prepay_amount) + sum)}</strong> ریال
          {fees > 0 && <> · هزینه سنجش (جدا): <strong className="ltr">{rial(fees)}</strong> ریال</>}
        </div>
      )}
    </div>
  );
}

const ordered = (rows) => [...rows].sort((a, b) => (a.kind === "prepay") === (b.kind === "prepay")
  ? (a.kind === "prepay" ? String(a.due_date).localeCompare(String(b.due_date)) || b.seq - a.seq : a.seq - b.seq)
  : a.kind === "prepay" ? -1 : 1);

export function PlanTable({ rows, compact, fees }) {
  if (!rows?.length) return null;
  rows = ordered(rows);
  const separate = (fees || []).filter((x) => x.separate);
  return (
    <div className="table-wrap">
      <table className="data">
        <thead><tr><th scope="col">#</th><th scope="col">سررسید</th><th scope="col">مبلغ (ریال)</th><th scope="col">توضیح</th></tr></thead>
        <tbody>
          {rows.map((r) => {
            const labels = r.exception_labels || (r.exception_reasons || []).map((x) => EXC_LABELS[x] || x);
            return (
              <tr key={r.seq} style={r.is_exception ? { background: "var(--yellow-50)", fontWeight: 800 } : undefined}>
                <td>{r.kind === "prepay" ? (r.title || "پیش") : `${r.is_exception ? "★ " : ""}${faDigits(r.seq)}`}</td>
                <td className="ltr">{r.due_date}</td>
                <td className="ltr">{rial(r.amount)}</td>
                <td style={{ color: r.is_exception ? "var(--yellow-ink)" : undefined }}>{compact ? "" : labels.join(" · ")}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {separate.map((x, i) => <div key={i} className="muted" style={{ fontSize: 13, padding: "6px 4px" }}>{x.title} (جدا از مبلغ قرارداد): <span className="ltr">{rial(x.amount)}</span> ریال · {faDigits(x.date)}</div>)}
    </div>
  );
}

// پیش‌نمایش زنده با همان موتور Backend (هیچ چیزی ذخیره نمی‌شود)
export function PlanPreview({ value, contractType }) {
  const [plan, setPlan] = useState(null);
  const [error, setError] = useState(null);
  const req = financeToRequest(value, contractType, { preview: true });
  const paid = req.prepay_amount + req.extra_payments.filter((x) => !x.separate).reduce((a, x) => a + x.amount, 0);
  const ready = req.total_amount > 0 && req.contract_date && (req.normal_installment || paid >= req.total_amount - req.discount);
  const key = JSON.stringify(req);

  useEffect(() => {
    if (!ready) {
      setPlan(null);
      setError(null);
      return;
    }
    const t = setTimeout(async () => {
      try {
        setPlan(await api.post("/installments/preview", req));
        setError(null);
      } catch (e) {
        setPlan(null);
        setError(e);
      }
    }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ready]);

  if (!ready) return <p className="muted" style={{ margin: 0 }}>بعد از وارد کردن مبلغ کل، تاریخ قرارداد و مبلغ قسط، برنامه این‌جا ساخته می‌شود.</p>;
  if (value.freeze && !toEnDigits(value.resume_date || "").trim()) return <p className="muted" style={{ margin: 0 }}>برای تنفس، «ادامه‌ی اقساط از تاریخ» را انتخاب کنید.</p>;
  if (error) return <ErrorBox error={error} />;
  if (!plan) return <p className="muted" style={{ margin: 0 }}>در حال محاسبه…</p>;
  const exceptions = plan.rows.filter((r) => r.is_exception);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0,1fr))", gap: 10 }}>
        <div className="alarm blue" style={{ flexDirection: "column", alignItems: "flex-start", gap: 4 }}><span>مانده‌ی اقساط</span><strong className="ltr">{rial(plan.remaining)}</strong></div>
        <div className="alarm blue" style={{ flexDirection: "column", alignItems: "flex-start", gap: 4 }}><span>تعداد اقساط (خودکار)</span><strong>{faNum(plan.count)} قسط{plan.interval_label && req.interval_months > 1 ? ` · ${plan.interval_label}` : ""}</strong></div>
        <div className="alarm" style={{ background: "var(--ground)", flexDirection: "column", alignItems: "flex-start", gap: 4 }}><span className="muted">اولین قسط</span><strong className="ltr">{plan.first_due || "—"}</strong></div>
        <div className="alarm" style={{ background: "var(--ground)", flexDirection: "column", alignItems: "flex-start", gap: 4 }}><span className="muted">آخرین قسط</span><strong className="ltr">{plan.last_due || "—"}</strong></div>
      </div>
      {exceptions.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <strong style={{ fontSize: 13 }}>استثناها (در فیش بولد چاپ می‌شوند)</strong>
          {exceptions.map((r) => (
            <div key={r.seq} className="alarm yellow" style={{ padding: "10px 12px" }}>
              <strong>★ قسط {faDigits(r.seq)}</strong><span className="ltr">{r.due_date}</span><span>{r.exception_labels.join(" · ")}</span>
            </div>
          ))}
        </div>
      )}
      {(plan.separate || []).map((x, i) => <div key={i} className="alarm" style={{ background: "var(--ground)" }}><span>{x.title} (جدا از مبلغ قرارداد، از اقساط کم نمی‌شود): <strong className="ltr">{rial(x.amount)}</strong> ریال · {faDigits(x.date)}</span></div>)}
      {plan.warnings.map((w) => <div key={w} className="alarm yellow">{w}</div>)}
      <div className="alarm green"><Icon name="check" size={18} /> بررسی مستقل برنامه موفق بود؛ ذخیره و چاپ مجاز است.</div>
      <details><summary style={{ cursor: "pointer", fontWeight: 600 }}>همه‌ی ردیف‌ها</summary><PlanTable rows={plan.rows} /></details>
    </div>
  );
}
