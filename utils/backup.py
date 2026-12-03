"""النسخ الاحتياطي الكامل والاستعادة (المدير العام فقط).

النسخة = ملف ZIP واحد يُنزَّل للجهاز مباشرة:
    sanad.db         لقطة متسقة من قاعدة البيانات (SQLite backup API، لا نسخ للملف الحي أثناء الكتابة)
    invoice_images/  صور فواتير الشراء
    manifest.json    وقت النسخة، إصدار البنية، أعداد السجلات، وبصمة sha256 للقاعدة

الاستعادة تقبل ملف ZIP السابق أو ملف ‎.db‎ مباشرة، وتمر بهذه الخطوات قبل أي تغيير:
    1) فحص الصيغة والحجم (حماية من ملفات ZIP المضغوطة بشكل خبيث)  2) فتح القاعدة في الذاكرة فقط
    3) PRAGMA integrity_check + وجود الجداول الأساسية + وجود حساب مدير عام  4) رفض نسخة من إصدار أحدث من الكود
ثم: نسخة أمان تلقائية من الوضع الحالي ← استبدال المحتوى في معاملة واحدة ← ترقية البنية إن كانت النسخة أقدم ←
إنهاء كل الجلسات (يدخل الجميع من جديد) ← تسجيل العملية في سجل الأمان.

لا تُستخدم ملفات مؤقتة: كل شيء في الذاكرة، فيعمل على Streamlit Cloud والحاويات بنفس الطريقة.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import zipfile
from dataclasses import dataclass, field
from datetime import datetime

from database import db
from utils.audit import log
from utils.security import _require_admin

MAX_BACKUP_BYTES = 200 * 1024 * 1024          # أقصى حجم لملف النسخة المرفوع
MAX_UNZIPPED_BYTES = 600 * 1024 * 1024        # أقصى حجم بعد فك الضغط (حماية من zip bomb)
REQUIRED_TABLES = {"users", "clients", "items", "audit_log", "treasury_transactions"}
COUNT_TABLES = {"clients": "المطاعم", "users": "المستخدمون", "items": "الأصناف", "purchase_invoices": "فواتير الشراء",
                "pos_sales": "سطور المبيعات", "expenses": "المصروفات", "treasury_transactions": "حركات الخزينة"}
_IMAGE_NAME = re.compile(r"^[0-9a-f]{32}\.(jpg|jpeg|png|webp)$")
_SQLITE_MAGIC = b"SQLite format 3\x00"


class BackupError(ValueError):
    """رسالة مُعدّة للمستخدم (لا تحتوي مسارات أو تفاصيل داخلية)."""


@dataclass
class BackupInfo:
    db_bytes: bytes
    images: dict[str, bytes] = field(default_factory=dict)
    created_at: str = ""
    schema: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    source: str = ""


# ------------------------------------------------------------------ أدوات داخلية
def _snapshot_bytes() -> bytes:
    """لقطة متسقة من القاعدة الحية إلى بايتات في الذاكرة."""
    src, mem = db.get_conn(), sqlite3.connect(":memory:")
    try:
        src.backup(mem)
        return mem.serialize()
    finally:
        mem.close()
        src.close()


def _open_memory(data: bytes) -> sqlite3.Connection:
    if len(data) < 100 or not data.startswith(_SQLITE_MAGIC):
        raise BackupError("الملف ليس قاعدة بيانات سند صالحة.")
    buf = bytearray(data)
    buf[18] = buf[19] = 1               # نسخة منسوخة من قاعدة بوضع WAL: تُفتح كقاعدة عادية في الذاكرة
    mem = sqlite3.connect(":memory:")
    try:
        mem.deserialize(bytes(buf))
        mem.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.DatabaseError:
        mem.close()
        raise BackupError("ملف قاعدة البيانات تالف أو غير مقروء.")
    return mem


def _counts(conn) -> dict[str, int]:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {label: int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t, label in COUNT_TABLES.items() if t in tables}


def _validate(mem: sqlite3.Connection) -> tuple[int, dict]:
    ok = mem.execute("PRAGMA integrity_check").fetchone()[0]
    if ok != "ok":
        raise BackupError("فحص سلامة قاعدة البيانات فشل؛ النسخة تالفة ولن تُستعاد.")
    tables = {r[0] for r in mem.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = REQUIRED_TABLES - tables
    if missing:
        raise BackupError("الملف لا يحتوي جداول نظام سند الأساسية؛ ليس نسخة احتياطية من هذا النظام.")
    if not mem.execute("SELECT 1 FROM users WHERE role='admin' AND is_active=1").fetchone():
        raise BackupError("النسخة لا تحتوي حساب مدير عام نشط؛ استعادتها ستغلق النظام عليك.")
    schema = int(mem.execute("PRAGMA user_version").fetchone()[0])
    if schema > db.schema_version():
        raise BackupError("هذه النسخة من إصدار أحدث من البرنامج الحالي؛ حدّث البرنامج أولًا ثم استعدها.")
    return schema, _counts(mem)


# ------------------------------------------------------------------ إنشاء النسخة
def backup_filename() -> str:
    return f"sanad_backup_{datetime.now():%Y-%m-%d_%H-%M-%S}.zip"


def build_backup(by: str) -> bytes:
    """نسخة كاملة (قاعدة + صور + بيان) كبايتات ZIP جاهزة للتنزيل. للمدير العام فقط، وتُسجَّل."""
    _require_admin(by)
    data = _snapshot_bytes()
    mem = _open_memory(data)
    try:
        counts, schema = _counts(mem), int(mem.execute("PRAGMA user_version").fetchone()[0])
    finally:
        mem.close()
    images = sorted(p for p in db.IMAGES_DIR.glob("*") if p.is_file() and _IMAGE_NAME.match(p.name)) if db.IMAGES_DIR.exists() else []
    manifest = {"app": "sanad_erp", "format": 1, "created_at": datetime.now().isoformat(timespec="seconds"), "created_by": by,
                "schema_version": schema, "db_sha256": hashlib.sha256(data).hexdigest(), "db_bytes": len(data),
                "images": len(images), "counts": counts}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("sanad.db", data)
        for p in images:
            z.write(p, f"invoice_images/{p.name}")
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    out = buf.getvalue()
    with db.tx() as c:
        log(c, by, "export", "backup", None, f"تنزيل نسخة احتياطية كاملة ({len(out) // 1024} KB، {len(images)} صورة)")
    return out


# ------------------------------------------------------------------ قراءة وفحص نسخة مرفوعة (بدون أي تغيير)
def inspect_backup(data: bytes, filename: str) -> BackupInfo:
    if not data:
        raise BackupError("الملف فارغ.")
    if len(data) > MAX_BACKUP_BYTES:
        raise BackupError(f"حجم الملف أكبر من {MAX_BACKUP_BYTES // 1024 // 1024} ميجابايت.")
    info = BackupInfo(db_bytes=b"", source=filename)
    if data[:4] == b"PK\x03\x04":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise BackupError("ملف ZIP تالف.")
        with z:
            entries = z.infolist()
            if sum(e.file_size for e in entries) > MAX_UNZIPPED_BYTES:
                raise BackupError("محتوى النسخة بعد فك الضغط أكبر من المسموح.")
            names = {e.filename for e in entries}
            if "sanad.db" not in names:
                raise BackupError("ملف ZIP لا يحتوي sanad.db؛ ليس نسخة احتياطية من سند.")
            info.db_bytes = z.read("sanad.db")
            for e in entries:                 # الصور: أسماء مولّدة فقط (uuid.ext) داخل invoice_images/ — لا مسارات أخرى
                folder, _, name = e.filename.partition("/")
                if folder == "invoice_images" and _IMAGE_NAME.match(name) and not e.is_dir():
                    info.images[name] = z.read(e)
            if "manifest.json" in names:
                try:
                    info.created_at = str(json.loads(z.read("manifest.json")).get("created_at", ""))
                except ValueError:
                    pass
    else:
        info.db_bytes = data
    mem = _open_memory(info.db_bytes)
    try:
        info.schema, info.counts = _validate(mem)
    finally:
        mem.close()
    return info


# ------------------------------------------------------------------ الاستعادة
def restore_backup(by: str, info: BackupInfo) -> str:
    """يستبدل القاعدة الحالية بمحتوى النسخة. يرجع اسم نسخة الأمان التي أُخذت من الوضع السابق."""
    _require_admin(by)
    mem = _open_memory(info.db_bytes)
    try:
        _validate(mem)                                    # إعادة الفحص (لا نثق بحالة سابقة)
        safety = db.backup_db(force=True)                 # نسخة أمان من الوضع الحالي قبل الاستبدال
        with db.tx() as c:
            log(c, by, "restore", "backup", None,
                f"بدء استعادة نسخة احتياطية: {info.source} — نسخة أمان من الوضع السابق: {safety.name if safety else '—'}")
        live = db.get_conn()
        try:
            mem.backup(live)                              # نسخ كل الصفحات في معاملة واحدة: إما كاملة أو لا شيء
        finally:
            live.close()
    finally:
        mem.close()
    if info.images:
        db.IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        for name, blob in info.images.items():
            target = db.IMAGES_DIR / name
            if not target.exists():
                target.write_bytes(blob)
    db.init_db()                                          # ترقية البنية إن كانت النسخة من إصدار أقدم
    with db.tx() as c:
        c.execute("DELETE FROM sessions")                 # جلسات النسخة القديمة لا يُعتد بها: الجميع يدخل من جديد
        log(c, by, "restore", "backup", None,
            f"تمت استعادة نسخة احتياطية: {info.source} ({info.created_at or 'بدون تاريخ'}) — {len(info.images)} صورة")
    return safety.name if safety else ""
