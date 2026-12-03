"""سند للأعمال - نقطة التشغيل. التشغيل: streamlit run app.py"""
import streamlit as st

from database.db import init_db, backup_db, schema_version, ensure_schema
from utils import theme, auth, security, config, controls, i18n

i18n.install()                                  # ترجمة الواجهة عند اختيار English (مرة لكل عملية خادم؛ لا أثر في العربية)
st.set_page_config(page_title=i18n.t("سند للأعمال"), page_icon=str(theme.LOGO), layout="wide", initial_sidebar_state="auto")


@st.cache_resource(ttl=3600, show_spinner=False)
def _bootstrap(schema: int) -> bool:
    """تهيئة المخازن الافتراضية والمدير الأول والنسخ الاحتياطي. بصمة البنية جزء من مفتاح التخزين المؤقت،
    فتُعاد التهيئة فورًا بعد أي تحديث للكود (وترقية البنية نفسها تتم تلقائيًا عند كل اتصال بالقاعدة)."""
    init_db()
    security.ensure_admin()
    backup_db()
    return True


@st.cache_resource(show_spinner=False)
def _pwa_version() -> str:
    """يولّد ملفات تطبيق الويب (الأيقونات والـ manifest) في مجلد static داخل المشروع فقط، مرة لكل تشغيل للخادم."""
    try:
        from tools import pwa_setup
        return pwa_setup.build_app_static()
    except Exception:                          # لا يمنع تشغيل النظام؛ فقط لن يظهر خيار التثبيت
        return ""


ensure_schema()                                 # كل تحميل: القاعدة تُرحَّل تلقائيًا (بعد نسخة احتياطية) إن كانت أقدم من الكود
_bootstrap(schema_version())                    # schema بلا شرطة سفلية: جزء من مفتاح التخزين المؤقت فعلًا
theme.inject_css()
if _v := _pwa_version():
    theme.pwa_head(_v)
auth.refresh_session()

user = auth.current_user()
if user and not user.get("must_change"):
    theme.header_controls()                     # الوضع الداكن/الفاتح والعربية/English: ثابتان أعلى كل صفحة
if not user:
    auth.login_screen()
    st.stop()
if user.get("must_change"):
    auth.forced_password_change()
    st.stop()

from views import (dashboard, purchases, inventory, warehouses, treasury, production, sales, expenses, waste,
                   menu_engineering, clients, data_import, account, admin_users, productivity,
                   reports_center, notifications, admin_controls, hub)
from views import backup as backup_view
from views.hub import Part
from utils import backup, nav

st.logo(str(theme.LOGO), size="large")
access = security.get_access(user["username"]) or {"admin": False, "all_modules": False, "modules": {}, "explicit": {},
                                                     "all_clients": False, "clients": set(), "active": False}


def perm(module):
    return security.module_access(access, module)


with st.sidebar:
    st.markdown(f"**{user['full_name']}**")
    st.caption("المدير العام" if auth.is_admin() else "شريك / فريق العمل")
    auth.sidebar_client_picker()
    theme.mode_picker()
    if st.button("تسجيل الخروج", use_container_width=True):
        auth.logout()
    if auth.is_admin():
        # نسخة احتياطية كاملة بضغطة واحدة من أي صفحة: تُجهَّز عند الضغط فقط (callable) وتُنزَّل لجهاز المدير مباشرة
        _me = user["username"]
        st.download_button("💾 نسخة احتياطية الآن", data=lambda: backup.build_backup(_me), file_name=backup.backup_filename(),
                           mime="application/zip", on_click="ignore", use_container_width=True, key="sb_backup",
                           help="ملف ZIP بقاعدة البيانات كاملة وصور الفواتير. الاستعادة من: لوحة الإدارة ← النسخ الاحتياطي والاستعادة")
    def _badge():
        """شارة الإشعارات: تُحدَّث تلقائيًا كل 20 ثانية وتُظهر تنبيهًا منبثقًا عند وصول إشعار جديد."""
        n = controls.unread_count(user["username"], auth.is_admin())
        seen = st.session_state.get("_notif_seen")
        if seen is not None and n > seen and hasattr(st, "toast"):
            st.toast(f"لديك {n - seen} إشعار جديد", icon="🔔")
        st.session_state["_notif_seen"] = n
        st.markdown(f"🔔 **{n}** إشعار غير مقروء" if n else "🔔 لا توجد إشعارات جديدة")
    _frag = getattr(st, "fragment", None)
    (_frag(run_every=20)(_badge) if _frag else _badge)()
    if config.IS_PROD is False:
        st.caption("بيئة تطوير")

def _hub_page(key, title, parts, subtitle=None):
    """صفحة موديول مدمج: أقسام مترابطة تحت عنصر واحد في القائمة (انظر views/hub.py)."""
    def page():
        hub.run(title, parts, perm, key, subtitle)
    page.__name__ = f"hub_{key}"
    return page


# القائمة: (القسم، العنوان، الأيقونة، المسار، الدالة، الأقسام الداخلية أو None، مفتاح الصلاحية للصفحة المفردة)
# الموديولات المدمجة: المخزون (+المخازن والتحويلات +الهدر)، المالية (الخزينة +المصروفات)، التحليل (التقارير +هندسة القائمة)،
# حسابي (الإشعارات +كلمة المرور)، ولوحة الإدارة (المستخدمون، الضوابط، الإنتاجية، الاستيراد، النسخ الاحتياطي).
INVENTORY_PARTS = [Part("stock", "📦 الأرصدة والدفعات والجرد", inventory.render, "inventory"),
                   Part("warehouses", "🏬 المخازن وأذون التحويل", warehouses.render, "warehouses"),
                   Part("waste", "🗑️ الهدر والتالف", waste.render, "waste")]
FINANCE_PARTS = [Part("treasury", "💰 الخزينة والبنك", treasury.render, "treasury"),
                 Part("expenses", "💸 المصروفات", expenses.render, "expenses")]
ANALYSIS_PARTS = [Part("reports", "🗂️ مركز التقارير", reports_center.render, "reports"),
                  Part("menu", "🎯 هندسة القائمة", menu_engineering.render, "menu")]
CATALOG = [
    ("العمليات اليومية", "لوحة التحكم", "📊", "dashboard", dashboard.render, None, "dashboard"),
    ("العمليات اليومية", "مبيعات الكاشير", "🛒", "sales", sales.render, None, "sales"),
    ("العمليات اليومية", "المشتريات والموردون", "🧾", "purchases", purchases.render, None, "purchases"),
    ("العمليات اليومية", "المخزون والمخازن والهدر", "📦", "inventory", None, INVENTORY_PARTS, None),
    ("العمليات اليومية", "التصنيع والوصفات", "🍳", "production", production.render, None, "production"),
    ("المالية", "الخزينة والمصروفات", "💰", "treasury", None, FINANCE_PARTS, None),
    ("التحليل والتقارير", "التقارير والتحليل", "🗂️", "reports", None, ANALYSIS_PARTS, None),
    ("الإعداد", "العملاء (المطاعم)", "🏪", "clients", clients.render, None, "clients"),
]
sections, module_of, pages = {}, {}, {}
for section, title, icon, path, fn, parts, key in CATALOG:
    if parts is not None:
        if not any(perm(p.module)[0] for p in parts):
            continue
        fn = _hub_page(path, title, parts)
    elif not perm(key)[0]:
        continue
    else:
        module_of[path] = key
    pages[path] = st.Page(fn, title=i18n.t(title), icon=icon, url_path=path, default=(path == "dashboard"))
    sections.setdefault(i18n.t(section), []).append(pages[path])
if not sections:
    st.warning("لا توجد وحدات متاحة لحسابك. تواصل مع المدير العام.")
ACCOUNT_PARTS = [Part("inbox", "🔔 الإشعارات وطلبات التعديل", notifications.render, None),
                 Part("password", "🔑 كلمة المرور", account.render, None)]
sections[i18n.t("حسابي")] = [st.Page(_hub_page("account", "حسابي والإشعارات", ACCOUNT_PARTS, f"المستخدم: {user['username']}"),
                                     title=i18n.t("حسابي والإشعارات"), icon="🔔", url_path="account",
                                     default="dashboard" not in module_of)]
# لوحة المدير العام: لا تُضاف لغيره، ولكل قسم منها حراسة داخلية في طبقة الخدمات
if auth.is_admin():
    ADMIN_PARTS = [Part("users", "🛡️ المستخدمون والصلاحيات", admin_users.render, None),
                   Part("controls", "⚖️ الضوابط المالية", admin_controls.render, None),
                   Part("backup", "💾 النسخ الاحتياطي والاستعادة", backup_view.render, None),
                   Part("import", "📥 استيراد البيانات", data_import.render, None),
                   Part("productivity", "📈 الإنتاجية والأمان", productivity.render, None)]
    pages["admin"] = st.Page(_hub_page("admin", "لوحة الإدارة", ADMIN_PARTS, "المدير العام فقط"),
                             title=i18n.t("لوحة الإدارة"), icon="🛡️", url_path="admin")
    sections[i18n.t("المدير العام")] = [pages["admin"]]
nav.register(pages)                             # روابط داخلية بين الشاشات (utils/nav.py) — صفحات هذا المستخدم فقط

current = st.navigation(sections)
mod = module_of.get(current.url_path)
if mod and not perm(mod)[1]:
    st.info("لديك صلاحية العرض فقط في هذه الوحدة. أي محاولة تعديل ستُرفض وتُسجَّل.")

try:
    current.run()
except security.PermissionDenied as e:      # أي رفض غير ملتقط داخل الصفحة يظهر كرسالة واضحة
    st.error(str(e))
except Exception:                           # st.stop/st.rerun ترث من BaseException فلا تُلتقط هنا
    # لا تُعرض تفاصيل الخطأ (مسارات/استعلامات/بيانات) للمستخدم في الإنتاج: تُسجَّل في سجل الخادم برقم مرجعي
    import logging
    import secrets as _secrets
    ref = _secrets.token_hex(4).upper()
    logging.getLogger("sanad").exception("Unhandled error ref=%s user=%s page=%s", ref, user.get("username"), current.url_path)
    st.error(f"حدث خطأ غير متوقع ولم تُحفظ العملية. أبلغ الدعم بالرقم المرجعي: {ref}")
    if not config.IS_PROD:
        raise
