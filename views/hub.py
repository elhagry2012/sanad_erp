"""موديول مدمج (Hub): يجمع عدة شاشات مترابطة تحت عنصر واحد في قائمة التنقل.

- يُعرض شريط أقسام (segmented control) أسفل رأس الصفحة، ويُنفَّذ القسم المختار فقط (لا تُحمَّل كل الأقسام
  في كل تحديث كما في st.tabs، فيبقى التنقل سريعًا على الجوال).
- كل قسم مربوط بمفتاح صلاحيته الأصلي: يظهر فقط لمن يملك «عرض» تلك الوحدة، وتنبيه «عرض فقط» يُحسب لكل قسم.
  الحماية الفعلية تبقى في طبقة الخدمات (require/guard) كما هي، فالدمج لا يغيّر أي صلاحية.
- القسم المختار يُحفظ في الرابط (?s=) فيمكن مشاركة رابط قسم بعينه أو الرجوع إليه بعد إعادة التحميل.
"""
from dataclasses import dataclass
from typing import Callable

import streamlit as st

from utils import theme, auth


@dataclass(frozen=True)
class Part:
    slug: str            # معرّف القسم في الرابط
    label: str           # الاسم الظاهر في شريط الأقسام
    render: Callable     # دالة عرض الشاشة الأصلية (بدون تعديل)
    module: str | None   # مفتاح الصلاحية (None = متاح لكل من يصل للموديول)


def run(title: str, parts: list[Part], perm: Callable[[str], tuple[bool, bool]], key: str, subtitle: str | None = None) -> None:
    visible = [p for p in parts if p.module is None or perm(p.module)[0]]
    if not visible:
        st.warning("لا توجد أقسام متاحة لحسابك في هذا الموديول.")
        return
    slugs = [p.slug for p in visible]
    state_key = f"hub_{key}"
    qs = st.query_params.get("s")
    fresh = state_key not in st.session_state        # دخول جديد للموديول (Streamlit يحذف حالة الشريط عند مغادرته)
    if qs in slugs and (fresh or qs != st.session_state.get(f"{state_key}_qs")):
        st.session_state[state_key] = qs              # رابط داخلي (?s=) يفتح القسم المطلوب مباشرة
    elif st.session_state.get(state_key) not in slugs:
        st.session_state[state_key] = slugs[0]
    by_slug = {p.slug: p for p in visible}

    theme.header(title, auth.client_name() if subtitle is None else subtitle)
    if len(visible) > 1:
        with st.container(key=f"sanad_hubbar_{key}"):
            st.segmented_control(" ", slugs, format_func=lambda s: by_slug[s].label, key=state_key,
                                 label_visibility="collapsed", required=True, width="stretch")
    current = by_slug[st.session_state[state_key]]
    if st.query_params.get("s") != current.slug:
        st.query_params["s"] = current.slug
    st.session_state[f"{state_key}_qs"] = current.slug
    if current.module and not perm(current.module)[1]:
        st.info("لديك صلاحية العرض فقط في هذا القسم. أي محاولة تعديل ستُرفض وتُسجَّل.")
    with theme.sub_page():               # رأس الشاشة الأصلية يتحول لعنوان قسم مدمج بدل تكرار الشعار
        current.render()
