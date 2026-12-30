import { useEffect, useRef, useState } from "react";
import { Modal } from "./ui.jsx";
import Icon from "./Icon.jsx";
import { saveBlob } from "../lib/api.js";

// D-101 + D-117: نمایش فایل داخل خود سامانه (بدون دانلود) با دکمه‌ی «بستن»:
// عکس و PDF مستقیم، Word (فرم ثبت‌نام، قرارداد) و Excel با تبدیل در خود مرورگر.
const kindOf = (f) => {
  const n = (f.name || "").toLowerCase();
  if (/^image\//.test(f.type) || /\.(jpe?g|png|gif|webp|bmp)$/.test(n)) return "img";
  if (f.type === "application/pdf" || n.endsWith(".pdf")) return "pdf";
  if (n.endsWith(".docx")) return "docx";
  if (/\.(xlsx|xlsm|xls)$/.test(n)) return "xlsx";
  if (/^text\//.test(f.type) || n.endsWith(".txt")) return "text";
  return "other";
};

// فرم‌های سنجش کادر متن (Text Box) دارند که نمایشگر مرورگر نمی‌شناسد؛ متن کادرها به‌صورت متن ساده
// در همان جا گذاشته می‌شود تا اطلاعات پرشده دیده شود (نمایش دقیق = PDF از سرور).
async function flattenTextBoxes(JSZip, blob) {
  const zip = await JSZip.loadAsync(blob);
  const file = zip.file("word/document.xml");
  if (!file) return blob;
  let xml = await file.async("string");
  if (!xml.includes("mc:AlternateContent")) return blob;
  xml = xml.replace(/<mc:AlternateContent\b[\s\S]*?<\/mc:AlternateContent>/g, (block) => {
    if (block.includes("<mc:Fallback")) return block;
    const texts = [...block.matchAll(/<w:t(?:\s[^>]*)?>([^<]*)<\/w:t>/g)].map((m) => m[1]).join(" ").trim();
    return texts ? `<w:t xml:space="preserve"> [${texts}] </w:t>` : "";  // خود AlternateContent داخل w:r است
  });
  zip.file("word/document.xml", xml);
  return zip.generateAsync({ type: "blob" });
}

function OfficePreview({ f, kind }) {
  const box = useRef(null);
  const [state, setState] = useState("loading");
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        if (kind === "docx") {
          const [{ renderAsync }, { default: JSZip }] = await Promise.all([import("docx-preview"), import("jszip")]);
          if (!alive || !box.current) return;
          box.current.innerHTML = "";
          await renderAsync(await flattenTextBoxes(JSZip, f.blob), box.current, null, { inWrapper: true, ignoreLastRenderedPageBreak: true, breakPages: true });
        } else {
          const XLSX = await import("xlsx");
          const wb = XLSX.read(new Uint8Array(await f.blob.arrayBuffer()), { type: "array" });
          if (!alive || !box.current) return;
          box.current.innerHTML = wb.SheetNames.map((n) => `<h3 class="xl-title">${n.replace(/</g, "&lt;")}</h3>` + XLSX.utils.sheet_to_html(wb.Sheets[n], { header: "", footer: "" })).join("");
        }
        if (alive) setState("ok");
      } catch (e) {
        console.error("پیش‌نمایش فایل:", e);  // eslint-disable-line no-console
        if (alive) setState("error");
      }
    })();
    return () => { alive = false; };
  }, [f, kind]);
  return (
    <>
      {state === "loading" && <p className="muted">در حال آماده‌سازی نمایش…</p>}
      {state === "error" && <div className="alarm yellow"><span>نمایش این فایل در سامانه ممکن نشد؛ با «دانلود» بازش کنید.</span></div>}
      <div ref={box} className={`office-preview ${kind}`} dir={kind === "xlsx" ? "rtl" : undefined} />
    </>
  );
}

export default function FileViewer() {
  const [f, setF] = useState(null);
  useEffect(() => {
    const on = (e) => setF((old) => { if (old) URL.revokeObjectURL(old.url); return e.detail; });
    window.addEventListener("file-preview", on);
    return () => window.removeEventListener("file-preview", on);
  }, []);
  if (!f) return null;
  const close = () => { URL.revokeObjectURL(f.url); setF(null); };
  const kind = kindOf(f);
  return (
    <Modal title={f.name} onClose={close} actions={<>
      {(kind === "pdf" || kind === "img") && <button className="btn" onClick={() => window.open(f.url, "_blank")}><Icon name="external" size={15} />در زبانه‌ی جدید</button>}
      <button className="btn" onClick={() => saveBlob(f.blob, f.name)}><Icon name="download" size={15} />دانلود</button>
      <button className="btn primary" onClick={close}>بستن</button>
    </>}>
      <div className="file-viewer">
        {kind === "img" ? <img src={f.url} alt={f.name} />
          : kind === "pdf" || kind === "text" ? <iframe src={f.url} title={f.name} style={kind === "text" ? { background: "#fff" } : undefined} />
          : kind === "docx" || kind === "xlsx" ? <OfficePreview f={f} kind={kind} />
          : <div className="alarm blue"><span>این نوع فایل ({f.name.split(".").pop()}) داخل سامانه نمایش داده نمی‌شود؛ با «دانلود» بازش کنید.</span></div>}
      </div>
    </Modal>
  );
}
