// قالب‌بندی‌های مشترک: ارقام فارسی، ریال/تومان، برچسب‌ها

const FA = "۰۱۲۳۴۵۶۷۸۹";
export const faDigits = (v) => (v === null || v === undefined ? "" : String(v).replace(/\d/g, (d) => FA[d]));
export const toEnDigits = (s) =>
  String(s ?? "").replace(/[۰-۹]/g, (d) => FA.indexOf(d)).replace(/[٠-٩]/g, (d) => "٠١٢٣٤٥٦٧٨٩".indexOf(d));

export const faNum = (n) => (n === null || n === undefined ? "—" : faDigits(Number(n).toLocaleString("en-US")).replace(/,/g, "٬"));
export const rial = (n) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("en-US"));
export const toman = (n) => {
  if (!n) return "";
  const t = Number(n) / 10;
  if (t >= 1e6) return `${faDigits((t / 1e6).toLocaleString("en-US", { maximumFractionDigits: 2 }))} میلیون تومان`;
  return `${faNum(t)} تومان`;
};
export const parseAmount = (s) => {
  const n = Number(toEnDigits(s).replace(/[^\d]/g, ""));
  return Number.isFinite(n) ? n : 0;
};

export const LEVELS = {
  "01": "دیپلم",
  "02": "کاردانی",
  "03": "کارشناسی",
  "04": "کارشناسی ارشد",
  "05": "کاردانی، کارشناسی", // D-80: یک قرارداد از کاردانی تا کارشناسی
  "06": "کارشناسی پیوسته",
  "07": "مهارت",
};
export const levelLabel = (code) => (code ? `${LEVELS[code] || code}` : "—");

// D-79 + D-114: دو بار اعلام نتیجه — مرحله‌ی ۱ «مجاز / غیرمجاز»، مرحله‌ی ۲ «قبول / مردود (قبول نشده)»
export const PASS_RESULTS = ["قبول", "مجوز", "مجاز", "مجازشم"];
export const FAIL_RESULTS = ["غیرمجاز", "مردود"];
export const isPass = (r) => PASS_RESULTS.includes(r);
export const isFail = (r) => FAIL_RESULTS.includes(r);

export const CASE_STATUS = { SANJESH: "در سنجش", ACTIVE: "فعال (خدمات)", GRADUATED: "فارغ‌التحصیل", CANCELLED: "کنسلی / انصراف", DORMANT: "راکد" };
export const DOC_STATUS = { MISSING: "ناقص", UPLOADED: "بارگذاری شده", VERIFIED: "تأیید شده", REJECTED: "رد شده" };
export const APPROVAL = { PENDING: "در انتظار", APPROVED: "تأیید", REJECTED: "رد" };
export const REG_STATUS = { "در_انتظار": "در انتظار", "انجام_شد": "انجام شد", "کنسل_کرده": "کنسل کرده" };
export const TERM_LABEL = (t) => faDigits(t.replace("ترم", "ترم ").replace("تابستان", "تابستان "));
export const CONTRACT_TYPE_FOR_LEVEL = (level) =>
  ["01", "07"].includes(level) ? "دیپلم_و_مهارت" : level === "04" ? "ارشد" : "دانشگاهی";

export const caseCode = (c) => c?.institute_code || c?.agency_code || null;

export const maskNationalId = (id) => (id && id.length >= 6 ? `${id.slice(0, 2)}•••••${id.slice(-3)}` : id || "—");

// تاریخ ISO سرور → تاریخ شمسی برای نمایش
export const faDate = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return d.toLocaleDateString("fa-IR-u-ca-persian", { year: "numeric", month: "long", day: "numeric" });
};
// امروز به تقویم شمسی با ارقام لاتین، مثل 1405/07/20 (برای فیلدهای تاریخ)
export const todayJalali = () => {
  const parts = new Intl.DateTimeFormat("en-u-ca-persian-nu-latn", { year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const get = (t) => (parts.find((p) => p.type === t)?.value || "").replace(/\D/g, "");
  return `${get("year")}/${get("month").padStart(2, "0")}/${get("day").padStart(2, "0")}`;
};
// D-177: تاریخ شمسیِ «امروز + n روز» (برای میان‌بُرهای بازه‌ی تاریخ)
export const jalaliPlusDays = (n) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  const parts = new Intl.DateTimeFormat("en-u-ca-persian-nu-latn", { year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(d);
  const get = (t) => (parts.find((p) => p.type === t)?.value || "").replace(/\D/g, "");
  return `${get("year")}/${get("month").padStart(2, "0")}/${get("day").padStart(2, "0")}`;
};
export const todayFa = () =>
  new Date().toLocaleDateString("fa-IR-u-ca-persian", { weekday: "long", year: "numeric", month: "long", day: "numeric" });

// زمان سرور: بدون منطقه‌ی زمانی یعنی «به وقت تهران» (services.as_tehran در Backend)
export const faDateTime = (iso) => {
  if (!iso) return "—";
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "+03:30");
  return d.toLocaleString("fa-IR-u-ca-persian", { timeZone: "Asia/Tehran", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" });
};
// «۴ روز مانده» / «امروز» / «۲ روز گذشته»
export const daysLeftFa = (n) => (n == null ? "" : n === 0 ? "امروز" : n > 0 ? `${faDigits(n)} روز مانده` : `${faDigits(-n)} روز گذشته`);

// D-88: مقطع‌هایی که بدون سنجش مستقیم وارد خدمات می‌شوند
export const DIRECT_LEVELS = ["01", "07"];
export const studentIdLabel = (level) => (DIRECT_LEVELS.includes(level) ? "شماره دانش‌آموزی" : "شماره دانشجویی");

// D-90: گزینه‌های تقاضانامه‌ی سنجش (هم‌شکل doc_engine)
export const QUOTAS = ["آزاد", "خانواده‌ی شهدا", "جانبازان ۲۵٪ و بالاتر", "فرزند جانباز ۲۵٪ و بالاتر", "همسر جانباز ۲۵٪ و بالاتر",
  "آزادگان", "فرزند آزاده", "همسر آزاده", "فرزند شهید و مفقودالاثر", "رزمنده‌ی داوطلب بسیجی",
  "رزمنده‌ی وزارت جهاد کشاورزی", "رزمنده‌ی ستاد کل نیروهای مسلح", "جانبازان کمتر از ۲۵٪",
  "فرزند جانبازان کمتر از ۲۵٪", "همسر جانبازان کمتر از ۲۵٪", "فرزند رزمنده‌ی داوطلب بسیجی",
  "فرزند رزمنده‌ی وزارت جهاد کشاورزی", "فرزند رزمنده‌ی ستاد کل", "همسر رزمنده‌ی داوطلب بسیجی",
  "همسر رزمنده‌ی وزارت جهاد کشاورزی", "همسر رزمنده‌ی ستاد کل"];
export const DIPLOMA_FIELDS = ["ریاضی فیزیک", "علوم تجربی", "علوم انسانی", "فنی و حرفه‌ای / کار و دانش", "علوم و معارف اسلامی"];
export const EDU_GROUPS = ["صنعت", "کشاورزی", "مدیریت و خدمات اجتماعی", "فرهنگ و هنر"];
export const DIPLOMA_SYSTEMS = ["نظام جدید (۶-۳-۳)", "سایر نظام‌ها"];

// D-199 ۷-۲: رنگ ثابت هر وضعیت در همه‌ی سامانه (کلاس badge و رنگ نقطه/نوار)
// در سنجش: زرد · در خدمت: آبی · فارغ‌التحصیل: سبز · راکد / بسته‌شده: خاکستری · کنسلی: قرمز · مردود / سنجش کنسل‌شده: بنفش
export const STATUS_BADGE = { SANJESH: "yellow", ACTIVE: "blue", GRADUATED: "green", CANCELLED: "red", DORMANT: "gray" };
export const STATUS_COLOR = { SANJESH: "var(--yellow)", ACTIVE: "var(--blue)", GRADUATED: "var(--green)", CANCELLED: "var(--red)", DORMANT: "#8A96A1" };
export const PERIOD_BADGE = { "خدمات": "blue", "فارغ‌التحصیل": "green", "بسته‌شده": "gray", "انصراف": "red" };
