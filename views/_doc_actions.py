"""إجراء موحّد لإلغاء المستندات المرحَّلة من الشاشات التشغيلية.

المدير العام: حذف/عكس مباشر. أي مستخدم آخر: «طلب إلغاء» بسبب مكتوب يصل للمدير العام (controls.create_edit_request)،
ويُنفَّذ العكس تلقائيًا عند اعتماده من صفحة الإشعارات. بهذا لا يستطيع كاشير مثلًا إلغاء مبيعات نقدية بعد تسجيلها بمفرده.
"""
import streamlit as st

from utils import auth, controls


def void_or_request(doc_type, doc_id, cid, user, delete_fn, label, key) -> None:
    if doc_id is None:
        return
    if auth.is_admin():
        if st.button(label, key=f"{key}_del"):
            try:
                delete_fn(int(doc_id), user, cid)
                st.rerun()
            except ValueError as e:
                st.error(str(e))
        return
    with st.popover("📝 طلب إلغاء من المدير العام", use_container_width=True):
        reason = st.text_input("سبب الإلغاء", key=f"{key}_why")
        if st.button("إرسال الطلب", key=f"{key}_req", type="primary"):
            try:
                controls.create_edit_request(cid, doc_type, int(doc_id), reason, "إلغاء المستند وعكس أثره", user)
                st.success("تم إرسال الطلب للمدير العام. ستصلك النتيجة في صفحة الإشعارات.")
            except ValueError as e:
                st.error(str(e))
