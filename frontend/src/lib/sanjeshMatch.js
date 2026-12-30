// D-148: لیست سنجشِ جور با کد موسسه‌ی پرونده (سال و ورودیِ کد، و ارشد ← لیست سالانه‌ی ارشد همان سال)
import { toEnDigits } from "./format.js";

// سال لیست از عنوانش: «لیست سنجش مهر 1405» ← ۱۴۰۵؛ «… ارشد 406» ← ۱۴۰۶
export function periodYear(title) {
  const d = toEnDigits(title || "");
  const m4 = d.match(/14\d\d/);
  if (m4) return Number(m4[0]);
  const m3 = d.match(/(^|\D)(4\d\d)(\D|$)/);
  return m3 ? 1000 + Number(m3[2]) : null;
}

// سال و ورودیِ کد: ۱۱ رقم موسسه (سال، ۰۱ مهر / ۰۲ بهمن، مقطع، شماره)؛ ۱۰ رقم نمایندگی (۳ رقم سال)
export function codeEntry(c) {
  const code = c?.institute_code || c?.agency_code;
  if (!code) return null;
  if (code.length === 11) return { year: Number(code.slice(0, 4)), season: code.slice(4, 6) === "02" ? "بهمن" : "مهر" };
  return { year: 1000 + Number(code.slice(0, 3)), season: null };
}

// { match, want }: لیست پیشنهادی (یا null اگر ساخته نشده) و نامِ لیستی که باید باشد
export function matchPeriod(periods, caseRec, level) {
  const ce = codeEntry(caseRec);
  if (!ce) return { ce: null, match: null, want: "" };
  const arshad = level === "04";
  const match = (periods || []).find((p) => periodYear(p.title) === ce.year
    && (arshad ? p.season === "سالانه_ارشد" : p.season !== "سالانه_ارشد" && (!ce.season || p.season === ce.season))) || null;
  return { ce, match, want: arshad ? `ارشد ${ce.year}` : `${ce.season || ""} ${ce.year}`.trim() };
}
