"""تنظیمات سندها: مشخصات و لوگوی موسسه، و تصویر مهر و امضا (D-89) برای قرارداد/فیش/فرم."""
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import auth
from ..config import SETTINGS_DIR, STAMP_PATH
from ..engines import doc_engine as de
from pydantic import BaseModel, Field

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/stamp", dependencies=[Depends(auth.require_user)])
def stamp_info():
    if not STAMP_PATH.is_file():
        return {"exists": False}
    st = STAMP_PATH.stat()
    return {"exists": True, "size": st.st_size, "updated": datetime.fromtimestamp(st.st_mtime, timezone.utc)}


@router.get("/stamp/image", dependencies=[Depends(auth.require_user)])
def stamp_image():
    if not STAMP_PATH.is_file():
        raise HTTPException(404, "مهر بارگذاری نشده")
    return FileResponse(STAMP_PATH, media_type="image/png")


@router.post("/stamp", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
async def upload_stamp(file: UploadFile = File(...)):
    """PNG شفاف بهترین است؛ JPG هم پذیرفته و به PNG تبدیل می‌شود (پس‌زمینه‌ی سفید شفاف می‌شود)."""
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "حجم تصویر بیشتر از ۵ مگابایت است")
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        raise HTTPException(422, "فایل تصویر معتبر نیست (PNG یا JPG)")
    # سفیدِ تقریباً خالص → شفاف، تا مهر روی متن و خطوط جدول تمیز بنشیند
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b, a = px[x, y]
            if r > 235 and g > 235 and b > 235:
                px[x, y] = (255, 255, 255, 0)
    im.thumbnail((900, 900))
    STAMP_PATH.parent.mkdir(parents=True, exist_ok=True)
    im.save(STAMP_PATH, "PNG")
    return stamp_info()


@router.delete("/stamp", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
def delete_stamp():
    STAMP_PATH.unlink(missing_ok=True)
    return {"exists": False}


# ---------------------------------------------------------------- مشخصات موسسه

class InstituteIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    reg_no: str = Field("", max_length=50)
    address: str = Field("", max_length=400)
    phone: str = Field("", max_length=30)
    admin_phone: str = Field("", max_length=30)


@router.get("/institute", dependencies=[Depends(auth.require_user)])
def institute_info():
    data = de.load_institute()
    return {**data, "customized": de.institute_path().is_file(), "has_logo": (SETTINGS_DIR / "logo.png").is_file()}


@router.put("/institute", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
def update_institute(body: InstituteIn):
    de.save_institute(body.model_dump())
    return institute_info()


@router.get("/logo/image", dependencies=[Depends(auth.require_user)])
def logo_image():
    return FileResponse(de.logo_path(), media_type="image/png")


@router.post("/logo", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
async def upload_logo(file: UploadFile = File(...)):
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "حجم تصویر بیشتر از ۵ مگابایت است")
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        raise HTTPException(422, "فایل تصویر معتبر نیست (PNG یا JPG)")
    im.thumbnail((600, 600))
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    im.save(SETTINGS_DIR / "logo.png", "PNG")
    return institute_info()


@router.delete("/logo", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
def delete_logo():
    (SETTINGS_DIR / "logo.png").unlink(missing_ok=True)
    return institute_info()
