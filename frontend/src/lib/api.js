// ارتباط با Backend (FastAPI). همه‌ی درخواست‌ها از /api می‌گذرند (vite.config.js).
const BASE = import.meta.env.VITE_API_BASE || "/api";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// D-155: خطای اعتبارسنجی سرور به فارسی (به‌جای «String should match pattern ...»)
const FIELD_FA = {
  payment_ref: "شناسه‌ی پرداخت", national_id: "کد ملی", phone: "شماره تماس", phone_mobile: "موبایل", total_amount: "مبلغ کل",
  prepay_amount: "مبلغ پیش‌پرداخت", prepay_date: "تاریخ پیش‌پرداخت", contract_date: "تاریخ قرارداد", installment_day: "روز پرداخت اقساط",
  normal_installment: "مبلغ قسط ماهانه", full_name: "نام و نام خانوادگی", first_name: "نام", last_name: "نام خانوادگی",
  title: "عنوان", amount: "مبلغ", date: "تاریخ", level: "مقطع", username: "نام کاربری", password: "رمز عبور",
};

function msgFa(d) {
  const c = d.ctx || {};
  if (d.loc?.includes("payment_ref") && d.type === "string_pattern_mismatch") return "باید دقیقاً ۴ یا ۶ رقم باشد";
  switch (d.type) {
    case "missing": return "لازم است";
    case "string_pattern_mismatch": return "قالبش درست نیست";
    case "string_too_short": return `دست‌کم ${c.min_length} نویسه`;
    case "string_too_long": return `حداکثر ${c.max_length} نویسه`;
    case "int_parsing": case "float_parsing": return "باید عدد باشد";
    case "greater_than_equal": return `باید دست‌کم ${c.ge} باشد`;
    case "less_than_equal": return `باید حداکثر ${c.le} باشد`;
    case "greater_than": return `باید بیشتر از ${c.gt} باشد`;
    default: return d.msg;
  }
}

function detailText(detail) {
  if (!detail) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => {
      const key = (d.loc || []).slice(1).join(".");
      return `${FIELD_FA[key] || key}: ${msgFa(d)}`;
    }).join(" · ");
  }
  return JSON.stringify(detail);
}

// D-84: توکن ورود در همین مرورگر نگه داشته می‌شود و به همه‌ی درخواست‌ها اضافه می‌شود
const TOKEN_KEY = "daneshyar_token";
export const tokenStore = {
  get() { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } },
  set(t) { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* */ } },
};
const authHeaders = () => {
  const t = tokenStore.get();
  return t ? { Authorization: `Bearer ${t}` } : {};
};

function buildUrl(path, params) {
  let url = BASE + path;
  if (params) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "" && v !== false) qs.set(k, v);
    });
    const s = qs.toString();
    if (s) url += (url.includes("?") ? "&" : "?") + s;
  }
  return url;
}

// D-185: مهندس ناظر — درخواست تغییر اصلاً فرستاده نمی‌شود (سرور هم رد می‌کند)
let READ_ONLY = false;
export const setReadOnly = (v) => { READ_ONLY = !!v; };
const RO_ALLOWED = ["/auth/login", "/auth/change-password"];

async function request(method, path, { body, params, form } = {}) {
  if (READ_ONLY && method !== "GET" && !RO_ALLOWED.some((p) => path.startsWith(p))) {
    throw new ApiError(403, "نقش «مهندس ناظر» فقط خواندنی است؛ هیچ تغییری در سامانه مجاز نیست");
  }
  const url = buildUrl(path, params);
  let res;
  try {
    res = await fetch(url, {
      method,
      headers: { ...authHeaders(), ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: form || (body !== undefined ? JSON.stringify(body) : undefined),
    });
  } catch {
    throw new ApiError(0, "ارتباط با سرور برقرار نشد. آیا Backend اجراست؟");
  }
  if (res.status === 204) return null;
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* بدنه‌ی JSON ندارد */
  }
  if (res.status === 401 && !path.startsWith("/auth/")) {
    tokenStore.set("");
    window.dispatchEvent(new Event("auth-expired"));
  }
  if (!res.ok) {
    throw new ApiError(res.status, detailText(data && data.detail) || `خطای ${res.status}`);
  }
  return data;
}

async function fetchBlob(path, params) {
  let res;
  try {
    res = await fetch(buildUrl(path, params), { headers: authHeaders() });
  } catch {
    throw new ApiError(0, "ارتباط با سرور برقرار نشد. آیا Backend اجراست؟");
  }
  if (!res.ok) {
    let msg = `خطای ${res.status}`;
    try { msg = detailText((await res.json()).detail) || msg; } catch { /* */ }
    throw new ApiError(res.status, msg);
  }
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i);
  return { blob, name: m ? decodeURIComponent(m[1]) : "file" };
}

const previewable = (type, name) => /^image\/(jpeg|png|gif|webp|bmp|svg)/.test(type) || type === "application/pdf" || /^text\//.test(type) || /\.(pdf|jpe?g|png|gif|webp|docx|xlsx|xlsm)$/i.test(name);

function saveBlob(blob, name) {
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 60_000);
}

// نمایش داخل خود سامانه (components/FileViewer.jsx در Layout گوش می‌دهد)
function showPreview(blob, name) {
  const type = blob.type || (/\.pdf$/i.test(name) ? "application/pdf" : "");
  const url = URL.createObjectURL(type && type !== blob.type ? new Blob([blob], { type }) : blob);
  window.dispatchEvent(new CustomEvent("file-preview", { detail: { url, name, type, blob } }));
}
export { saveBlob };

export const api = {
  get: (path, params) => request("GET", path, { params }),
  post: (path, body, params) => request("POST", path, { body, params }),
  patch: (path, body) => request("PATCH", path, { body }),
  put: (path, body) => request("PUT", path, { body }),
  del: (path, params) => request("DELETE", path, { params }),
  upload: (path, formData, params) => request("POST", path, { form: formData, params }),
  fetchBlob: (path, params) => fetchBlob(path, params),
  // دانلود فایل با توکن (لینک ساده هدر Authorization ندارد)
  async download(path, params, { open = false } = {}) {
    const { blob, name } = await fetchBlob(path, params);
    if (open && previewable(blob.type, name)) return showPreview(blob, name);
    saveBlob(blob, name);
  },
  // D-117: «مشاهده» = همیشه داخل خود سامانه (عکس، PDF، Word، Excel) با دکمه‌ی بستن؛ بدون دانلود
  async view(path, params) {
    // as_pdf: سرور فایل Word را (اگر بتواند) به PDF تبدیل می‌کند تا دقیق همان شکل دیده شود
    const { blob, name } = await fetchBlob(path, { ...(params || {}), as_pdf: 1 });
    showPreview(blob, name);
  },
  // D-101: «باز کردن» = با برنامه‌ی خود فایل (Word/Excel/عکس/PDF) روی همین کامپیوتر.
  // اگر سامانه از کامپیوتر دیگری باز شده باشد: عکس و PDF داخل خود صفحه، بقیه دانلود.
  async openFile(openPath, filePath, params) {
    try {
      await request("GET", openPath, { params });
      return "desktop";
    } catch (e) {
      if (e.status !== 409) throw e;
    }
    await api.download(filePath, params, { open: true });
    return "browser";
  },
};
