"""تست موتور پوشه — فقط با کتابخانه‌ی استاندارد؛ اجرا:  python -m tests.test_folder_engine  (از داخل backend/)"""
import tempfile
from pathlib import Path

from app.engines import folder_engine as fe


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc:
        return True
    return False


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "Mossese"
        root.mkdir()

        # --- نام‌ها و سال
        assert fe.year_from_code("14050104007") == 1405
        assert fe.year_from_code("4050202001") == 1405
        assert fe.level_folder_name("04") == "کارشناسی ارشد 04"
        assert fe.docs_subdir_name("01") == "مدارک دانش آموز" and fe.docs_subdir_name("07") == "مدارک دانش آموز"
        assert fe.docs_subdir_name("03") == "مدارک دانشجو"
        assert fe.clean_name('  علی   <محمدی>: ') == "علی محمدی"
        assert fe.clean_name("نیم\u200cفاصله") == "نیم\u200cفاصله"  # نیم‌فاصله حفظ می‌شود
        assert raises(fe.FolderError, fe.clean_name, "   ")
        assert raises(fe.FolderError, fe.level_folder_name, "09")
        assert raises(fe.FolderError, fe.year_from_code, "123")

        # --- ساخت پوشه‌ی مؤسسه (مثال خود ابراهیم: ارشد، کد 14050104007)
        p = fe.create_case_folder(root, first_name="ابراهیم", last_name="سلیمی", code="14050104007", level="04")
        assert p == root / "1405" / "کارشناسی ارشد 04" / "ابراهیم سلیمی 14050104007"
        assert sorted(x.name for x in p.iterdir()) == sorted(["فرم ثبت نام", "قرارداد", "مدارک دانشجو"])

        # --- دیپلم: «مدارک دانش آموز»
        p2 = fe.create_case_folder(root, first_name="سارا", last_name="رضایی", code="14050101001", level="01")
        assert (p2 / "مدارک دانش آموز").is_dir() and not (p2 / "مدارک دانشجو").exists()

        # --- نمایندگی (نمایندگی ۲ 02، کاردانی 02)
        pa = fe.create_case_folder(
            root, first_name="محمد", last_name="رضایی", code="4050202001", level="02",
            agency_name="نمایندگی ۲", agency_code="02",
        )
        assert pa == root / "1405" / "نمایندگی ها" / "نمایندگی ۲ 02" / "کاردانی 02" / "محمد رضایی 4050202001"
        assert raises(fe.FolderError, fe.case_folder_path, root, first_name="a", last_name="b",
                      code="4050202001", level="02", agency_name="نمایندگی ۲")  # کد نمایندگی ندارد

        # --- بازنویسی ممنوع
        assert raises(fe.FolderExists, fe.create_case_folder, root, first_name="ابراهیم",
                      last_name="سلیمی", code="14050104007", level="04")

        # --- path traversal
        assert raises(fe.FolderError, fe.graduate_copy, root, Path(tmp), 1405)  # مبدأ بیرون از ریشه
        assert raises(fe.FolderError, fe.case_folder_path, root, first_name="..", last_name="x",
                      code="14050104007", level="04")          # نام «..» رد می‌شود
        ok = fe.case_folder_path(root, first_name="../../x", last_name="y", code="14050104007", level="04")
        assert root.resolve() in ok.resolve().parents          # «/» پاک می‌شود، مسیر از ریشه خارج نمی‌شود

        # --- فارغ‌التحصیلی: کپی کامل، اصل می‌ماند
        (p / "مدارک دانشجو" / "کارت ملی.jpg").write_text("x", encoding="utf8")
        g = fe.graduate_copy(root, p, 1408)
        assert g == root / "1408" / "فارغ التحصیل ها" / p.name
        assert (g / "مدارک دانشجو" / "کارت ملی.jpg").read_text(encoding="utf8") == "x"
        assert p.is_dir() and (p / "مدارک دانشجو" / "کارت ملی.jpg").exists()  # اصل دست‌نخورده
        assert raises(fe.FolderExists, fe.graduate_copy, root, p, 1408)       # کپی تکراری ممنوع
        assert raises(fe.FolderMissing, fe.graduate_copy, root, root / "1405" / "نیست", 1408)

        # --- کنسلی: بدون فسخ‌نامه هیچ چیز جابه‌جا نمی‌شود
        letter = Path(tmp) / "فسخ_امضاشده.pdf"
        assert raises(fe.FolderMissing, fe.cancel_move, root, p2, 1405, letter)
        assert p2.is_dir() and not (root / "1405" / "کنسلی ها").exists()

        # --- کنسلی: انتقال کامل + فسخ‌نامه داخل پوشه‌ی فرد
        letter.write_text("signed", encoding="utf8")
        (p2 / "قرارداد" / "قرارداد.pdf").write_text("c", encoding="utf8")
        dest = fe.cancel_move(root, p2, 1405, letter)
        assert dest == root / "1405" / "کنسلی ها" / p2.name
        assert not p2.exists()                                              # از جای اصلی کنده شد
        assert (dest / "قرارداد" / "قرارداد.pdf").read_text(encoding="utf8") == "c"
        assert (dest / "فصخ نامه" / "فسخ_امضاشده.pdf").read_text(encoding="utf8") == "signed"
        assert raises(fe.FolderMissing, fe.cancel_move, root, p2, 1405, letter)  # دیگر مبدأ ندارد

        # --- برگرداندن انتقال
        fe.undo_cancel_move(dest, p2)
        assert p2.is_dir() and not dest.exists() and not (p2 / "فصخ نامه").exists()
        assert (p2 / "قرارداد" / "قرارداد.pdf").exists()

    print("همه‌ی تست‌های موتور پوشه موفق بود ✔")


if __name__ == "__main__":
    main()
