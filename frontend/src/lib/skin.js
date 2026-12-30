// D-199: سه حالت ظاهر، برای هر کاربر در مرورگر خودش: روز (سبک «ب»)، شب («د»)، انرژی («ج»)
export const SKINS = [
  { key: "day", label: "روز", icon: "sun" },
  { key: "night", label: "شب", icon: "moon" },
  { key: "energy", label: "انرژی", icon: "bolt" },
];
const KEY = "rd_skin";

export function getSkin() {
  try { const v = localStorage.getItem(KEY); if (SKINS.some((s) => s.key === v)) return v; } catch { /* حافظه‌ی مرورگر در دسترس نیست */ }
  return "day";
}

export function applySkin(key) {
  const k = SKINS.some((s) => s.key === key) ? key : "day";
  if (k === "day") delete document.documentElement.dataset.skin;
  else document.documentElement.dataset.skin = k;
  try { localStorage.setItem(KEY, k); } catch { /* — */ }
  return k;
}
