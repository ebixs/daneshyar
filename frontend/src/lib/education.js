// D-204: سوابق تحصیلیِ لازم برای هر مقطع — همان قاعده‌ی backend/app/engines/edu_engine.py (هر دو با هم عوض شوند).
// مدرک‌ها کلیدهای تخت در education_info هستند؛ دیپلم همان کلیدهای قبلی.

export const DEGREES = {
  sikl: { label: "سیکل", fields: [["date", "sikl_date", "تاریخ اخذ"], ["gpa", "sikl_gpa", "معدل"], ["place", "sikl_place", "محل اخذ (مدرسه)"]] },
  diploma: { label: "دیپلم", fields: [["major", "diploma_field", "رشته"], ["date", "diploma_date", "تاریخ اخذ"], ["gpa", "gpa", "معدل"], ["place", "diploma_place", "محل اخذ (مدرسه)"]] },
  kardani: { label: "کاردانی", fields: [["major", "kardani_major", "رشته"], ["date", "kardani_date", "تاریخ اخذ"], ["gpa", "kardani_gpa", "معدل"], ["place", "kardani_place", "محل اخذ (دانشگاه)"], ["code", "kardani_code", "کد و عنوان مدرک"]] },
  bsc: { label: "کارشناسی", fields: [["type", "bsc_type", "پیوسته / ناپیوسته"], ["major", "bsc_major", "رشته"], ["date", "bsc_date", "تاریخ اخذ"], ["gpa", "bsc_gpa", "معدل"], ["place", "bsc_place", "محل اخذ (دانشگاه)"]] },
};
export const DEGREE_ORDER = ["sikl", "diploma", "kardani", "bsc"];
const REQUIRED = { sikl: ["date", "gpa", "place"], diploma: ["major", "date", "gpa"], kardani: ["major", "date", "gpa", "place"], bsc: ["type", "major", "date", "gpa", "place"] };

export const degKey = (deg, f) => (DEGREES[deg].fields.find((x) => x[0] === f) || [])[1];
export const degValue = (edu, deg, f) => String((edu || {})[degKey(deg, f)] || "").trim();

// مرحله‌ی فعلی قرارداد: ۰۵ بعد از کاردانی = ۰۳
export function stageLevel(level, periods) {
  if (level !== "05") return level;
  const ps = periods || [];
  return ps.some((p) => ["03", "06"].includes(p.level)) || ps.some((p) => p.level === "02" && p.status === "فارغ‌التحصیل") ? "03" : "02";
}

export function requiredDegrees(stage, edu) {
  if (["01", "07"].includes(stage)) return ["sikl"];
  if (["02", "05", "06"].includes(stage)) return ["diploma"];
  if (stage === "03") return ["kardani"];
  if (stage === "04") return degValue(edu, "bsc", "type") === "ناپیوسته" ? ["kardani", "bsc"] : ["bsc"];
  return [];
}

export function missingFields(edu, deg) {
  return DEGREES[deg].fields.filter(([f]) => REQUIRED[deg].includes(f) && !degValue(edu, deg, f)).map((x) => x[2]);
}

export function latestDegree(edu) {
  for (const d of [...DEGREE_ORDER].reverse()) {
    if (degValue(edu, d, "major") || degValue(edu, d, "date")) {
      const t = d === "bsc" ? degValue(edu, "bsc", "type") : "";
      return DEGREES[d].label + (t ? ` ${t}` : "");
    }
  }
  return (edu || {}).last_degree || "";
}
