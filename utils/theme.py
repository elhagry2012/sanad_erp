"""الهوية البصرية لسند للأعمال: ألوان الشعار، الوضع الفاتح/الداكن، الاتجاه (RTL/LTR)، التجاوب مع الجوال، والرسوم البيانية.

الوضع الداكن يُطبَّق لكل مستخدم على حدة (لا يغيّر إعداد الخادم لبقية المستخدمين): كل الألوان رموز (tokens) تُبنى منها
ورقة أنماط واحدة، والرسوم البيانية تأخذ لوحة ألوان مخصصة للخلفية الداكنة. الجداول (تُرسم على canvas) تُعكس ألوانها
بمرشح CSS حافظ للتدرج فتظهر داكنة بنفس التباين.
"""
import base64
import html
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import streamlit as st

from utils import i18n

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "assets" / "logo.png"

# ألوان الهوية: الفحمي الداكن والذهبي (Dark Charcoal & Gold). الأسماء القديمة (NAVY...) باقية للتوافق مع الشاشات.
CHARCOAL = "#0F1115"
CHARCOAL_2 = "#171A21"
CHARCOAL_3 = "#1F242E"
GOLD = "#D4AF37"
GOLD_LIGHT = "#F0C84B"
GREEN = "#0F9D75"
GREEN_DARK = "#016A4C"
SAND = "#F1ECE1"
RED = "#B3402F"
NAVY = CHARCOAL                       # توافق: كان لون النص على الأزرار الذهبية
CHART_COLORS = [CHARCOAL_3, GREEN, GOLD, GREEN_DARK, "#5B6B8C", "#E3CD94"]

PALETTES = {
    # الوضع الافتراضي: فحمي داكن متدرج + لمسات ذهبية، تباين عالٍ للنصوص (AA فأعلى على كل الأسطح)
    "dark": {"bg": CHARCOAL, "bg2": "#13161C", "surface": CHARCOAL_2, "surface2": CHARCOAL_3, "raised": "#283040",
             "border": "#2B313D", "edge": "#FFFFFF1A", "text": "#EDE9E0", "muted": "#ABA79C", "heading": "#F7F3EA",
             "accent": GOLD, "accent2": GOLD_LIGHT, "primary": GOLD, "primary_hover": GOLD_LIGHT, "on_primary": CHARCOAL,
             "danger": "#F26B5E", "positive": "#3DD68C", "info": "#5AA9F6", "sidebar": "#0D0F12", "sidebar2": CHARCOAL_2,
             "sidebar_text": "#EDE9E0", "header": "#0F1115E6", "grid": "#262C36",
             # ظل متعدد الطبقات: حافة علوية مضيئة + حافة سفلية داكنة (bevel) + ظل تلامس + ظل ارتفاع + ظل بعيد ناعم
             "shadow": "0 1px 0 #FFFFFF14 inset, 0 -1px 0 #00000099 inset, 0 1px 2px #000000A6, 0 8px 16px #00000073, 0 20px 40px #00000059",
             "shadow_hi": "0 1px 0 #FFFFFF24 inset, 0 -1px 0 #00000099 inset, 0 2px 4px #000000A6, 0 14px 26px #00000080, "
                          "0 30px 60px #00000066, 0 0 0 1px #D4AF3759",
             "chart": [GOLD_LIGHT, "#3DD68C", "#5AA9F6", "#2BB37F", "#A9B4C8", "#F0D78C", "#F26B5E", "#A78BFA"]},
    # الوضع الفاتح الاختياري: عاجي دافئ + ذهبي، بنفس الشريط الجانبي الفحمي
    "light": {"bg": "#F6F4EF", "bg2": "#FBFAF7", "surface": "#FFFFFF", "surface2": SAND, "raised": "#FFFFFF",
              "border": "#E3DAC6", "edge": "#FFFFFFCC", "text": "#1B1E24", "muted": "#5C6270", "heading": CHARCOAL,
              "accent": "#A8841C", "accent2": GOLD, "primary": GOLD, "primary_hover": GOLD_LIGHT, "on_primary": CHARCOAL,
              "danger": RED, "positive": "#0F7A55", "info": "#1D6FC2", "sidebar": CHARCOAL, "sidebar2": CHARCOAL_3,
              "sidebar_text": "#EDE9E0", "header": "#F6F4EFE6", "grid": "#ECE6D8",
              "shadow": "0 1px 0 #FFFFFF inset, 0 -1px 0 #1214170F inset, 0 1px 2px #1214171F, 0 8px 18px #1214171A, 0 18px 36px #12141712",
              "shadow_hi": "0 1px 0 #FFFFFF inset, 0 4px 10px #12141726, 0 18px 38px #12141724, 0 0 0 1px #D4AF3780",
              "chart": CHART_COLORS},
}
DEFAULT_APPEARANCE = "dark"


def _logo_b64() -> str:
    return base64.b64encode(LOGO.read_bytes()).decode()


# ============================================================ المظهر (فاتح / داكن)
def appearance() -> str:
    v = st.session_state.get("appearance")
    if v is None:
        try:
            v = st.query_params.get("theme", DEFAULT_APPEARANCE)
        except Exception:
            v = DEFAULT_APPEARANCE
    return v if v in PALETTES else DEFAULT_APPEARANCE


def is_dark() -> bool:
    return appearance() == "dark"


def set_appearance(v: str) -> None:
    v = v if v in PALETTES else DEFAULT_APPEARANCE
    st.session_state["appearance"] = v
    if v != DEFAULT_APPEARANCE:                 # يُحفظ في الرابط فقط عند اختيار غير الافتراضي
        st.query_params["theme"] = v
    else:
        st.query_params.pop("theme", None)


def P() -> dict:
    return PALETTES[appearance()]


# ============================================================ الجوال واللوحي
UI_MODES = {"auto": "تلقائي (حسب الجهاز)", "mobile": "📱 جوال / لوحي", "desktop": "🖥️ حاسوب"}
_MOBILE_UA = re.compile(r"Android|iPhone|iPad|iPod|Mobile|Tablet|Silk|Kindle|PlayBook|BlackBerry|Opera Mini|IEMobile", re.I)


def device_is_mobile() -> bool:
    """من User-Agent الطلب (هاتف أو لوحي). iPadOS الحديث يعرّف نفسه كجهاز Mac، فيُضبط يدويًا من القائمة الجانبية."""
    try:
        ua = st.context.headers.get("User-Agent", "") or ""
    except Exception:
        ua = ""
    return bool(_MOBILE_UA.search(ua))


def is_mobile() -> bool:
    """وضع العرض المختصر: تخطيط بطاقات بعناوين ظاهرة وأزرار كبيرة بدل الجداول الكثيفة."""
    mode = st.session_state.get("ui_mode")
    if mode is None:
        try:
            mode = st.query_params.get("ui", "auto")
        except Exception:
            mode = "auto"
    if mode == "mobile":
        return True
    if mode == "desktop":
        return False
    return device_is_mobile()


def mode_picker() -> None:
    """اختيار وضع العرض في القائمة الجانبية (يُحفظ في الرابط ليبقى بعد إعادة التحميل)."""
    qp = st.query_params.get("ui")
    if "ui_mode" not in st.session_state:
        st.session_state["ui_mode"] = qp if qp in UI_MODES else "auto"
    mode = st.selectbox("وضع العرض", list(UI_MODES), format_func=UI_MODES.get, key="ui_mode")
    if mode == "auto":
        st.query_params.pop("ui", None)
    else:
        st.query_params["ui"] = mode


_PWA_JS = """<script>
(function () {
  var d = document;
  d.documentElement.lang = "__LANG__";
  if (d.querySelector('link[rel="manifest"]')) return;
  var root = location.pathname.replace(/[^/]*$/, "");
  var base = root + "app/static/sanad-pwa/";
  function add(tag, attrs) { var e = d.createElement(tag); for (var k in attrs) e.setAttribute(k, attrs[k]); d.head.appendChild(e); }
  add("link", {rel: "manifest", href: base + "manifest.json?v=__V__"});
  add("link", {rel: "apple-touch-icon", href: base + "apple-touch-icon.png?v=__V__"});
  add("meta", {name: "theme-color", content: "#0F1115"});
  add("meta", {name: "mobile-web-app-capable", content: "yes"});
  add("meta", {name: "apple-mobile-web-app-capable", content: "yes"});
  add("meta", {name: "apple-mobile-web-app-status-bar-style", content: "black-translucent"});
  add("meta", {name: "apple-mobile-web-app-title", content: "Sanad"});
  add("meta", {name: "application-name", content: "Sanad"});
  var vp = d.querySelector('meta[name="viewport"]');
  if (vp && vp.content.indexOf("viewport-fit") < 0) vp.content += ", viewport-fit=cover";
})();
</script>"""


def pwa_head(version: str = "1") -> None:
    """يضيف وسوم تطبيق الويب القابل للتثبيت إلى <head> الصفحة (النص ثابت لا يحتوي بيانات مستخدم)."""
    js = _PWA_JS.replace("__V__", re.sub(r"[^0-9a-f]", "", str(version))[:16] or "1").replace("__LANG__", i18n.lang())
    with st.sidebar:
        st.html(js, unsafe_allow_javascript=True)


def grid(n: int, per_row_mobile: int = 2):
    """أعمدة متجاوبة: n عمود على الحاسوب، و per_row_mobile في كل صف على الجوال (لصفوف المؤشرات والأزرار)."""
    if not is_mobile() or n <= per_row_mobile:
        return list(st.columns(n))
    out = []
    while len(out) < n:
        out += list(st.columns(min(per_row_mobile, n - len(out))))
    return out


# ============================================================ أزرار الشريط العلوي (المظهر واللغة)
def _toggle_theme():
    set_appearance("light" if is_dark() else "dark")


def _toggle_lang():
    i18n.set_lang("ar" if i18n.is_en() else "en")


def header_controls() -> None:
    """زرّا تبديل ثابتان في الشريط العلوي لكل الصفحات (وفي شاشة الدخول): الوضع الداكن/الفاتح، والعربية/English."""
    with st.container(key="sanad_topbar", horizontal=True, gap="small", width="content"):
        st.button("☀️" if is_dark() else "🌙", key="tb_theme", on_click=_toggle_theme,
                  help="الوضع الفاتح" if is_dark() else "الوضع الداكن")
        st.button("ع" if i18n.is_en() else "EN", key="tb_lang", on_click=_toggle_lang,
                  help="العربية" if i18n.is_en() else "English")


# أغلفة حقول الإدخال (العنصر الذي يحمل خلفية الحقل). Streamlit 1.66 يبني الحقول بـ React Aria، والإصدارات الأقدم بـ BaseWeb.
FIELD_SHELLS = ", ".join([
    '[data-testid="stTextInputRootElement"]', '[data-testid="stNumberInputContainer"]', '[data-testid="stDateInputField"]',
    '[data-testid="stTimeInputField"]', '[data-testid="stTextAreaRootElement"]',
    '[data-testid="stSelectbox"] .react-aria-ComboBox > div', '[data-testid="stMultiSelect"] .react-aria-ComboBox > div',
    '[data-baseweb="input"] > div', '[data-baseweb="select"] > div', '[data-baseweb="textarea"]',
])


def _within(scope: str, sels: str, suffix: str = "") -> str:
    """يبني محددات CSS: كل غلاف داخل نطاق معيّن، مع لاحقة اختيارية (مثل « :is(input, span)»)."""
    return ", ".join(f"{scope} {x.strip()}{suffix}".strip() for x in sels.split(", "))


# ============================================================ ورقة الأنماط
def _css(p: dict, rtl: bool, dark: bool) -> str:
    start = "right" if rtl else "left"
    font = "'Cairo', 'Tahoma', sans-serif" if rtl else "'Inter', 'Cairo', 'Segoe UI', sans-serif"
    card_bg = f"linear-gradient(180deg, {p['surface2']} 0%, {p['surface']} 100%)"
    gold_btn = f"linear-gradient(180deg, {p['accent2'] if dark else GOLD_LIGHT} 0%, {GOLD} 55%, #B8921F 100%)"
    gold_btn_hi = f"linear-gradient(180deg, #F0D27A 0%, {GOLD_LIGHT} 55%, {GOLD} 100%)"
    css = f"""
    @import url('https://fonts.googleapis.com/css2?family=Cairo:wght@500;600;700;800;900&family=Inter:wght@500;600;700;800&display=swap');
    :root {{ color-scheme: {'dark' if dark else 'light'}; --sanad-shadow: {p['shadow']}; --sanad-shadow-hi: {p['shadow_hi']};
        --sanad-radius: 14px; --sanad-gold: {p['accent']}; }}
    html, body, [class*="css"], .stApp, button, input, textarea, select {{ font-family: {font} !important; }}
    .stApp {{ direction: {'rtl' if rtl else 'ltr'}; text-align: {start}; color: {p['text']}; font-weight: 500;
        background: radial-gradient(1100px 520px at {'85%' if rtl else '15%'} -8%, {GOLD}{'14' if dark else '1F'} 0%, transparent 60%),
                    linear-gradient(180deg, {p['bg2']} 0%, {p['bg']} 420px) fixed; background-color: {p['bg']}; }}
    header[data-testid="stHeader"] {{ background: {p['header']}; backdrop-filter: blur(10px);
        border-bottom: 1px solid {p['accent']}22; box-shadow: 0 6px 18px #000000{'55' if dark else '10'}; }}
    [data-testid="stDecoration"] {{ background: linear-gradient(90deg, transparent, {GOLD}, transparent) !important; height: 2px; }}
    .stApp p, .stApp li, .stApp label, .stApp span, .stMarkdown, [data-testid="stWidgetLabel"] * {{ color: {p['text']}; }}
    [data-testid="stWidgetLabel"] p {{ font-weight: 700; }}
    .stApp strong, .stApp b {{ font-weight: 800; }}
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{ color: {p['muted']} !important; font-weight: 500; }}
    h1, h2, h3, h4, h5 {{ color: {p['heading']} !important; font-weight: 800 !important; letter-spacing: {'0' if rtl else '-.01em'}; }}
    h2, h3 {{ text-shadow: 0 1px 0 #000{'6' if dark else '0'}; }}
    a {{ color: {p['accent2'] if dark else p['accent']}; }}

    /* ---------- sidebar: charcoal gradient panel with a thin gold edge ---------- */
    [data-testid="stSidebar"] {{ direction: {'rtl' if rtl else 'ltr'};
        background: linear-gradient(180deg, {p['sidebar2']} 0%, {p['sidebar']} 100%);
        border-inline-end: 1px solid {GOLD}33; box-shadow: 0 0 32px #00000066; }}
    [data-testid="stSidebar"] * {{ color: {p['sidebar_text']}; }}
    [data-testid="stSidebar"] :is(p, span, label, li, a, div, small, strong, b, em, h1, h2, h3, h4, h5, h6),
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *, [data-testid="stSidebar"] [data-testid="stWidgetLabel"] * {{
        color: {p['sidebar_text']} !important; }}
    [data-testid="stSidebar"] svg {{ fill: currentColor; color: {p['sidebar_text']} !important; }}
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"], [data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {{
        color: #B9B4A8 !important; }}
    [data-testid="stSidebar"] hr {{ border-color: {GOLD}40; }}
    [data-testid="stSidebarNav"] a {{ border-radius: 10px; opacity: 1 !important; transition: background .15s ease, box-shadow .15s ease; }}
    [data-testid="stSidebarNav"] a :is(span, p, div) {{ color: #F2EEE5 !important; font-weight: 600; }}
    [data-testid="stSidebarNav"] a:hover {{ background: #FFFFFF0F !important; box-shadow: 0 1px 0 #FFFFFF0D inset; }}
    [data-testid="stSidebarNav"] a[aria-current="page"] {{ background: linear-gradient(90deg, {GOLD}38, {GOLD}12) !important;
        box-shadow: 0 1px 0 #FFFFFF14 inset, 0 4px 12px #00000059; border-inline-start: 3px solid {GOLD}; }}
    [data-testid="stSidebarNav"] a[aria-current="page"] :is(span, p, div) {{ color: {GOLD_LIGHT} !important; font-weight: 800; }}
    [data-testid="stSidebarNav"] a:focus-visible {{ outline: 2px solid {GOLD}; outline-offset: 1px; }}
    [data-testid="stSidebar"] [data-testid="stNavSectionHeader"], [data-testid="stSidebar"] [data-testid="stNavSectionHeader"] *,
    [data-testid="stSidebarNav"] header, [data-testid="stSidebarNav"] header * {{
        color: {GOLD} !important; font-weight: 800; letter-spacing: .02em; }}
    {_within('[data-testid="stSidebar"]', FIELD_SHELLS)} {{
        background: {CHARCOAL_3} !important; border-color: #3A414D !important; box-shadow: 0 2px 6px #00000066 inset; }}
    {_within('[data-testid="stSidebar"]', FIELD_SHELLS, ' :is(input, textarea, span, div, svg, path, button)')} {{
        color: #EDE9E0 !important; -webkit-text-fill-color: #EDE9E0; background-color: transparent; }}
    [data-testid="stSidebar"] .stButton > button {{ background: {gold_btn}; color: {CHARCOAL} !important; border: 0; font-weight: 800; }}
    [data-testid="stSidebar"] .stButton > button * {{ color: {CHARCOAL} !important; }}
    [data-testid="stSidebar"] .stDownloadButton > button {{ background: {CHARCOAL_3}; border: 1px solid {GOLD}88; }}
    [data-testid="stSidebar"] .stDownloadButton > button * {{ color: {GOLD_LIGHT} !important; }}

    /* sidebar collapse (tablet/mobile, RTL): Streamlit shrinks the panel to 0 and slides it by its own width toward the
       left. In RTL the panel sits on the right, so its border/resize handle used to stay behind as a vertical line across
       the content. Collapsed = no border/shadow/handle, contents clipped, then fully hidden once the slide finishes. */
    [data-testid="stSidebar"] {{ transition: transform 300ms ease, min-width 300ms ease, max-width 300ms ease, visibility 0s linear 0s !important; }}
    [data-testid="stSidebar"][data-collapsed="true"] {{ border: 0 !important; box-shadow: none !important; overflow: hidden !important;
        visibility: hidden; pointer-events: none;
        transition: transform 300ms ease, min-width 300ms ease, max-width 300ms ease, visibility 0s linear 300ms !important;
        {'transform: none !important;' if rtl else ''} }}
    [data-testid="stSidebar"][data-collapsed="true"] [data-testid="stSidebarResizeHandle"] {{ display: none !important; }}
    {'[data-testid="stSidebarResizeHandle"], [data-testid="stSidebar"] > div:has(> [data-testid="stSidebarResizeHandle"]) { display: none !important; }' if rtl else ''}
    @media (pointer: coarse) {{
        [data-testid="stSidebarResizeHandle"], [data-testid="stSidebar"] > div:has(> [data-testid="stSidebarResizeHandle"]) {{ display: none !important; }} }}
    [data-testid="stMain"] {{ overflow-x: hidden; }}
    /* phones: the fixed theme/language toggles sat on top of the sidebar's close arrow (tap went to the toggle, the panel
       could not be closed). While the panel is open on a narrow screen the toggles step aside; they return once it closes. */
    @media (max-width: 760px) {{
        .stApp:has([data-testid="stSidebar"][data-collapsed="false"]) .st-key-sanad_topbar {{ opacity: 0; pointer-events: none; }} }}
    .st-key-sanad_topbar {{ transition: opacity .2s ease; }}

    /* ---------- 3D surfaces: layered gradient cards, soft shadows, light top edge, lift on hover ---------- */
    div[data-testid="stMetric"] {{ background: {card_bg}; border: 1px solid {p['border']}; border-top-color: {p['edge']};
        border-inline-start: 4px solid {GOLD}; padding: 14px 18px; border-radius: var(--sanad-radius); box-shadow: var(--sanad-shadow);
        transition: transform .18s ease, box-shadow .18s ease; }}
    /* numbers scale with the card width (container query units) so bold figures are never cut to "...20" */
    div[data-testid="stMetric"] {{ container-type: inline-size; }}
    div[data-testid="stMetricValue"] {{ color: {p['heading']}; font-weight: 800; font-variant-numeric: tabular-nums; letter-spacing: 0;
        font-size: clamp(1.05rem, 15cqi, 1.9rem) !important; }}
    div[data-testid="stMetricValue"] * {{ font-weight: 800 !important; overflow: visible !important; text-overflow: clip !important; }}
    div[data-testid="stMetricLabel"] {{ height: auto !important; min-height: 0 !important; overflow: visible !important; max-width: 100%; }}
    div[data-testid="stMetricLabel"] * {{ color: {p['muted']} !important; font-weight: 700 !important; white-space: normal !important;
        overflow: visible !important; text-overflow: clip !important; line-height: 1.35; }}
    [data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]), [data-testid="stForm"] {{
        background: {card_bg}; border: 1px solid {p['border']} !important; border-top-color: {p['edge']} !important;
        border-radius: var(--sanad-radius) !important; box-shadow: var(--sanad-shadow); transition: transform .18s ease, box-shadow .18s ease; }}
    [data-testid="stExpander"] details {{ background: {card_bg}; border: 1px solid {p['border']} !important; border-radius: var(--sanad-radius) !important;
        box-shadow: var(--sanad-shadow); }}
    [data-testid="stExpander"] summary {{ font-weight: 700; }}
    [data-testid="stDataFrame"], [data-testid="stDataEditor"] {{ border: 1px solid {p['border']}; border-radius: 12px; box-shadow: var(--sanad-shadow);
        overflow: hidden; }}
    [data-testid="stPlotlyChart"] {{ background: {card_bg}; border: 1px solid {p['border']}; border-radius: var(--sanad-radius); padding: 6px;
        box-shadow: var(--sanad-shadow); }}
    [data-testid="stAlert"] {{ border-radius: 12px; box-shadow: var(--sanad-shadow); font-weight: 600; }}
    [data-testid="stFileUploaderDropzone"] {{ border-radius: 12px; border: 1.5px dashed {GOLD}88 !important; }}
    @media (hover: hover) {{
        div[data-testid="stMetric"]:hover, [data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]):hover {{
            transform: translateY(-3px); box-shadow: var(--sanad-shadow-hi); }}
    }}

    /* ---------- buttons: raised gold (primary) and raised charcoal with gold edge (secondary) ---------- */
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
        background: {gold_btn}; color: {CHARCOAL}; border: 0; border-radius: 10px; font-weight: 800; letter-spacing: .01em;
        box-shadow: 0 1px 0 #FFFFFF73 inset, 0 -2px 0 #0000002E inset, 0 3px 0 #8A6A12, 0 6px 14px #00000059;
        transition: transform .12s ease, box-shadow .12s ease, filter .12s ease; }}
    .stButton > button *, .stDownloadButton > button *, .stFormSubmitButton > button * {{ color: {CHARCOAL} !important; font-weight: 800; }}
    .stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {{ background: {gold_btn_hi}; color: {CHARCOAL};
        transform: translateY(-1px); box-shadow: 0 1px 0 #FFFFFF8C inset, 0 -2px 0 #0000002E inset, 0 4px 0 #8A6A12, 0 10px 20px #00000066; }}
    .stButton > button:active, .stDownloadButton > button:active, .stFormSubmitButton > button:active {{
        transform: translateY(2px); box-shadow: 0 1px 0 #FFFFFF40 inset, 0 1px 0 #8A6A12, 0 2px 6px #00000059; }}
    /* form submit buttons stay gold (the main action of a form); plain secondary buttons are raised charcoal */
    :is(.stButton, .stDownloadButton) > button[kind="secondary"], [data-testid="stBaseButton-secondary"] {{
        background: linear-gradient(180deg, {p['raised']} 0%, {p['surface2']} 100%) !important; border: 1px solid {GOLD}66 !important;
        box-shadow: 0 1px 0 {p['edge']} inset, 0 2px 0 #000000{'66' if dark else '1F'}, 0 6px 14px #000000{'4D' if dark else '14'}; }}
    :is(.stButton, .stDownloadButton) > button[kind="secondary"] *, :is(.stButton, .stDownloadButton) > button[data-testid="stBaseButton-secondary"] * {{
        color: {p['accent2'] if dark else p['heading']} !important; }}
    :is(.stButton, .stDownloadButton) > button[kind="secondary"]:hover, [data-testid="stBaseButton-secondary"]:hover {{
        border-color: {GOLD} !important; background: linear-gradient(180deg, {p['raised']} 0%, {p['surface2']} 100%) !important; }}
    .stButton > button:disabled, .stDownloadButton > button:disabled, .stFormSubmitButton > button:disabled {{
        filter: grayscale(.7) brightness(.8); transform: none; box-shadow: none; opacity: .6; }}
    .stButton > button:focus-visible, .stDownloadButton > button:focus-visible, .stFormSubmitButton > button:focus-visible {{
        outline: 3px solid {GOLD_LIGHT}; outline-offset: 2px; }}

    /* ---------- page header ---------- */
    .sanad-header {{ display: flex; align-items: center; gap: 18px; padding: 12px 16px; margin-bottom: 16px; border-radius: 16px;
        background: {card_bg}; border: 1px solid {p['border']}; border-top-color: {p['edge']}; box-shadow: var(--sanad-shadow);
        position: relative; overflow: hidden; }}
    .sanad-header::after {{ content: ""; position: absolute; inset-inline: 0; bottom: 0; height: 3px;
        background: linear-gradient(90deg, transparent, {GOLD}, {GOLD_LIGHT}, {GOLD}, transparent); }}
    .sanad-header img {{ height: 56px; filter: drop-shadow(0 4px 8px #00000066) {'brightness(1.08)' if dark else ''}; }}
    .sanad-header .t {{ font-size: 1.5rem; font-weight: 800; color: {p['heading']}; line-height: 1.25; }}
    .sanad-header .s {{ color: {p['accent2'] if dark else p['accent']}; font-size: .95rem; font-weight: 700; }}
    .sanad-subhead {{ display: flex; align-items: baseline; gap: 10px; margin: .35rem 0 .6rem; padding-inline-start: 12px;
        border-inline-start: 4px solid {GOLD}; }}
    .sanad-subhead .t {{ font-size: 1.2rem; font-weight: 800; color: {p['heading']}; }}
    .sanad-subhead .s {{ font-size: .85rem; font-weight: 600; color: {p['muted']}; }}
    .alert-up {{ color: {p['danger']}; font-weight: 800; }}
    .alert-down {{ color: {p['positive']}; font-weight: 800; }}
    .sanad-card-title {{ font-weight: 800; color: {p['heading']}; margin-bottom: .25rem; }}

    /* ---------- tabs and the merged-module section bar: recessed track, raised active item ---------- */
    [data-baseweb="tab-list"] {{ overflow-x: auto; scrollbar-width: thin; flex-wrap: nowrap; gap: 4px; padding: 4px; border-radius: 12px;
        background: {p['bg']}; box-shadow: 0 2px 6px #000000{'73' if dark else '14'} inset; }}
    [data-baseweb="tab"] {{ white-space: nowrap; border-radius: 9px; padding: 0 14px !important; }}
    [data-baseweb="tab"] p {{ font-weight: 700; }}
    [data-baseweb="tab"][aria-selected="true"] {{ background: {card_bg}; box-shadow: 0 1px 0 {p['edge']} inset, 0 3px 10px #000000{'66' if dark else '1A'}; }}
    [data-baseweb="tab"][aria-selected="true"] p {{ color: {p['accent2'] if dark else p['heading']} !important; font-weight: 800; }}
    [data-baseweb="tab-highlight"] {{ background: {GOLD} !important; height: 3px !important; border-radius: 3px; }}
    [data-baseweb="tab-border"] {{ display: none; }}
    [class*="st-key-sanad_hubbar_"] {{ padding: 5px; border-radius: 14px; background: {p['bg']}; margin-bottom: .4rem;
        box-shadow: 0 2px 8px #000000{'80' if dark else '17'} inset, 0 1px 0 {p['edge']}; }}
    [class*="st-key-sanad_hubbar_"] [data-testid="stButtonGroup"] {{ gap: 4px; }}
    [class*="st-key-sanad_hubbar_"] button {{ border: 0 !important; border-radius: 10px !important; background: transparent !important;
        min-height: 42px; box-shadow: none !important; }}
    [class*="st-key-sanad_hubbar_"] button * {{ color: {p['muted']} !important; font-weight: 700 !important; }}
    [class*="st-key-sanad_hubbar_"] button:hover * {{ color: {p['heading']} !important; }}
    [class*="st-key-sanad_hubbar_"] button[data-testid$="Active"], [class*="st-key-sanad_hubbar_"] button[aria-checked="true"] {{
        background: {gold_btn} !important; box-shadow: 0 1px 0 #FFFFFF73 inset, 0 3px 0 #8A6A12, 0 6px 14px #00000059 !important; }}
    [class*="st-key-sanad_hubbar_"] button[data-testid$="Active"] *, [class*="st-key-sanad_hubbar_"] button[aria-checked="true"] * {{
        color: {CHARCOAL} !important; font-weight: 800 !important; }}

    /* ---------- interactive KPI cards: the whole raised card is a button that opens its drill-down dialog ---------- */
    [class*="st-key-kpi_"] {{ position: relative; border-radius: 18px; }}
    [class*="st-key-kpi_"] [data-testid="stMetric"] {{ position: relative; min-height: 112px; padding: 16px 18px 14px;
        border-radius: 18px; border: 1px solid {p['border']}; border-top-color: {p['edge']};
        background: linear-gradient(155deg, {p['raised']} 0%, {p['surface']} 48%, {p['bg2']} 100%);
        box-shadow: var(--sanad-shadow); transition: transform .2s cubic-bezier(.2,.8,.2,1), box-shadow .2s ease; }}
    [class*="st-key-kpi_"] [data-testid="stMetric"]::before {{ content: ""; position: absolute; inset-inline: 14px; top: 0; height: 3px;
        border-radius: 0 0 4px 4px; background: linear-gradient(90deg, transparent, var(--tone), transparent); opacity: .95; }}
    [class*="st-key-kpi_"] [data-testid="stMetric"]::after {{ content: "🔍"; position: absolute; top: 10px; inset-inline-end: 12px;
        font-size: .85rem; opacity: .45; transition: opacity .2s ease; }}
    [class*="st-key-kpi_"] [data-testid="stElementContainer"]:has(.stButton) {{ position: absolute !important; inset: 0; z-index: 3; margin: 0 !important; }}
    [class*="st-key-kpi_"] .stButton, [class*="st-key-kpi_"] .stButton > button {{ width: 100% !important; height: 100% !important; }}
    [class*="st-key-kpi_"] .stButton > button {{ opacity: 0 !important; cursor: pointer; min-height: 100% !important; }}
    [class*="st-key-kpi_"]:hover [data-testid="stMetric"] {{ transform: translateY(-5px); box-shadow: var(--sanad-shadow-hi), 0 0 28px -6px var(--tone); }}
    [class*="st-key-kpi_"]:hover [data-testid="stMetric"]::after {{ opacity: 1; }}
    [class*="st-key-kpi_"]:active [data-testid="stMetric"] {{ transform: translateY(1px) scale(.99); box-shadow: var(--sanad-shadow); }}
    [class*="st-key-kpi_"]:has(button:focus-visible) [data-testid="stMetric"] {{ outline: 3px solid {GOLD_LIGHT}; outline-offset: 2px; }}
    [class*="st-key-kpi_"] div[data-testid="stMetric"] {{ border-inline-start: 4px solid var(--tone); }}
    [class*="st-key-kpi_gold_"] {{ --tone: {GOLD}; }}
    [class*="st-key-kpi_up_"] {{ --tone: {p['positive']}; }}
    [class*="st-key-kpi_down_"] {{ --tone: {p['danger']}; }}
    [class*="st-key-kpi_info_"] {{ --tone: {p['info']}; }}

    /* ---------- drill-down dialog: raised charcoal panel with a gold top edge ---------- */
    div[role="dialog"]:has([data-testid="stDialogContent"]), [data-testid="stDialog"] div[role="dialog"] {{
        background: linear-gradient(180deg, {p['surface2']} 0%, {p['surface']} 100%) !important; border: 1px solid {p['border']} !important;
        border-top: 3px solid {GOLD} !important; border-radius: 18px !important; box-shadow: 0 30px 80px #000000B3 !important; }}
    [data-testid="stDialog"] h2, div[role="dialog"] h2 {{ color: {GOLD_LIGHT if dark else p['heading']} !important; }}

    /* ---------- no-cost items bar: amber glass panel with chips and direct links ---------- */
    .st-key-sanad_costbar {{ padding: 12px 16px; border-radius: 16px; border: 1px solid {GOLD_LIGHT}55; border-inline-start: 5px solid {GOLD_LIGHT};
        background: linear-gradient(135deg, {GOLD_LIGHT}{'1F' if dark else '26'}, {p['surface']} 70%); box-shadow: var(--sanad-shadow); }}
    .sanad-chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 2px 0 4px; }}
    .sanad-chip {{ display: inline-block; padding: 3px 11px; border-radius: 999px; font-weight: 800; font-size: .85rem;
        background: {GOLD_LIGHT}{'24' if dark else '33'}; border: 1px solid {GOLD_LIGHT}66; color: {p['heading']};
        box-shadow: 0 1px 0 {p['edge']} inset, 0 2px 4px #00000040; }}
    .sanad-chip.more {{ background: {p['surface2']}; }}
    [data-testid="stPageLink"] a {{ border-radius: 10px; padding: 6px 12px; border: 1px solid {GOLD}66;
        background: linear-gradient(180deg, {p['raised']}, {p['surface2']}); box-shadow: 0 1px 0 {p['edge']} inset, 0 3px 8px #00000052;
        transition: transform .12s ease; }}
    [data-testid="stPageLink"] a:hover {{ transform: translateY(-1px); border-color: {GOLD}; }}
    [data-testid="stPageLink"] a * {{ color: {GOLD_LIGHT if dark else p['heading']} !important; font-weight: 800; }}
    @media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; animation: none !important; }} }}

    /* top bar: theme + language toggles, fixed in the app header on every page */
    .st-key-sanad_topbar {{ position: fixed; top: .55rem; left: 50%; transform: translateX(-50%); z-index: 1000001; width: auto !important; }}
    .st-key-sanad_topbar .stButton > button {{ min-height: 34px !important; min-width: 44px; padding: .15rem .7rem !important; border-radius: 999px;
        background: linear-gradient(180deg, {p['raised']}, {p['surface2']}) !important; color: {p['heading']}; border: 1px solid {GOLD}66 !important;
        font-weight: 800; box-shadow: 0 1px 0 {p['edge']} inset, 0 3px 8px #00000059 !important; }}
    .st-key-sanad_topbar .stButton > button * {{ color: {p['accent2'] if dark else p['heading']} !important; }}
    .st-key-sanad_topbar .stButton > button:hover {{ border-color: {GOLD} !important; }}

    /* responsive layout */
    .block-container {{ max-width: 100%; }}
    [data-testid="stDataFrame"], [data-testid="stDataEditor"] {{ max-width: 100%; overflow-x: auto; }}
    @media (max-width: 1024px) {{
        [data-testid="stHorizontalBlock"]:not(.st-key-pi_lines [data-testid="stHorizontalBlock"]) {{ flex-wrap: wrap; row-gap: .5rem; }}
        [data-testid="stHorizontalBlock"]:not(.st-key-pi_lines [data-testid="stHorizontalBlock"]) > [data-testid="stColumn"] {{
            min-width: calc(50% - 1rem) !important; flex: 1 1 calc(50% - 1rem) !important; }}
        .block-container {{ padding: 1.25rem 1rem 5rem; }}
    }}
    @media (max-width: 640px) {{
        [data-testid="stHorizontalBlock"]:not(.st-key-pi_lines [data-testid="stHorizontalBlock"]) > [data-testid="stColumn"] {{
            min-width: 100% !important; flex: 1 1 100% !important; }}
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) > [data-testid="stColumn"],
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > div [data-testid="stButton"]:only-child) > [data-testid="stColumn"] {{
            min-width: calc(50% - .5rem) !important; flex: 1 1 calc(50% - .5rem) !important; }}
        .block-container {{ padding: .75rem .65rem 6rem; }}
        .sanad-header {{ gap: 10px; padding: 8px 10px; margin-bottom: 10px; }}
        .sanad-header img {{ height: 38px; }}
        .sanad-header .t {{ font-size: 1.12rem; }}
        .sanad-header .s {{ font-size: .8rem; }}
        h1 {{ font-size: 1.45rem; }} h2 {{ font-size: 1.25rem; }} h3 {{ font-size: 1.1rem; }}
        div[data-testid="stMetric"] {{ padding: 8px 10px; }}
        div[data-testid="stMetricLabel"] p {{ font-size: .8rem; white-space: normal; }}
        .st-key-sanad_topbar {{ top: .6rem; }}
    }}
    @media (pointer: coarse) {{
        .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button,
        [data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-primary"] {{ min-height: 46px; padding: .55rem 1rem; }}
        input, textarea, [data-baseweb="select"] > div, [data-baseweb="input"] > div {{ min-height: 46px; font-size: 16px !important; }}
        [data-testid="stNumberInput"] button {{ min-width: 44px; min-height: 46px; }}
        [data-baseweb="tab"] {{ min-height: 48px; padding: 0 14px; font-size: 1rem; }}
        [data-testid="stCheckbox"] label, [data-testid="stRadio"] label {{ min-height: 40px; display: flex; align-items: center; padding: 4px 0; }}
        [data-testid="stExpander"] summary {{ min-height: 48px; }}
        [data-testid="stSidebarNav"] a {{ min-height: 46px; display: flex; align-items: center; }}
        [class*="st-key-sanad_hubbar_"] button {{ min-height: 48px; }}
        .st-key-sanad_topbar .stButton > button {{ min-height: 40px !important; min-width: 48px; }}
        div[data-testid="stMetric"]:hover, [data-testid="stVerticalBlockBorderWrapper"]:hover {{ transform: none !important; }}
    }}
    @media (display-mode: standalone) {{
        .stApp {{ padding-bottom: env(safe-area-inset-bottom); }}
        header[data-testid="stHeader"] {{ padding-top: env(safe-area-inset-top); }}
    }}
    """
    if dark:
        css += f"""
    /* dark mode: form fields (React Aria shells in Streamlit 1.66, BaseWeb fallback), dropdown lists, calendar, tags */
    {FIELD_SHELLS} {{ background: {p['bg']} !important; border-color: {p['border']} !important; box-shadow: 0 2px 5px #00000080 inset; }}
    {_within('', FIELD_SHELLS, ' :is(input, textarea, span, div)')} {{
        color: {p['text']} !important; -webkit-text-fill-color: {p['text']}; background-color: transparent !important; font-weight: 600; }}
    {_within('', FIELD_SHELLS, ' :is(svg, button)')} {{ color: {p['muted']} !important; }}
    {_within('', FIELD_SHELLS, ':focus-within')} {{ border-color: {GOLD} !important; box-shadow: 0 0 0 2px {GOLD}40, 0 2px 5px #00000080 inset !important; }}
    input::placeholder, textarea::placeholder {{ color: {p['muted']} !important; -webkit-text-fill-color: {p['muted']}; opacity: 1; }}
    [data-testid="stNumberInputStepDown"], [data-testid="stNumberInputStepUp"], [data-testid="stNumberInput"] button {{
        background: {p['surface2']} !important; color: {p['text']} !important; border-color: {p['border']} !important; box-shadow: none !important; }}
    [data-testid="stNumberInput"] button * {{ color: {p['text']} !important; }}
    [data-testid="stMultiSelectTagsContainer"] [role="group"], [data-baseweb="tag"] {{ background: {p['raised']} !important; color: {p['text']} !important; }}
    .react-aria-Popover, [role="listbox"], [role="dialog"]:has([role="grid"]),
    [data-baseweb="popover"] ul, [data-baseweb="popover"] [role="listbox"], [data-baseweb="menu"], [data-baseweb="calendar"] {{
        background: {p['surface']} !important; color: {p['text']} !important; border: 1px solid {p['border']} !important;
        box-shadow: 0 16px 40px #000000A6 !important; }}
    .react-aria-Popover *, [role="listbox"] *, [role="dialog"]:has([role="grid"]) *, [data-baseweb="popover"] li, [data-baseweb="calendar"] * {{
        color: {p['text']} !important; }}
    [role="option"]:hover, [role="option"][data-focused], [role="option"][data-hovered], [role="option"][aria-selected="true"],
    [data-baseweb="popover"] li:hover, [data-baseweb="popover"] li[aria-selected="true"] {{ background: {p['surface2']} !important; }}
    [role="grid"] [aria-selected="true"], [role="grid"] [data-selected] {{ background: {GOLD} !important; color: {CHARCOAL} !important; }}
    [data-testid="stPopoverBody"], [data-testid="stPopover"] [role="dialog"] {{ background: {p['surface']} !important; border: 1px solid {p['border']} !important; }}
    [data-testid="stExpander"] summary:hover * {{ color: {GOLD_LIGHT} !important; }}
    [data-testid="stFileUploaderDropzone"] {{ background: {p['bg']} !important; }}
    [data-testid="stAlert"] {{ border: 1px solid {p['border']}; }}
    [data-testid="stAlert"] * {{ color: {p['text']} !important; }}
    [data-testid="stTooltipContent"], [data-baseweb="tooltip"] * {{ background: {p['surface2']} !important; color: {p['text']} !important; }}
    hr {{ border-color: {p['border']} !important; }}
    code {{ background: {p['surface2']} !important; color: {GOLD_LIGHT} !important; }}
    /* data grids are drawn on canvas with the server (light) theme: invert lightness, keep hues -> crisp charcoal tables */
    [data-testid="stDataFrame"] canvas, [data-testid="stDataEditor"] canvas,
    [data-testid="stDataFrameResizable"] canvas {{ filter: invert(.93) hue-rotate(180deg) contrast(1.08); }}
    [data-testid="stTable"] table, [data-testid="stTable"] th, [data-testid="stTable"] td {{ color: {p['text']} !important; border-color: {p['border']} !important; }}
    [data-testid="stTable"] th {{ background: {p['surface2']} !important; color: {GOLD_LIGHT} !important; font-weight: 800; }}
    """
    css += _contrast_css(p, rtl, dark, font)
    return css


# ألوان رسائل التنبيه: (لون الحالة، نص الوضع الداكن). النص في الداكن أبيض ناصع أو ذهبي فاتح؛ في الفاتح فحمي.
ALERT_TONES = {"Warning": ("#F0C84B", "#FFF3C4"), "Info": ("#5AA9F6", "#FFFFFF"), "Success": ("#3DD68C", "#FFFFFF"),
               "Error": ("#F26B5E", "#FFFFFF")}


def _contrast_css(p: dict, rtl: bool, dark: bool, font: str) -> str:
    """طبقة تباين عالٍ موحّدة (آخر ورقة الأنماط فتعلو على ما قبلها) للرسائل والحقول والنصوص، في الوضعين.

    - الرسائل: Streamlit يلوّن st.warning/info/... بخلفية شفافة من ألوان الوضع الفاتح (أصفر 10%)، فتظهر كريمية باهتة
      ونصها رمادي. هنا خلفية معتمة متدرجة من لون الحالة فوق سطح فحمي، ونص ناصع عريض، وحافة جانبية بلون الحالة.
    - النصوص: حاوية Markdown في Streamlit تفرض خط "Source Sans" (رفيع مع العربية)؛ نفرض خط الهوية العريض.
    - الحقول: خلفية وحدود واضحة، نص مدخل عريض، وplaceholder مقروء (تباين ≥ 7:1 في الداكن).
    """
    surface = p["surface2"] if dark else "#FFFFFF"
    css = f"""
    /* ===== high-contrast layer ===== */
    [data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] :is(p, li, strong, b, em, a, td, th, h1, h2, h3, h4, h5, h6, small,
        span:not([data-testid="stIconMaterial"]):not([class*="material"])), [data-testid="stCaptionContainer"] p,
        [data-testid="stWidgetLabel"] p, [data-testid="stMetricLabel"] p {{ font-family: {font} !important; }}
    [data-testid="stAlert"] [data-testid="stAlertContainer"] {{ border-radius: 14px !important; padding: .85rem 1.1rem !important;
        box-shadow: 0 1px 0 {p['edge']} inset, 0 -1px 0 #000000{'80' if dark else '14'} inset, 0 6px 16px #000000{'66' if dark else '1A'}; }}
    [data-testid="stAlert"] :is(p, li, span, strong, a) {{ font-weight: 700 !important; font-size: 1rem; line-height: 1.6; }}
    """
    for kind, (tone, text_dark) in ALERT_TONES.items():
        txt = text_dark if dark else CHARCOAL
        css += f"""
    [data-testid="stAlert"] [data-testid="stAlertContainer"]:has([data-testid="stAlertContent{kind}"]) {{
        background: linear-gradient(135deg, {tone}{'33' if dark else '29'} 0%, {tone}{'14' if dark else '0F'} 100%), {surface} !important;
        border: 1px solid {tone}{'80' if dark else '99'} !important; border-inline-start: 5px solid {tone} !important; color: {txt} !important; }}
    [data-testid="stAlertContent{kind}"], [data-testid="stAlertContent{kind}"] * {{ color: {txt} !important; -webkit-text-fill-color: {txt}; }}
    [data-testid="stAlertContent{kind}"] :is(svg, [data-testid="stIconMaterial"], [data-testid="stIconEmoji"]) {{
        color: {tone if dark else CHARCOAL} !important; -webkit-text-fill-color: {tone if dark else CHARCOAL}; }}"""
    ph = "#CFCABF" if dark else "#4A505C"
    field_bg = p["bg"] if dark else "#FFFFFF"
    field_border = "#3A4252" if dark else "#BFB49A"
    field_text = "#FFFFFF" if dark else CHARCOAL
    css += f"""
    {FIELD_SHELLS} {{ background: {field_bg} !important; border: 1px solid {field_border} !important; border-radius: 10px !important;
        box-shadow: 0 2px 5px #000000{'8C' if dark else '14'} inset, 0 1px 0 {p['edge']} !important; }}
    {_within('', FIELD_SHELLS, ' :is(input, textarea)')} {{ color: {field_text} !important; -webkit-text-fill-color: {field_text} !important;
        font-weight: 700 !important; font-size: 1rem; caret-color: {GOLD}; }}
    {_within('', FIELD_SHELLS, ' :is(span, div)')} {{ color: {field_text} !important; font-weight: 700; }}
    {_within('', FIELD_SHELLS, ':focus-within')} {{ border-color: {GOLD} !important;
        box-shadow: 0 0 0 3px {GOLD}55, 0 2px 5px #000000{'8C' if dark else '14'} inset !important; }}
    input::placeholder, textarea::placeholder, [data-testid="stSelectboxVirtualDropdown"] [aria-disabled="true"] {{
        color: {ph} !important; -webkit-text-fill-color: {ph} !important; opacity: 1 !important; font-weight: 600 !important; }}
    {_within('', FIELD_SHELLS, ' :is(svg, button)')} {{ color: {GOLD_LIGHT if dark else CHARCOAL} !important; }}
    [data-testid="stWidgetLabel"] p {{ color: {'#F7F3EA' if dark else CHARCOAL} !important; font-weight: 700 !important; }}
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{ color: {'#C9C4B8' if dark else '#4A505C'} !important; font-weight: 600 !important; }}
    [data-testid="stCaptionContainer"] {{ opacity: 1 !important; }}            /* Streamlit يبهت التوضيحات بشفافية 60% */
    /* multiselect chips: visible gold-tinted pill with bright bold text (field rules above make inner spans transparent) */
    [data-testid="stMultiSelect"] [data-testid="stMultiSelectTagsContainer"] [role="group"] {{
        background: {GOLD}{'66' if dark else '40'} !important; border: 1px solid {GOLD} !important; border-radius: 8px !important;
        padding: 1px 8px !important; box-shadow: 0 1px 0 {p['edge']} inset; }}
    [data-testid="stMultiSelect"] [data-testid="stMultiSelectTagsContainer"] [role="group"] * {{
        color: {field_text} !important; -webkit-text-fill-color: {field_text} !important; font-weight: 800 !important; }}
    /* toasts: charcoal raised card with gold edge instead of Streamlit's white box */
    [data-testid="stToast"] {{ background: linear-gradient(180deg, {p['raised'] if dark else '#FFFFFF'}, {p['surface2'] if dark else SAND}) !important;
        border: 1px solid {GOLD}80 !important; border-inline-start: 5px solid {GOLD} !important; border-radius: 14px !important;
        box-shadow: 0 1px 0 {p['edge']} inset, 0 14px 34px #000000{'99' if dark else '33'} !important; }}
    [data-testid="stToast"] :is(p, span, div) {{ color: {field_text} !important; font-weight: 700 !important; }}
    [data-testid="stToast"] button, [data-testid="stToast"] button * {{ color: {GOLD_LIGHT if dark else CHARCOAL} !important; opacity: 1; }}
    /* «Press Enter to submit» hint: kept, but moved to the empty side of the field so it never covers the typed text */
    [data-testid="InputInstructions"] {{ {'left: .6rem; right: auto;' if rtl else ''} color: {ph} !important; font-weight: 600; opacity: .9; }}
    [data-testid="InputInstructions"] * {{ color: {ph} !important; }}
    """
    if not dark:   # الوضع الفاتح: القوائم المنسدلة والتقويم بخلفية بيضاء ونص فحمي واضح
        css += f"""
    .react-aria-Popover, [role="listbox"], [data-baseweb="popover"] ul, [data-baseweb="menu"] {{ background: #FFFFFF !important;
        border: 1px solid {field_border} !important; box-shadow: 0 16px 40px #12141733 !important; }}
    .react-aria-Popover *, [role="listbox"] *, [data-baseweb="popover"] li {{ color: {CHARCOAL} !important; font-weight: 600; }}
    [role="option"]:hover, [role="option"][data-focused], [role="option"][aria-selected="true"] {{ background: {GOLD}2E !important; }}"""
    return css


def inject_css() -> None:
    p, rtl, dark = P(), not i18n.is_en(), is_dark()
    st.markdown(f"<style>{_css(p, rtl, dark)}</style>", unsafe_allow_html=True)
    if not is_mobile():
        # أسطر فاتورة الشراء على الحاسوب: أعمدة ثابتة وتمرير أفقي على الشاشات الضيقة بدل الالتفاف
        st.markdown("""<style>
        .st-key-pi_lines { overflow-x: auto; }
        .st-key-pi_lines [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; min-width: 880px; }
        .st-key-pi_lines [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: 0 !important; }
        </style>""", unsafe_allow_html=True)
    else:
        # وضع الجوال على شاشة واسعة (لوحي أفقي): التفاف الأعمدة وأهداف لمس كبيرة
        st.markdown("""<style>
        [data-testid="stHorizontalBlock"] { flex-wrap: wrap; row-gap: .5rem; }
        [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { min-width: calc(50% - 1rem) !important; flex: 1 1 calc(50% - 1rem) !important; }
        .stButton > button, .stDownloadButton > button { min-height: 46px; }
        input, [data-baseweb="select"] > div { min-height: 46px; font-size: 16px !important; }
        </style>""", unsafe_allow_html=True)


def login_css() -> None:
    """شاشة الدخول في شاشة واحدة بلا تمرير: شعار صغير، بطاقة مضغوطة في المنتصف، ومسافات رأسية محكمة."""
    p = P()
    st.markdown(f"""<style>
    [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] {{ display: none; }}
    .block-container {{ max-width: 440px !important; padding: 3.2rem 1rem 1rem !important; }}
    .block-container [data-testid="stVerticalBlock"] {{ gap: .55rem; }}
    .sanad-login-head {{ text-align: center; margin: 0 0 .35rem; }}
    .sanad-login-head img {{ height: 72px; width: auto; filter: drop-shadow(0 6px 12px #00000066) {'brightness(1.08)' if is_dark() else ''}; }}
    .sanad-login-head .t {{ font-size: 1.2rem; font-weight: 800; color: {p['heading']}; margin-top: .35rem; line-height: 1.3; }}
    .sanad-login-head .s {{ font-size: .82rem; color: {p['muted']}; margin-top: .1rem; }}
    [data-testid="stForm"] {{ padding: 1rem 1rem .75rem; border-radius: 16px; border-top: 2px solid {GOLD} !important;
        box-shadow: {p['shadow_hi']} !important; }}
    [data-testid="stForm"] [data-testid="stVerticalBlock"] {{ gap: .45rem; }}
    [data-testid="stForm"] .stFormSubmitButton > button {{ min-height: 44px; margin-top: .25rem; font-size: 1rem; }}
    @media (max-height: 640px) {{
        .block-container {{ padding-top: 2.8rem !important; }}
        .sanad-login-head img {{ height: 52px; }}
        .sanad-login-head .s {{ display: none; }}
    }}
    </style>""", unsafe_allow_html=True)


def login_head() -> None:
    st.markdown(f"""<div class="sanad-login-head">
      <img src="data:image/png;base64,{_logo_b64()}" alt="{i18n.t('شعار سند للأعمال')}">
      <div class="t">{i18n.t('تسجيل الدخول')} — {i18n.t('سند للأعمال')}</div>
      <div class="s">{i18n.t('نظام إدارة المطاعم: المشتريات، المخزون بالدفعات، التصنيع، المبيعات والخزينة')}</div>
    </div>""", unsafe_allow_html=True)


_SUB_PAGE: ContextVar = ContextVar("sanad_sub_page", default=False)


@contextmanager
def sub_page():
    """داخل موديول مدمج: رأس الشاشة الأصلية يصبح عنوان قسم مختصرًا (الشعار والعنوان الكبير يظهران مرة واحدة أعلى الموديول)."""
    token = _SUB_PAGE.set(True)
    try:
        yield
    finally:
        _SUB_PAGE.reset(token)


def header(title: str, subtitle: str = "") -> None:
    if _SUB_PAGE.get():
        st.markdown(f'<div class="sanad-subhead"><span class="t">{html.escape(i18n.t(title))}</span></div>', unsafe_allow_html=True)
        return
    st.markdown(f"""
    <div class="sanad-header">
      <img src="data:image/png;base64,{_logo_b64()}" alt="{i18n.t('شعار سند للأعمال')}">
      <div><div class="t">{html.escape(i18n.t(title))}</div><div class="s">{html.escape(i18n.t(subtitle))}</div></div>
    </div>
    """, unsafe_allow_html=True)


def style_fig(fig):
    """تنسيق موحّد لكل الرسوم: خط واضح، لوحة ألوان مناسبة للوضع الحالي، شبكة خافتة، وترجمة العناوين."""
    p, dark = P(), is_dark()
    font = "Cairo, Tahoma" if not i18n.is_en() else "Inter, Cairo, Segoe UI"
    fig.update_layout(
        font=dict(family=font, color=p["text"], size=13),
        title=dict(font=dict(color=p["heading"], size=16)),
        paper_bgcolor="rgba(0,0,0,0)" if dark else "white", plot_bgcolor="rgba(0,0,0,0)" if dark else "white",
        colorway=p["chart"], margin=dict(l=10, r=10, t=50, b=10),
        legend=dict(orientation="h", y=-0.2, font=dict(color=p["text"]), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor=p["surface2"], bordercolor=p["border"], font=dict(color=p["text"], family=font)),
    )
    fig.update_xaxes(gridcolor=p["grid"], zerolinecolor=p["grid"], linecolor=p["border"], tickfont=dict(color=p["muted"]),
                     title_font=dict(color=p["muted"]))
    fig.update_yaxes(gridcolor=p["grid"], zerolinecolor=p["grid"], linecolor=p["border"], tickfont=dict(color=p["muted"]),
                     title_font=dict(color=p["muted"]))
    if dark:
        # ألوان صريحة مثبتة على المخطط (color_discrete_map، ألوان الدونات) تُستبدل بنظيرتها الداكنة لتبقى متناسقة
        swap = dict(zip(CHART_COLORS, p["chart"]))
        for tr in fig.data:
            m = getattr(tr, "marker", None)
            if m is not None and isinstance(getattr(m, "color", None), str) and m.color in swap:
                m.color = swap[m.color]
            if getattr(tr, "type", "") == "pie":
                tr.marker.line = dict(color=p["bg"], width=2)
    return i18n.figure(fig)
