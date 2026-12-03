"""روابط داخلية بين الشاشات (بدون إعادة تحميل الصفحة، فتبقى الجلسة مفتوحة).

app.py يسجّل صفحات المستخدم الحالي في كل تشغيل؛ الرابط يظهر فقط إن كانت الصفحة متاحة لهذا المستخدم.
s = قسم داخل موديول مدمج (views/hub.py).
"""
import streamlit as st

_KEY = "_nav_pages"


def register(pages: dict) -> None:
    st.session_state[_KEY] = pages


def link(path: str, label: str, icon: str | None = None, s: str | None = None) -> bool:
    page = st.session_state.get(_KEY, {}).get(path)
    if page is None:
        return False
    st.page_link(page, label=label, icon=icon, query_params={"s": s} if s else None)
    return True
