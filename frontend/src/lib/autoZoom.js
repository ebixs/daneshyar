// D-128: اندازه‌ی صفحه خودکار با صفحه‌نمایش هر کاربر جور می‌شود تا کل سامانه (چپ، راست، بالا و پایین)
// بدون Ctrl و منفی دیده شود:
//   ۱) پایه از عرض پنجره: طراحی برای ۱۵۰۰ پیکسل؛ پنجره‌ی کوچک‌تر (یا Windows با بزرگ‌نمایی ۱۲۵٪/۱۵۰٪) به همان نسبت؛
//   ۲) اگر جدولِ همین صفحه باز هم از عرض بیرون بزند، کمی بیشتر کوچک می‌شود تا کامل جا شود (کمترین ۶۰٪).
// با عوض شدن صفحه یا اندازه‌ی پنجره دوباره حساب می‌شود. موبایل (زیر ۷۶۰) چیدمان واکنش‌گرای خودش را دارد.
const DESIGN_WIDTH = 1500;
const MIN = 0.6;

export function currentZoom() {
  const z = parseFloat(document.documentElement.style.zoom);
  return z > 0 ? z : 1;
}

function setZoom(z) {
  z = Math.round(Math.max(MIN, Math.min(1, z)) * 100) / 100;
  if (Math.abs(currentZoom() - z) < 0.005) return false;
  const root = document.documentElement;
  root.style.zoom = z === 1 ? "" : String(z);
  root.style.setProperty("--zoom", String(z));
  window.dispatchEvent(new Event("rd-zoom"));
  return true;
}

const base = () => (window.innerWidth < 760 ? 1 : Math.min(1, window.innerWidth / DESIGN_WIDTH));

function overflowRatio() {
  // کوچک‌ترین نسبت «جای دیده‌شده / پهنای واقعی» میان جدول‌های صفحه (و خود صفحه)
  let r = 1;
  document.querySelectorAll(".main .table-wrap").forEach((t) => {
    if (t.scrollWidth > t.clientWidth + 2 && t.clientWidth > 0) r = Math.min(r, t.clientWidth / t.scrollWidth);
  });
  const d = document.documentElement;
  if (d.scrollWidth > d.clientWidth + 2) r = Math.min(r, d.clientWidth / d.scrollWidth);
  return r;
}

let fitting = false;
function fit(reset) {
  if (fitting) return;
  fitting = true;
  if (reset) setZoom(base());
  let n = 0;
  const step = () => {
    const r = overflowRatio();
    if (r < 0.999 && currentZoom() > MIN && n++ < 4 && window.innerWidth >= 760) {
      setZoom(currentZoom() * r - 0.005);
      requestAnimationFrame(step);
    } else {
      fitting = false;
    }
  };
  requestAnimationFrame(step);
}

export function installAutoZoom() {
  setZoom(base());
  let t;
  const later = (reset, ms) => { clearTimeout(t); t = setTimeout(() => fit(reset), ms); };
  window.addEventListener("resize", () => later(true, 150));
  window.addEventListener("rd-route", () => later(true, 60));
  // جدول‌هایی که بعد از بار شدن داده بزرگ می‌شوند
  new MutationObserver(() => { if (!fitting) later(false, 250); }).observe(document.body, { childList: true, subtree: true });
}
