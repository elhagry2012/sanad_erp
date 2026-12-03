"""النسخ الاحتياطي والاستعادة (المدير العام فقط): تنزيل نسخة كاملة للجهاز، واسترجاع أي نسخة في أي وقت."""
import hashlib

import pandas as pd
import streamlit as st

from database import db
from utils import theme, auth, security, backup

CONFIRM_WORD = "استعادة"


def _current_counts() -> dict:
    conn = db.get_conn()
    try:
        return backup._counts(conn)
    finally:
        conn.close()


def _inspect(data: bytes, name: str):
    """نتيجة الفحص تُحفظ ببصمة الملف حتى لا يُعاد فك وفحص نفس الملف مع كل تحديث للصفحة."""
    sig = hashlib.sha256(data).hexdigest()
    cached = st.session_state.get("_restore_inspect")
    if cached and cached[0] == sig:
        return cached[1]
    info = backup.inspect_backup(data, name)
    st.session_state["_restore_inspect"] = (sig, info)
    return info


def _restore_flow(data: bytes, name: str, key: str) -> None:
    try:
        info = _inspect(data, name)
    except backup.BackupError as e:
        st.error(f"❌ {e}")
        return
    st.success(f"✅ النسخة سليمة — {('تاريخها: ' + info.created_at) if info.created_at else 'بدون بيان تاريخ (ملف قاعدة مباشر)'}"
               f" — صور الفواتير: {len(info.images)}")
    now = _current_counts()
    cmp = pd.DataFrame({"البيان": list(info.counts), "في النسخة": list(info.counts.values()),
                        "الحالي الآن": [now.get(k, 0) for k in info.counts]})
    st.dataframe(cmp, hide_index=True, use_container_width=True)
    st.warning("⚠️ الاستعادة **تستبدل كل البيانات الحالية** بمحتوى هذه النسخة (كل المطاعم والمستخدمين). تؤخذ نسخة أمان تلقائية "
               "من الوضع الحالي أولًا، وبعد الاستعادة يُطلب من الجميع تسجيل الدخول من جديد.")
    ok = st.checkbox("أفهم أن البيانات الحالية ستُستبدل بهذه النسخة", key=f"{key}_ack")
    word = st.text_input(f"للتأكيد اكتب كلمة «{CONFIRM_WORD}»", key=f"{key}_word")
    if st.button("♻️ استعادة هذه النسخة الآن", type="primary", disabled=not (ok and word.strip() == CONFIRM_WORD),
                 key=f"{key}_go", use_container_width=True):
        try:
            with st.spinner("جارٍ الاستعادة..."):
                safety = backup.restore_backup(auth.username(), info)
            st.cache_data.clear()
            st.session_state.pop("_restore_inspect", None)
            st.session_state["_restore_nonce"] = st.session_state.get("_restore_nonce", 0) + 1
            st.success(f"✅ تمت الاستعادة. نسخة الأمان من الوضع السابق: {safety or '—'}. سجّل الدخول من جديد.")
            st.button("متابعة إلى شاشة الدخول", key=f"{key}_relogin")
        except (backup.BackupError, security.PermissionDenied) as e:
            st.error(f"❌ {e}")


def render():
    me = auth.username()
    theme.header("النسخ الاحتياطي والاستعادة", "للمدير العام فقط — كل عملية تُسجَّل في سجل الأمان")
    if not auth.is_admin():
        st.error("هذه الشاشة للمدير العام فقط.")
        return

    st.markdown("#### 💾 أخذ نسخة احتياطية الآن")
    st.caption("ملف ZIP واحد يحتوي قاعدة البيانات كاملة (كل المطاعم والحسابات) + صور الفواتير + بيان بالتاريخ والأعداد. "
               "يُنزَّل مباشرة إلى جهازك. احفظه في مكان آمن: يحتوي كل البيانات المالية وكلمات المرور المشفّرة.")
    c1, c2 = st.columns(2)
    with c1:
        st.download_button("⬇️ تنزيل نسخة احتياطية كاملة", data=lambda: backup.build_backup(me), file_name=backup.backup_filename(),
                           mime="application/zip", type="primary", on_click="ignore", use_container_width=True, key="bk_download")
    with c2:
        if st.button("حفظ نسخة إضافية على الخادم", use_container_width=True, key="bk_server"):
            try:
                st.success(f"تم الحفظ على الخادم: {security.backup_now(me).name}")
            except security.PermissionDenied as e:
                st.error(str(e))

    st.divider()
    st.markdown("#### ♻️ استعادة نسخة احتياطية")
    src = st.radio("مصدر النسخة", ["file", "server"], horizontal=True, key="bk_src",
                   format_func={"file": "📤 ملف من جهازي", "server": "🗄️ نسخة محفوظة على الخادم"}.get)
    if src == "file":
        up = st.file_uploader("ملف النسخة (ZIP من هذا النظام أو ملف ‎.db‎)", type=["zip", "db"], max_upload_size=200,
                              key=f"bk_up_{st.session_state.get('_restore_nonce', 0)}")
        if up is not None:
            _restore_flow(up.getvalue(), up.name, "rs_file")
    else:
        files = sorted(db.BACKUP_DIR.glob("sanad_*.db"), reverse=True) if db.BACKUP_DIR.exists() else []
        st.caption(f"نسخ تلقائية يومية + نسخ ما قبل الترقية والاستعادة (آخر {db.KEEP_BACKUPS} نسخة). على الاستضافات التي لا تحفظ "
                   "الملفات بعد إعادة التشغيل (مثل Streamlit Community Cloud) قد تختفي هذه النسخ، فاعتمد على التنزيل لجهازك.")
        if not files:
            st.info("لا توجد نسخ محفوظة على الخادم.")
        else:
            pick = st.selectbox("اختر النسخة", files, format_func=lambda p: f"{p.name} — {p.stat().st_size // 1024} KB", key="bk_pick")
            _restore_flow(pick.read_bytes(), pick.name, f"rs_srv_{pick.name}")
