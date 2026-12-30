import PageIcon from "../components/PageIcon.jsx";
import { useApi } from "../lib/useApi.js";
import { api } from "../lib/api.js";
import { faDigits } from "../lib/format.js";
import { isAdmin, useSession } from "../lib/session.jsx";
import { ErrorBox } from "../components/ui.jsx";

// D-112: راهنمای راه‌اندازی، سخت‌افزار، شبکه، پشتیبان‌گیری و عیب‌یابی — همه‌ی کاربران می‌بینند؛ مسیرها فقط مدیر

const Code = ({ children }) => (
  <pre className="ltr" style={{ background: "var(--surface-2, #f4f5f7)", border: "1px solid var(--line, #e3e6ea)", borderRadius: 8, padding: "10px 12px", fontSize: 12.5, overflowX: "auto", whiteSpace: "pre", margin: "6px 0" }}>{children}</pre>
);

function Section({ id, n, title, children }) {
  return (
    <section className="card guide" id={id} aria-labelledby={`${id}-h`} style={{ breakInside: "avoid" }}>
      <h2 id={`${id}-h`} style={{ margin: 0 }}>{faDigits(n)}. {title}</h2>
      {children}
    </section>
  );
}

const TOC = [
  ["arch", "سامانه چطور کار می‌کند"], ["hw", "سخت‌افزار پیشنهادی"], ["install", "نصب روی کامپیوتر سرور (یک بار)"],
  ["lan", "شبکه کردن کامپیوترهای موسسه"], ["daily", "کار روزانه و به‌روزرسانی"], ["backup", "پشتیبان‌گیری"],
  ["remote", "دسترسی از بیرون موسسه"], ["security", "امنیت اطلاعات دانشجویان"], ["trouble", "عیب‌یابی"],
];

export default function Guide() {
  const { user } = useSession();
  const admin = user?.role === "دسترسی_کل";
  const info = useApi(() => api.get("/system/info"), []);
  const d = info.data;
  const port = window.location.port || "5173";
  const urls = (d?.lan_ips || []).map((ip) => `http://${ip}:${port}`);

  if (!admin) return <section className="card"><p className="muted" style={{ margin: 0 }}>راهنمای راه‌اندازی فقط برای «دسترسی کل» است.</p></section>;
  return (
    <>
      <header className="page-head"><PageIcon />
        <div className="grow"><h1>راهنمای راه‌اندازی و شبکه</h1>
          <span className="muted">نصب سامانه، سخت‌افزار، وصل کردن همه‌ی کامپیوترهای موسسه، پشتیبان‌گیری و رفع اشکال</span></div>
        <button className="btn no-print" onClick={() => window.print()}>چاپ راهنما</button>
      </header>
      <ErrorBox error={info.error} />

      <section className="card" aria-label="وضعیت همین سامانه" style={{ gap: 8 }}>
        <h2 style={{ margin: 0 }}>وضعیت همین سامانه</h2>
        {d ? (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 10 }}>
            <div><span className="muted">نشانی برای کامپیوترهای دیگر موسسه:</span><br />
              {urls.length ? urls.map((u) => <strong key={u} className="ltr" style={{ display: "block", fontSize: 17 }}>{u}</strong>)
                : <span className="muted">این کامپیوتر به شبکه وصل نیست</span>}</div>
            <div><span className="muted">کامپیوتر سرور:</span><br /><strong className="ltr">{d.hostname}</strong> <span className="muted ltr">({d.os})</span></div>
            <div><span className="muted">نسخه‌ی سامانه:</span><br /><strong>{faDigits(d.version)}</strong> · دیتابیس {d.db_kind}</div>
            {admin && d.disk && <div><span className="muted">فضای دیسک بایگانی:</span><br />
              <strong style={{ color: d.disk.free_gb < 50 ? "var(--red)" : undefined }}>{faDigits(d.disk.free_gb)} گیگ خالی</strong> از {faDigits(d.disk.total_gb)} گیگ</div>}
            {admin && d.files_root && <div style={{ gridColumn: "1 / -1" }}><span className="muted">پوشه‌ی بایگانی (پرونده‌ها و اسکن‌ها):</span> <code className="ltr">{d.files_root}</code><br />
              <span className="muted">فایل دیتابیس:</span> <code className="ltr">{d.db}</code></div>}
          </div>
        ) : <span className="muted">در حال خواندن…</span>}
      </section>

      <nav className="card no-print" aria-label="فهرست راهنما" style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {TOC.map(([id, t], i) => <a key={id} className="chip" href={`#${id}`}>{faDigits(i + 1)}. {t}</a>)}
      </nav>

      <Section id="arch" n={1} title="سامانه چطور کار می‌کند">
        <p>سامانه روی <strong>یک کامپیوتر</strong> در موسسه اجرا می‌شود که در این راهنما «سرور» صدایش می‌کنیم. دیتابیس (اطلاعات دانشجوها، قراردادها، سنجش) و بایگانی پوشه‌ها (اسکن مدارک، قراردادها، عکس‌ها) هم روی همین کامپیوتر است.</p>
        <p>بقیه‌ی کامپیوترهای موسسه چیزی نصب نمی‌کنند؛ فقط مرورگر (Chrome یا Edge) را باز می‌کنند و نشانی سرور را می‌زنند. پس همه همزمان روی یک اطلاعات کار می‌کنند و هیچ فایلی بین کامپیوترها جابه‌جا نمی‌شود.</p>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, justifyContent: "center", margin: "6px 0" }} aria-label="نمودار شبکه">
          {[["کامپیوترهای کارشناسان و مالی", "فقط مرورگر"], ["سوییچ / مودم موسسه", "کابل یا وای‌فای"], ["کامپیوتر سرور", "سامانه + دیتابیس + بایگانی"], ["هارد پشتیبان", "روزانه"]].map(([t, sub], i) => (
            <span key={t} style={{ display: "contents" }}>
              {i > 0 && <span aria-hidden="true" style={{ fontSize: 20, color: "var(--muted)" }}>←</span>}
              <span style={{ border: "1px solid var(--line, #dfe3e8)", borderRadius: 10, padding: "8px 14px", textAlign: "center", background: i === 2 ? "var(--blue-50, #eaf3fb)" : "transparent" }}>
                <strong style={{ display: "block" }}>{t}</strong><span className="muted" style={{ fontSize: 12 }}>{sub}</span>
              </span>
            </span>
          ))}
        </div>
        <p className="muted">سرور باید در ساعت کاری روشن باشد و پنجره‌ی سیاه سامانه رویش باز بماند. اگر سرور خاموش شود، بقیه هم به سامانه دسترسی ندارند.</p>
      </Section>

      <Section id="hw" n={2} title="سخت‌افزار پیشنهادی">
        <div className="table-wrap"><table className="data">
          <thead><tr><th>قطعه</th><th>حداقل</th><th>پیشنهادی</th><th>توضیح</th></tr></thead>
          <tbody>
            <tr><td><strong>کامپیوتر سرور</strong></td><td>Core i3 نسل ۸ / Ryzen 3، رم ۸ گیگ</td><td>Core i5 نسل ۱۰ به بعد / Ryzen 5، رم ۱۶ گیگ</td><td>یک کامپیوتر رومیزی معمولی کافی است؛ سرور مخصوص لازم نیست. بهتر است کسی پشتش کار روزانه نکند.</td></tr>
            <tr><td><strong>دیسک سرور</strong></td><td>SSD ۵۰۰ گیگ</td><td>SSD یک ترابایتی (NVMe)</td><td>اسکن مدارک هر دانشجو حدود ۲۰ تا ۵۰ مگابایت؛ برای هر ۱۰۰۰ دانشجو حدود ۵۰ گیگ در نظر بگیرید.</td></tr>
            <tr><td><strong>هارد پشتیبان</strong></td><td>هارد بیرونی ۱ ترابایت</td><td>دو هارد بیرونی ۲ ترابایتی</td><td>یکی در موسسه، یکی بیرون از موسسه (به نوبت عوض شوند).</td></tr>
            <tr><td><strong>یو‌پی‌اس (UPS)</strong></td><td>۶۵۰VA</td><td>۱۰۰۰ تا ۱۵۰۰VA</td><td>فقط برای سرور و مودم/سوییچ. قطع ناگهانی برق می‌تواند دیتابیس را خراب کند.</td></tr>
            <tr><td><strong>سوییچ شبکه</strong></td><td>۸ پورت گیگابیتی</td><td>۱۶ پورت گیگابیتی</td><td>سرور حتماً با کابل (نه وای‌فای) به شبکه وصل شود.</td></tr>
            <tr><td><strong>کابل</strong></td><td>Cat5e</td><td>Cat6</td><td>کامپیوترهای کارشناسان با کابل یا وای‌فای؛ هر دو کار می‌کند.</td></tr>
            <tr><td><strong>کامپیوتر کارشناسان</strong></td><td>رم ۴ گیگ، ویندوز ۱۰</td><td>رم ۸ گیگ</td><td>فقط مرورگر Chrome یا Edge (به‌روز) لازم است. موبایل و تبلت هم در همان شبکه کار می‌کند.</td></tr>
            <tr><td><strong>اسکنر</strong></td><td>اسکنر تخت</td><td>اسکنر اسنادی با تغذیه‌ی خودکار و دورو (ADF Duplex)</td><td>برای بارگذاری سریع مدارک. خروجی PDF یا JPG با کیفیت ۲۰۰ تا ۳۰۰ dpi کافی است.</td></tr>
            <tr><td><strong>چاپگر</strong></td><td>لیزری سیاه‌سفید</td><td>لیزری با چاپ دورو</td><td>برای قرارداد، فرم ثبت‌نام و فیش اقساط.</td></tr>
          </tbody>
        </table></div>
        <p className="muted">سیستم‌عامل سرور: ویندوز ۱۰ یا ۱۱ (نسخه‌ی Pro بهتر است، برای BitLocker). مک هم کار می‌کند (start.command).</p>
      </Section>

      <Section id="install" n={3} title="نصب روی کامپیوتر سرور (یک بار)">
        <ol style={{ display: "grid", gap: 8, paddingInlineStart: 22, margin: 0, listStyleType: "persian" }}>
          <li><strong>نصب سه برنامه</strong> (هر سه رایگان):
            <ul>
              <li><b>Python 3.12</b> از python.org — هنگام نصب حتماً تیک <b>Add python.exe to PATH</b> را بزنید. نسخه‌ی خیلی تازه (۳.۱۴ و بالاتر) نصب نکنید.</li>
              <li><b>Node.js</b> نسخه‌ی LTS از nodejs.org</li>
              <li><b>Git</b> از git-scm.com (برای به‌روزرسانی خودکار)</li>
            </ul>
          </li>
          <li><strong>گرفتن سامانه:</strong> پوشه‌ی سامانه را در یک جای ثابت بگذارید، مثلاً <code className="ltr">D:\daneshyar</code> (نه روی دسکتاپ و نه در پوشه‌ی Downloads):
            <Code>{`cd D:\\
git clone https://github.com/ebixs/daneshyar.git`}</Code></li>
          <li><strong>آیکون دسکتاپ:</strong> در پوشه‌ی <code>launcher</code> روی <code>install-shortcut.bat</code> دوبار کلیک کنید. آیکون «سامانه دانشیار» روی دسکتاپ ساخته می‌شود.</li>
          <li><strong>اولین اجرا:</strong> روی آیکون کلیک کنید. بار اول چند دقیقه طول می‌کشد (نصب بسته‌ها). بعد صفحه‌ی سامانه باز می‌شود و حساب «دسترسی کل» (مالک سامانه) ساخته می‌شود. رمز این حساب را جایی امن نگه دارید.</li>
          <li><strong>جای بایگانی:</strong> بایگانی پرونده‌ها به‌طور پیش‌فرض در پوشه‌ی <code className="ltr">backend\Mossese</code> و دیتابیس در <code className="ltr">backend\mosa_erp.db</code> است. اگر دیسک جدا برای بایگانی دارید، قبل از شروع کار یک متغیر محیطی ویندوز بسازید (Start ← «Edit the system environment variables» ← Environment Variables ← New):
            <Code>{`FILES_ROOT = D:\\Mossese`}</Code>
            <span className="muted">بعد از ساختن متغیر، آیکون سامانه را یک بار ببندید و دوباره باز کنید.</span></li>
          <li><strong>تنظیمات اولیه در سامانه:</strong> تنظیمات ← کاربران (برای هر نفر یک حساب با نقش درست)، دانشگاه‌های طرف قرارداد، مهر و امضا، نمایندگی‌ها. بعد «بایگانی ← ورود از اکسل» برای اطلاعات قبلی.</li>
          <li><strong>روشن شدن خودکار:</strong> کلید <kbd>Win</kbd>+<kbd>R</kbd>، بنویسید <code className="ltr">shell:startup</code> و آیکون سامانه را داخل پوشه‌ای که باز می‌شود کپی کنید. با هر روشن شدن ویندوز، سامانه خودش بالا می‌آید.</li>
          <li><strong>خاموش نشدن سرور:</strong> Settings ← System ← Power ← Sleep را روی <b>Never</b> بگذارید (صفحه‌نمایش می‌تواند خاموش شود).</li>
        </ol>
      </Section>

      <Section id="lan" n={4} title="شبکه کردن کامپیوترهای موسسه">
        <ol style={{ display: "grid", gap: 8, paddingInlineStart: 22, margin: 0, listStyleType: "persian" }}>
          <li><strong>همه در یک شبکه:</strong> سرور و بقیه‌ی کامپیوترها باید به همان مودم/سوییچ موسسه وصل باشند (کابل یا وای‌فای همان مودم).</li>
          <li><strong>نشانی ثابت برای سرور:</strong> در صفحه‌ی تنظیمات مودم (معمولاً <code className="ltr">192.168.1.1</code>) بخش DHCP Reservation / Static Lease، نشانی فعلی سرور را برای همیشه به آن رزرو کنید تا هر روز عوض نشود. نشانی فعلی سرور بالای همین صفحه نوشته شده.</li>
          <li><strong>شبکه‌ی «خصوصی» در ویندوز سرور:</strong> Settings ← Network &amp; Internet ← (شبکه‌ی وصل) ← Network profile را <b>Private</b> بگذارید.</li>
          <li><strong>باز کردن در فایروال سرور:</strong> PowerShell را با «Run as administrator» باز کنید و این یک خط را بزنید:
            <Code>{`New-NetFirewallRule -DisplayName "Daneshyar System" -Direction Inbound -Protocol TCP -LocalPort 5173 -Action Allow -Profile Private`}</Code>
            <span className="muted">فقط درگاه ۵۱۷۳ باز می‌شود؛ دیتابیس و Backend از بیرون سرور دیده نمی‌شوند.</span></li>
          <li><strong>روی هر کامپیوتر دیگر:</strong> مرورگر Chrome یا Edge را باز کنید و نشانی سرور را بزنید، مثلاً <strong className="ltr">{urls[0] || "http://192.168.1.10:5173"}</strong>. آن را به Bookmark اضافه کنید یا از منوی مرورگر «Install / Create shortcut» بزنید تا آیکونش روی دسکتاپ بیاید.</li>
          <li><strong>هر نفر با حساب خودش:</strong> برای هر نفر یک کاربر جدا با نقش درست بسازید (تنظیمات ← کاربران). هر کس از هر کامپیوتر فقط در حد نقش خودش کار می‌کند — جدول کامل در «تنظیمات ← دسترسی‌ها» و برای هر کاربر دکمه‌ی «دسترسی‌های من» پایین منو. مثلاً کارشناس مدارک، قرارداد امضاشده و فرم ثبت‌نام <b>دانشجوهای خودش</b> را بارگذاری می‌کند و همه‌ی فایل‌ها را می‌تواند ببیند و دانلود کند؛ «وصول مطالبات» فقط برای مالی، مدیر و دسترسی کل است.</li>
          <li><strong>همه‌چیز روی سرور ذخیره می‌شود:</strong> فایلی که از هر کامپیوتری بارگذاری شود، مستقیم در پوشه‌ی همان دانشجو روی سرور می‌نشیند (و پردازش‌های وصول در پوشه‌ی «_وصول مطالبات»). روی کامپیوتر کارشناس چیزی نمی‌ماند جز فایل‌هایی که خودش دانلود کند.</li>
          <li><strong>چه کسی چه کرد:</strong> «تنظیمات ← گزارش فعالیت» هر کار را با نام کاربر، زمان و نام دانشجو نشان می‌دهد (بارگذاری، دیدن/دانلود فایل، ویرایش، تأیید، کنسلی، وصول…) با فیلتر کاربر، نوع کار و تاریخ، و خروجی اکسل.</li>
          <li><strong>۱۰ کامپیوتر همزمان:</strong> بدون مشکل؛ سامانه برای کار همزمان چند نفر تنظیم شده است. برای این تعداد، رم ۱۶ گیگ و اتصال کابلی سرور پیشنهاد می‌شود.</li>
        </ol>
        <div className="alarm blue" style={{ fontSize: 13 }}><span>دکمه‌ی «باز کردن» فایل را فقط روی خود سرور با Word/Excel باز می‌کند. روی کامپیوترهای دیگر، عکس و PDF داخل صفحه نشان داده می‌شود و بقیه‌ی فایل‌ها با «دانلود» گرفته می‌شوند.</span></div>
        <div className="alarm yellow" style={{ fontSize: 13 }}><span>پوشه‌ی بایگانی را در شبکه Share نکنید و مستقیم در آن فایل نگذارید یا جابه‌جا نکنید؛ مدارک را از خود سامانه بارگذاری کنید تا همه‌چیز با پرونده‌ها جور بماند.</span></div>
      </Section>

      <Section id="daily" n={5} title="کار روزانه و به‌روزرسانی">
        <ul style={{ display: "grid", gap: 6, paddingInlineStart: 22, margin: 0 }}>
          <li>صبح سرور روشن شود؛ اگر سامانه خودکار بالا نیامد، روی آیکون دسکتاپ کلیک کنید.</li>
          <li><strong>به‌روزرسانی:</strong> هر بار که روی آیکون کلیک می‌شود، آخرین نسخه از گیت‌هاب گرفته می‌شود و نسخه‌ی قبلی بسته می‌شود. نسخه‌ی فعلی پایین منوی کناری نوشته شده. بعد از به‌روزرسانی، بقیه‌ی کامپیوترها فقط صفحه را یک بار تازه کنند (F5).</li>
          <li>پنجره‌ی سیاه سامانه روی سرور را نبندید؛ بستنش سامانه را برای همه خاموش می‌کند.</li>
          <li>آخر روز لازم نیست سامانه خاموش شود؛ اگر سرور خاموش می‌شود، اول پنجره‌ی سامانه را ببندید.</li>
        </ul>
      </Section>

      <Section id="backup" n={6} title="پشتیبان‌گیری (مهم‌ترین بخش)">
        <p>دو چیز باید پشتیبان داشته باشد: <strong>دیتابیس</strong> (یک فایل) و <strong>پوشه‌ی بایگانی</strong> (همه‌ی اسکن‌ها و قراردادها). قانون ۳-۲-۱: سه نسخه، روی دو وسیله‌ی مختلف، یکی بیرون از موسسه.</p>
        <ol style={{ display: "grid", gap: 8, paddingInlineStart: 22, margin: 0, listStyleType: "persian" }}>
          <li><strong>روزانه، دستی:</strong> تنظیمات ← پشتیبان ← «دانلود پشتیبان دیتابیس» (فقط دسترسی کل). فایل را روی هارد پشتیبان بریزید.</li>
          <li><strong>روزانه، خودکار (پیشنهادی):</strong> اسکریپت آماده‌ی <code className="ltr">launcher\backup.ps1</code> هم دیتابیس (کپی سالم حتی وقتی سامانه روشن است، ۶۰ نسخه‌ی آخر) و هم پوشه‌ی بایگانی را روی هارد پشتیبان می‌ریزد و جای آن‌ها را خودش پیدا می‌کند. یک بار امتحانش کنید (E: هارد پشتیبان است):
            <Code>{`powershell -ExecutionPolicy Bypass -File "D:\\daneshyar\\پروژه سامانه دانشیار\\launcher\\backup.ps1" -Dest "E:\\Daneshyar-Backup"`}</Code>
            بعد در <b>Task Scheduler</b> ویندوز: Create Basic Task ← Daily (مثلاً ساعت ۱۵) ← Start a program؛ در Program بنویسید <code className="ltr">powershell</code> و در Arguments بقیه‌ی همان خط بالا را (از <code className="ltr">-ExecutionPolicy</code> به بعد). تاریخچه‌ی اجراها در <code className="ltr">backup-history.txt</code> روی هارد پشتیبان است.</li>
          <li><strong>هفتگی:</strong> هارد پشتیبان دوم را به‌روز کنید و بیرون از موسسه نگه دارید (یا در یک فضای ابری امن رمزدار).</li>
          <li><strong>ماهانه، آزمایش برگرداندن:</strong> یک پشتیبان را روی کامپیوتر دیگری باز کنید و ببینید سالم است. پشتیبانی که هیچ‌وقت آزمایش نشده قابل اعتماد نیست.</li>
        </ol>
        <p className="muted">برگرداندن: سامانه را ببندید، فایل پشتیبان را به اسم <code className="ltr">mosa_erp.db</code> در پوشه‌ی <code>backend</code> بگذارید و پوشه‌ی <code>Mossese</code> را از پشتیبان کپی کنید، بعد آیکون را بزنید.</p>
      </Section>

      <Section id="remote" n={7} title="دسترسی از بیرون موسسه (اختیاری)">
        <p>به‌طور پیش‌فرض سامانه فقط داخل شبکه‌ی موسسه دیده می‌شود و همین امن‌ترین حالت است.</p>
        <ul style={{ display: "grid", gap: 6, paddingInlineStart: 22, margin: 0 }}>
          <li><strong>هرگز</strong> درگاه ۵۱۷۳ را در مودم به اینترنت باز نکنید (Port Forwarding)؛ اطلاعات شخصی دانشجوها در معرض حمله قرار می‌گیرد.</li>
          <li>اگر نمایندگی‌ها یا کارمندی از خانه باید وصل شوند، راه درست <b>VPN</b> است: یا VPN خود مودم/روتر موسسه، یا یک VPN شبکه‌ی خصوصی. بعد از وصل شدن به VPN، همان نشانی داخلی را می‌زنند.</li>
          <li>اگر روزی تعداد کاربران بیرونی زیاد شد، سامانه را می‌شود روی یک سرور مجازی با دیتابیس PostgreSQL و HTTPS برد؛ این یک مرحله‌ی جداست.</li>
        </ul>
      </Section>

      <Section id="security" n={8} title="امنیت اطلاعات دانشجویان">
        <ul style={{ display: "grid", gap: 6, paddingInlineStart: 22, margin: 0 }}>
          <li>ویندوز سرور رمز داشته باشد و با <kbd>Win</kbd>+<kbd>L</kbd> قفل شود؛ ترجیحاً BitLocker روی دیسک‌های سرور و هارد پشتیبان روشن باشد.</li>
          <li>نقش «دسترسی کل» فقط برای مالک سامانه؛ بقیه نقش کارشناس، مالی یا مدیر. کاربری که از موسسه رفت، همان روز غیرفعال شود.</li>
          <li>رمزها شخصی است و نباید یادداشت روی میز باشد. رمز را می‌شود از پایین منوی کناری عوض کرد.</li>
          <li>اطلاعات دانشجوها (اکسل‌ها، اسکن‌ها، دیتابیس) هیچ‌وقت در گیت‌هاب نمی‌رود؛ فقط کد سامانه آن‌جاست.</li>
          <li>آنتی‌ویروس ویندوز (Defender) روشن و ویندوز به‌روز باشد. فلش ناشناس به سرور نزنید.</li>
          <li>هر کاری در سامانه با نام کاربر در «تنظیمات ← گزارش فعالیت» ثبت می‌شود.</li>
        </ul>
      </Section>

      <Section id="trouble" n={9} title="عیب‌یابی">
        <div className="table-wrap"><table className="data">
          <thead><tr><th>مشکل</th><th>راه حل</th></tr></thead>
          <tbody>
            <tr><td>از کامپیوترهای دیگر صفحه باز نمی‌شود</td><td>۱) سامانه روی سرور باز است؟ ۲) نشانی سرور عوض نشده؟ (بالای همین صفحه روی خود سرور) ۳) قانون فایروال بخش ۴ زده شده و شبکه Private است؟ ۴) هر دو کامپیوتر به یک مودم وصل‌اند؟</td></tr>
            <tr><td>«Backend روشن نشد»</td><td>چند خط آخر پنجره را ببینید؛ متن کامل در فایل <code className="ltr">backend.log</code> داخل پوشه‌ی سامانه است. اگر درباره‌ی نصب بسته‌ها است، Python 3.12 نصب کنید، پوشه‌ی <code className="ltr">backend\.venv</code> را پاک کنید و دوباره آیکون را بزنید.</td></tr>
            <tr><td>«Python / Node.js نصب نیست»</td><td>طبق بخش ۳ نصب کنید (تیک Add to PATH)، کامپیوتر را یک بار ری‌استارت کنید.</td></tr>
            <tr><td>به‌روزرسانی انجام نشد (git pull)</td><td>اینترنت را چک کنید؛ سامانه با نسخه‌ی قبلی کار می‌کند. اگر پیام ورود به گیت‌هاب آمد، یک بار وارد شوید.</td></tr>
            <tr><td>سامانه کند است</td><td>سرور با کابل وصل باشد، کار سنگین دیگری رویش اجرا نشود، فضای خالی دیسک (بالای همین صفحه) کمتر از ۵۰ گیگ نباشد.</td></tr>
            <tr><td>صفحه‌ی سفید یا قدیمی بعد از به‌روزرسانی</td><td>در مرورگر <kbd>Ctrl</kbd>+<kbd>F5</kbd> بزنید.</td></tr>
            <tr><td>برق رفت و سامانه بالا نمی‌آید</td><td>آیکون را دوباره بزنید (نسخه‌ی نیمه‌کاره را خودش می‌بندد). اگر دیتابیس خراب شده بود، از آخرین پشتیبان برگردانید (بخش ۶).</td></tr>
          </tbody>
        </table></div>
        <p className="muted">توسعه‌دهنده: مهندس ابراهیم سلیمی</p>
      </Section>
    </>
  );
}
