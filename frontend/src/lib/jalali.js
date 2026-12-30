// تقویم شمسی بدون کتابخانه‌ی جانبی (همان الگوریتم Backend)
export function jalaliToGregorian(jy, jm, jd) {
  jy += 1595;
  let days = -355668 + 365 * jy + Math.floor(jy / 33) * 8 + Math.floor(((jy % 33) + 3) / 4) + jd + (jm < 7 ? (jm - 1) * 31 : (jm - 7) * 30 + 186);
  let gy = 400 * Math.floor(days / 146097);
  days %= 146097;
  if (days > 36524) {
    gy += 100 * Math.floor(--days / 36524);
    days %= 36524;
    if (days >= 365) days++;
  }
  gy += 4 * Math.floor(days / 1461);
  days %= 1461;
  if (days > 365) {
    gy += Math.floor((days - 1) / 365);
    days = (days - 1) % 365;
  }
  let gd = days + 1;
  const leap = (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0;
  const md = [0, 31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  let gm = 1;
  for (; gm <= 12 && gd > md[gm]; gm++) gd -= md[gm];
  return [gy, gm, gd];
}

export function gregorianToJalali(gy, gm, gd) {
  const g = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  let jy = gy > 1600 ? 979 : 0;
  gy -= gy > 1600 ? 1600 : 621;
  const gy2 = gm > 2 ? gy + 1 : gy;
  let days = 365 * gy + Math.floor((gy2 + 3) / 4) - Math.floor((gy2 + 99) / 100) + Math.floor((gy2 + 399) / 400) - 80 + gd + g[gm - 1];
  jy += 33 * Math.floor(days / 12053);
  days %= 12053;
  jy += 4 * Math.floor(days / 1461);
  days %= 1461;
  if (days > 365) {
    jy += Math.floor((days - 1) / 365);
    days = (days - 1) % 365;
  }
  return days < 186 ? [jy, 1 + Math.floor(days / 31), 1 + (days % 31)] : [jy, 7 + Math.floor((days - 186) / 30), 1 + ((days - 186) % 30)];
}

export const isLeapJalali = (jy) => {
  const [a, b, c] = jalaliToGregorian(jy + 1, 1, 1);
  const [x, y, z] = jalaliToGregorian(jy, 1, 1);
  return (Date.UTC(a, b - 1, c) - Date.UTC(x, y - 1, z)) / 86400000 === 366;
};
export const monthLength = (jy, jm) => (jm <= 6 ? 31 : jm <= 11 ? 30 : isLeapJalali(jy) ? 30 : 29);
// روز هفته: ۰ = شنبه
export const weekdaySat0 = (jy, jm, jd) => {
  const [y, m, d] = jalaliToGregorian(jy, jm, jd);
  return (new Date(y, m - 1, d).getDay() + 1) % 7;
};
export const todayJ = () => {
  const n = new Date();
  return gregorianToJalali(n.getFullYear(), n.getMonth() + 1, n.getDate());
};
export const pad2 = (n) => String(n).padStart(2, "0");
export const fmtJ = ([y, m, d]) => `${y}/${pad2(m)}/${pad2(d)}`;
export const parseJ = (s) => {
  const m = String(s || "").replace(/[۰-۹]/g, (c) => "۰۱۲۳۴۵۶۷۸۹".indexOf(c)).match(/^(\d{4})\/(\d{1,2})\/(\d{1,2})$/);
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
};
// D-208: در همه‌ی سامانه انتخاب سال/تاریخ تا ۱۴۱۰ (و همیشه دست‌کم سه سال جلوتر از امسال)
export const lastPickYear = () => Math.max(1410, todayJ()[0] + 3);
export const yearRange = (min = 1390, max = lastPickYear()) => Array.from({ length: max - min + 1 }, (_, i) => max - i);
export const MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];
