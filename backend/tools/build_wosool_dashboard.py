"""
D-113: داشبورد «ماشین وصول مطالبات» داخل سامانه.
از نسخه‌ی اصلی (pooshe-vosool-matalebat/.../dashboard_modiriati_FINAL.html) یک نسخه‌ی سامانه‌ای می‌سازد:
  - کتابخانه‌ها (xlsx, Chart.js, html2canvas) از خود سامانه، بدون نیاز به اینترنت
  - تاریخچه‌ی «عکس‌فوری»ها روی سرور (مشترک بین همه‌ی کامپیوترها) به‌جای حافظه‌ی همان مرورگر
  - باز شدن خودکار با خروجی یک پردازش (?run=ID)
منطق و ظاهر داشبورد دست نمی‌خورد.

    python tools/build_wosool_dashboard.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "pooshe-vosool-matalebat" / "pooshe-vosool-matalebat" / "dashboard" / "dashboard_modiriati_FINAL.html"
OUT = ROOT / "backend" / "app" / "assets" / "wosool" / "dashboard.html"

BRIDGE = r"""<script>
/* ---- پل سامانه (D-113): تاریخچه روی سرور، احراز هویت با توکن همان کاربر ---- */
window.RD = (function(){
  const qs = new URLSearchParams(location.search);
  const token = qs.get("token") || "";
  const base = location.pathname.replace(/\/wosool\/dashboard.*$/, "");
  function req(method, path, body){
    const x = new XMLHttpRequest();
    x.open(method, base + path, false);  // همگام، چون کد داشبورد تاریخچه را همگام می‌خواند
    x.setRequestHeader("Authorization", "Bearer " + token);
    if(body !== undefined) x.setRequestHeader("Content-Type", "application/json");
    x.send(body === undefined ? null : JSON.stringify(body));
    if(x.status >= 400){ let m = x.responseText; try{ m = JSON.parse(m).detail || m; }catch(e){} throw new Error(m); }
    return x.responseText ? JSON.parse(x.responseText) : null;
  }
  return {
    token, base, runId: qs.get("run"),
    save(s){ req("POST", "/wosool/snapshots", {ts: s.ts, run_id: RD.currentRun || null, data: s}); },
    load(){ return (req("GET", "/wosool/snapshots") || []).map(r => r.data).sort((a,b)=>a.ts-b.ts); },
    clear(){ req("DELETE", "/wosool/snapshots"); },
    currentRun: null,
  };
})();
</script>
"""

AUTOLOAD = r"""
/* ---- D-113: باز شدن با خروجی یک پردازش سامانه ---- */
(function(){
  if(!RD.runId) return;
  fetch(RD.base + "/wosool/runs/" + RD.runId + "/output", {headers:{Authorization:"Bearer " + RD.token}})
    .then(r => { if(!r.ok) throw new Error("خروجی این پردازش پیدا نشد"); return r.blob(); })
    .then(b => { RD.currentRun = Number(RD.runId); handleFile(new File([b], "output.xlsx")); })
    .catch(e => showError(e.message));
})();
"""


def build() -> None:
    s = SRC.read_text(encoding="utf-8")
    reps = [
        ('<script src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"></script>',
         '<script src="static/xlsx.full.min.js"></script>'),
        ('<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>',
         '<script src="static/chart.umd.min.js"></script>'),
        ('<script src="https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js"></script>',
         '<script src="static/html2canvas.min.js"></script>\n' + BRIDGE),
        ('function saveSnapshot(snapshot){\n  try{\n    localStorage.setItem',
         'function saveSnapshot(snapshot){\n  try{ RD.save(snapshot); return; }catch(e){ showError("ذخیره‌ی تاریخچه روی سرور ناموفق بود: " + e.message); return; }\n  try{\n    localStorage.setItem'),
        ('function loadAllSnapshots(){\n  const items = [];',
         'function loadAllSnapshots(){\n  try{ return RD.load(); }catch(e){ showError("خواندن تاریخچه از سرور ناموفق بود: " + e.message); return []; }\n  const items = [];'),
        ('  showConfirm("همه‌ی عکس‌فوری‌های ذخیره‌شده در این مرورگر برای همیشه پاک می‌شوند',
         '  showConfirm("همه‌ی عکس‌فوری‌های ذخیره‌شده روی سرور (برای همه‌ی کامپیوترها) برای همیشه پاک می‌شوند'),
        ('      if(k && k.startsWith("wosool_snapshot:")) keys.push(k);\n    }\n',
         '      if(k && k.startsWith("wosool_snapshot:")) keys.push(k);\n    }\n    try{ RD.clear(); }catch(e){ showError(e.message); return; }\n'),
        ('</script>\n</body>', AUTOLOAD + '</script>\n</body>'),
    ]
    for a, b in reps:
        if s.count(a) != 1:
            raise SystemExit(f"الگو در داشبورد اصلی پیدا نشد (یا تکراری است): {a[:60]}")
        s = s.replace(a, b)
    OUT.write_text(s, encoding="utf-8")
    print("ساخته شد:", OUT)


if __name__ == "__main__":
    build()
