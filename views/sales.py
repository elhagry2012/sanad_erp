from datetime import date, timedelta
import hashlib
import pandas as pd
import plotly.express as px
import streamlit as st

from database.db import query
from utils.export_ui import export_buttons, Section, FMT_QTY, FMT_MONEY, FMT_COST
from utils import theme, auth, services, reports, treasury, importer
from views._doc_actions import void_or_request

PAY_OPTS = {"cash": "💵 نقدي", "bank": "🏦 بنك / فيزا", "split": "مختلط (نقدي + بنك)", "none": "بدون تحصيل الآن (آجل)"}


def _options(key_prefix):
    """قناة الطلب وطريقة الدفع (مشتركة بين الإدخال اليدوي والاستيراد)."""
    c1, c2, c3 = st.columns(3)
    channel = c1.selectbox("قناة الطلب", list(services.CHANNELS), format_func=services.CHANNELS.get, key=f"{key_prefix}_ch")
    detail = c2.text_input("اسم التطبيق / التفاصيل", key=f"{key_prefix}_det",
                           placeholder="مثال: طلبات، مرسول" if channel == "aggregator" else "اختياري")
    pay = c3.selectbox("طريقة التحصيل", list(PAY_OPTS), format_func=PAY_OPTS.get, key=f"{key_prefix}_pay")
    bank_amt = 0.0
    if pay == "split":
        bank_amt = st.number_input("المبلغ المحصّل عبر البنك/الفيزا (الباقي نقدًا)", min_value=0.0, step=50.0, key=f"{key_prefix}_bank")
    return channel, detail, pay, bank_amt


def render():
    cid, user = auth.require_client(), auth.username()
    theme.header("مبيعات الكاشير", auth.client_name())
    dishes = query("SELECT id, name, price FROM dishes WHERE client_id=? ORDER BY name", (cid,))
    if dishes.empty:
        st.info("أنشئ الوجبات أولًا من صفحة «التصنيع والوصفات».")
        return
    ops = reports.warehouse_list(cid)
    ops_name = ops[ops["is_operations"] == 1]["name"].iloc[0] if (ops["is_operations"] == 1).any() else "—"
    st.caption(f"تُخصم مكونات الوصفات من مخزن التشغيل: **{ops_name}** (غيّره من صفحة المخازن). رصيد النقدية: "
               f"{treasury.balance(cid)['balance']:,.2f} — رصيد البنك: {treasury.balance(cid, 'bank')['balance']:,.2f}")
    t1, t2, t3, t4 = st.tabs(["إدخال المبيعات", "استيراد من ملف", "سجل المبيعات", "تحليل القنوات"])

    with t1:
        day = st.date_input("تاريخ المبيعات", date.today(), key="sale_day")
        channel, detail, pay, bank_amt = _options("man")
        grid = dishes[["id", "name", "price"]].rename(columns={"name": "الوجبة", "price": "السعر"}).copy()
        mobile = theme.is_mobile()
        if st.session_state.get("sale_done"):
            st.success(st.session_state.pop("sale_done"))
        if mobile:
            # الجوال/اللوحي: بطاقة لكل وجبة بزر + / − كبير بدل جدول التحرير (أسهل باللمس)، مع بحث سريع
            q = st.text_input("🔎 بحث عن وجبة", key="sale_q", placeholder="اكتب جزءًا من اسم الوجبة")
            shown = grid[grid["الوجبة"].str.contains(q.strip(), case=False, regex=False)] if q.strip() else grid
            for i in range(0, len(shown), 2):
                for col, (_, d) in zip(st.columns(2), shown.iloc[i:i + 2].iterrows()):
                    with col.container(border=True):
                        st.number_input(f"{d['الوجبة']} — {d['السعر']:,.2f}", min_value=0, step=1, key=f"sale_m_{int(d['id'])}")
            grid["الكمية المباعة"] = [float(st.session_state.get(f"sale_m_{int(i)}", 0) or 0) for i in grid["id"]]
            ed = grid
            picked = ed[ed["الكمية المباعة"] > 0]
            if not picked.empty:
                st.caption("في هذا الإدخال: " + "، ".join(f"{r['الوجبة']} × {r['الكمية المباعة']:g}" for _, r in picked.iterrows()))
        else:
            grid["الكمية المباعة"] = 0.0
            ed = st.data_editor(grid, hide_index=True, use_container_width=True, key="sales_grid",
                                disabled=["id", "الوجبة", "السعر"], column_config={"id": None})
        total = float((ed["السعر"] * ed["الكمية المباعة"]).sum())
        st.metric("إجمالي هذا الإدخال", f"{total:,.2f}")
        if st.button("تسجيل المبيعات وخصم المخزن", type="primary", use_container_width=mobile):
            rows = [(day, int(r["id"]), r["الكمية المباعة"]) for _, r in ed.iterrows() if r["الكمية المباعة"] > 0]
            try:
                n, rev = services.record_sales(cid, rows, user, pay, bank_amt, channel, detail)
                msg = f"تم تسجيل {n} سطر بإيراد {rev:,.2f} وخصم المكونات من مخزن التشغيل."
                if mobile:                                     # تصفير الكميات حتى لا يُسجَّل نفس الإدخال مرتين بلمسة ثانية
                    for k in [k for k in st.session_state if str(k).startswith("sale_m_")]:
                        st.session_state.pop(k)
                    st.session_state["sale_done"] = msg
                    st.rerun()
                st.success(msg)
            except ValueError as e:
                st.error(str(e))

    with t2:
        st.caption("ملف CSV أو Excel بأي ترتيب للأعمدة: الوجبة (أو باركودها)، الكمية، والتاريخ (اختياري). تُقرأ العناوين بالعربية أو "
                   "الإنجليزية (مثل Dish / Qty / Date)، وتُتجاهل الأعمدة الإضافية. تنطبق القناة وطريقة التحصيل أدناه على كل الملف.")
        default_day = st.date_input("التاريخ الافتراضي", date.today(), key="imp_day")
        channel_i, detail_i, pay_i, bank_i = _options("imp")
        up = st.file_uploader("ملف المبيعات", type=["csv", "xlsx"], max_upload_size=10)
        if up:
            raw = up.getvalue()
            try:
                rows, rep = importer.parse_sales(cid, raw, up.name, default_day, user)
            except ValueError as e:                              # ImportFileError: رسالة مُعدّة للمستخدم
                st.error(f"❌ {e}")
                rows, rep = None, None
            if rep is not None:
                with st.expander(f"مطابقة الأعمدة (صف العناوين رقم {rep.header_row})", expanded=False):
                    st.dataframe(pd.DataFrame(rep.columns_map), use_container_width=True, hide_index=True)
                if rep.issues:
                    st.dataframe(rep.issues_df(), use_container_width=True, hide_index=True)
                if rep.error_count:
                    st.error(f"❌ يوجد {rep.error_count} خطأ في الملف، **لن يُرحَّل أي سطر** حتى تُصحَّح (لا تُسقط صفوف بصمت فيُنقص الإيراد).")
                elif rep.plan:
                    prev = pd.DataFrame(rep.plan)[["date", "dish", "qty", "price", "revenue"]].rename(
                        columns={"date": "التاريخ", "dish": "الوجبة", "qty": "الكمية", "price": "السعر", "revenue": "الإيراد"})
                    st.dataframe(prev, use_container_width=True, hide_index=True)
                    st.metric("إجمالي الإيراد في الملف", f"{rep.total_value:,.2f}")
                    sig = hashlib.sha256(raw).hexdigest()
                    if st.session_state.get("imported_sig") == sig:
                        st.info("تم استيراد هذا الملف في هذه الجلسة بالفعل.")
                    elif st.button("اعتماد الاستيراد وخصم المخزن", type="primary"):
                        try:
                            n, rev = services.record_sales(cid, rows, user, pay_i, bank_i, channel_i, detail_i)
                            st.session_state["imported_sig"] = sig
                            st.success(f"تم استيراد {n} سطر بإيراد {rev:,.2f}.")
                        except ValueError as e:
                            st.error(str(e))

    with t3:
        a, b = st.columns(2)
        f = a.date_input("من", date.today() - timedelta(days=7), key="s_f")
        t = b.date_input("إلى", date.today(), key="s_t")
        log = query("""SELECT s.id, s.sale_date AS "التاريخ", d.name AS "الوجبة", s.qty AS "الكمية", s.unit_price AS "السعر",
                       s.qty*s.unit_price AS "الإيراد", COALESCE(s.channel,'') AS ch, COALESCE(s.channel_detail,'') AS "التطبيق",
                       COALESCE(s.cash_amount, CASE WHEN s.treasury_tx_id IS NOT NULL THEN s.qty*s.unit_price END) AS "نقدي",
                       s.bank_amount AS "بنك", s.created_by AS "المستخدم"
                       FROM pos_sales s JOIN dishes d ON d.id=s.dish_id
                       WHERE s.client_id=? AND s.sale_date BETWEEN ? AND ? ORDER BY s.sale_date DESC, s.id DESC""",
                    (cid, str(f), str(t)))
        log["القناة"] = log["ch"].map(services.CHANNELS).fillna("غير محدد")
        _tbl12 = log.drop(columns="ch")
        st.dataframe(_tbl12, use_container_width=True, hide_index=True, column_config={"id": "رقم"})
        export_buttons(_tbl12.rename(columns={"id": "رقم"}), "سجل مبيعات الكاشير", "sales_log", subtitle=f"{auth.client_name()} — من {f} إلى {t}", formats={"الكمية": FMT_QTY, "السعر": FMT_MONEY, "الإيراد": FMT_MONEY, "نقدي": FMT_MONEY, "بنك": FMT_MONEY}, totals=["الإيراد", "نقدي", "بنك"], key="sales_log")
        if not log.empty:
            st.metric("إيراد الفترة", f"{log['الإيراد'].sum():,.0f}")
            c1, c2 = st.columns([2, 1])
            sid = c1.selectbox("إلغاء سطر (يعيد المكونات للمخزن ويعكس التحصيل)", log["id"], key="del_sale")
            with c2:
                void_or_request("sale", sid, cid, user, services.delete_sale, "إلغاء السطر", "sale_void")

    with t4:
        a, b = st.columns(2)
        f = a.date_input("من", date.today() - timedelta(days=30), key="ch_f")
        t = b.date_input("إلى", date.today(), key="ch_t")
        ch = reports.channel_sales(cid, f, t)
        if ch.empty:
            st.info("لا توجد مبيعات في هذه الفترة.")
        else:
            ch["القناة"] = ch["channel"].map(services.CHANNELS).fillna("غير محدد (قبل تفعيل القنوات)")
            ch["التطبيق"] = ch["detail"]
            ch["الحصة %"] = (ch["revenue"] / ch["revenue"].sum() * 100).round(1)
            l, r = st.columns(2)
            by = ch.groupby("القناة", as_index=False)["revenue"].sum()
            l.plotly_chart(theme.style_fig(px.pie(by, names="القناة", values="revenue", hole=.5, title="حصة كل قناة من الإيراد")),
                           use_container_width=True)
            r.plotly_chart(theme.style_fig(px.bar(by, x="القناة", y="revenue", title="الإيراد حسب القناة", labels={"revenue": "الإيراد"})),
                           use_container_width=True)
            _tbl11 = ch[["القناة", "التطبيق", "qty", "revenue", "الحصة %"]].rename(columns={"qty": "الكمية", "revenue": "الإيراد"})
            st.dataframe(_tbl11.round(1), use_container_width=True, hide_index=True)
            export_buttons(_tbl11, "تحليل المبيعات حسب قناة الطلب", "sales_channels", subtitle=f"{auth.client_name()} — من {f} إلى {t}", formats={"الكمية": FMT_QTY, "الإيراد": FMT_MONEY, "الحصة %": "0.0"}, totals=["الكمية", "الإيراد"], key="sales_ch")
