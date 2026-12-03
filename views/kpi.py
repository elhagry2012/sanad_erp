"""بطاقات المؤشرات التفاعلية (3D) مع فتح التفاصيل في نافذة منبثقة دون مغادرة الصفحة.

البطاقة كلها قابلة للضغط: زر شفاف يغطيها (يبقى قابلًا للتركيز بلوحة المفاتيح وله اسم واضح لقارئ الشاشة)، والضغط يفتح
st.dialog بتفاصيل الرقم نفسه. كل تفصيل مبني من نفس الاستعلامات التي حسبت البطاقة (reports.client_summary)،
فمجموع التفاصيل يطابق رقم البطاقة.
"""
from datetime import date

import pandas as pd
import streamlit as st

from database.db import query
from utils import reports, treasury, auth
from utils.costing import dish_costs
from utils.export_ui import export_buttons, FMT_MONEY, FMT_QTY


def card(col, key: str, label: str, value: str, delta=None, help=None, tone: str = "gold", on_open=None, args=(), cost=False):
    """بطاقة مؤشر بارزة. tone: gold | up | down | info يحدد لون الحافة. on_open: دالة التفاصيل (تُفتح في نافذة).
    cost=True لبنود التكلفة (ارتفاعها سلبي): السهم يظهر بالأحمر بدل الأخضر."""
    with col.container(key=f"kpi_{tone}_{key}"):
        st.metric(label, value, delta, help=help, delta_color="inverse" if cost else "normal")
        if on_open is not None:
            if st.button(f"🔍 تفاصيل {label}", key=f"kpi_btn_{key}", type="tertiary", use_container_width=True):
                st.dialog(f"🔍 {label}", width="large")(on_open)(*args)


def tone_of(v: float) -> str:
    return "up" if v > 0.005 else ("down" if v < -0.005 else "gold")


# ------------------------------------------------------------------ بيانات التفاصيل
def _sales(cid, start):
    s = query("""SELECT s.sale_date, d.id AS dish_id, d.name, s.qty, s.unit_price FROM pos_sales s JOIN dishes d ON d.id=s.dish_id
                 WHERE s.client_id=? AND s.sale_date>=?""", (cid, str(start)))
    if s.empty:
        return s
    costs = dish_costs(cid).set_index("dish_id")["cost"]
    s["revenue"] = s["qty"] * s["unit_price"]
    s["cost"] = s["dish_id"].map(costs).fillna(0) * s["qty"]
    return s


def _by_dish(s):
    g = s.groupby("name", as_index=False)[["qty", "revenue", "cost"]].sum()
    g["gross"] = g["revenue"] - g["cost"]
    g["margin"] = (g["gross"] / g["revenue"].where(g["revenue"] != 0) * 100).round(1)
    g["share"] = (g["revenue"] / g["revenue"].sum() * 100).round(1) if g["revenue"].sum() else 0.0
    return g.sort_values("revenue", ascending=False)


def _table(df, title, fname, formats, totals, key):
    st.dataframe(df.round(2), use_container_width=True, hide_index=True)
    export_buttons(df, title, fname, subtitle=auth.client_name(), formats=formats, totals=totals, key=key)


def _empty(msg="لا توجد حركات في هذه الفترة."):
    st.info(msg)


# ------------------------------------------------------------------ نوافذ التفاصيل (مطعم واحد)
def sales_detail(cid, start):
    s = _sales(cid, start)
    if s.empty:
        return _empty()
    g = _by_dish(s)
    st.caption(f"من {start} حتى اليوم — {len(s)} سطر مبيعات، {s['qty'].sum():,.0f} وجبة.")
    t1, t2 = st.tabs(["حسب الوجبة", "حسب اليوم"])
    with t1:
        _table(g[["name", "qty", "revenue", "share"]].rename(columns={"name": "الوجبة", "qty": "الكمية", "revenue": "الإيراد", "share": "الحصة %"}),
               "المبيعات حسب الوجبة", "kpi_sales", {"الكمية": FMT_QTY, "الإيراد": FMT_MONEY}, ["الكمية", "الإيراد"], "kx_sales")
    with t2:
        d = s.groupby("sale_date", as_index=False)[["qty", "revenue"]].sum().sort_values("sale_date", ascending=False)
        _table(d.rename(columns={"sale_date": "التاريخ", "qty": "الكمية", "revenue": "الإيراد"}), "المبيعات اليومية", "kpi_sales_daily",
               {"الكمية": FMT_QTY, "الإيراد": FMT_MONEY}, ["الكمية", "الإيراد"], "kx_sales_d")


def cogs_detail(cid, start):
    s = _sales(cid, start)
    if s.empty:
        return _empty()
    g = _by_dish(s)
    dc = dish_costs(cid).set_index("name")
    g["unit_cost"] = g["name"].map(dc["cost"])
    g["cost_pct"] = (g["cost"] / g["revenue"].where(g["revenue"] != 0) * 100).round(1)
    g["missing"] = g["name"].map(dc["missing_cost"]).fillna(0).astype(int)
    if (g["missing"] > 0).any():
        st.warning("⚠️ وجبات فيها مكونات بلا تكلفة (تكلفتها أقل من الحقيقة): " + "، ".join(g.loc[g["missing"] > 0, "name"]))
    _table(g.sort_values("cost", ascending=False)[["name", "qty", "unit_cost", "cost", "cost_pct"]]
           .rename(columns={"name": "الوجبة", "qty": "الكمية", "unit_cost": "تكلفة الوجبة", "cost": "إجمالي التكلفة", "cost_pct": "نسبة التكلفة %"}),
           "تكلفة البضاعة المباعة حسب الوجبة", "kpi_cogs", {"الكمية": FMT_QTY, "تكلفة الوجبة": FMT_MONEY, "إجمالي التكلفة": FMT_MONEY},
           ["الكمية", "إجمالي التكلفة"], "kx_cogs")


def gross_detail(cid, start):
    s = _sales(cid, start)
    if s.empty:
        return _empty()
    g = _by_dish(s).sort_values("gross", ascending=False)
    low = g[g["margin"] < 50]
    if not low.empty:
        st.info("📉 هامش أقل من 50%: " + "، ".join(low["name"]) + " — راجع السعر من «التصنيع والوصفات ← تكلفة الوجبات».")
    _table(g[["name", "qty", "revenue", "cost", "gross", "margin"]].rename(columns={
        "name": "الوجبة", "qty": "الكمية", "revenue": "الإيراد", "cost": "التكلفة", "gross": "مجمل الربح", "margin": "الهامش %"}),
        "مجمل الربح حسب الوجبة", "kpi_gross", {"الكمية": FMT_QTY, "الإيراد": FMT_MONEY, "التكلفة": FMT_MONEY, "مجمل الربح": FMT_MONEY},
        ["الكمية", "الإيراد", "التكلفة", "مجمل الربح"], "kx_gross")


def opex_detail(cid, start):
    e = query("""SELECT x.exp_date AS "التاريخ", c.name AS "البند", x.amount AS "المبلغ", COALESCE(x.note,'') AS "ملاحظة", x.created_by AS "المستخدم"
                 FROM expenses x JOIN expense_categories c ON c.id=x.category_id WHERE x.client_id=? AND x.exp_date>=?
                 ORDER BY x.exp_date DESC, x.id DESC""", (cid, str(start)))
    w = query("""SELECT w.waste_date AS "التاريخ", COALESCE(i.name, d.name) AS "الصنف", w.qty AS "الكمية", w.reason AS "السبب", w.cost AS "التكلفة"
                 FROM waste_log w LEFT JOIN items i ON i.id=w.item_id LEFT JOIN dishes d ON d.id=w.dish_id
                 WHERE w.client_id=? AND w.waste_date>=? ORDER BY w.waste_date DESC, w.id DESC""", (cid, str(start)))
    a, b = st.columns(2)
    a.metric("المصروفات", f"{e['المبلغ'].sum() if not e.empty else 0:,.2f}")
    b.metric("الهدر والتالف", f"{w['التكلفة'].sum() if not w.empty else 0:,.2f}")
    t1, t2, t3 = st.tabs(["المصروفات حسب البند", "كل المصروفات", "الهدر"])
    with t1:
        if e.empty:
            _empty()
        else:
            by = e.groupby("البند", as_index=False)["المبلغ"].sum().sort_values("المبلغ", ascending=False)
            _table(by, "المصروفات حسب البند", "kpi_opex_cat", {"المبلغ": FMT_MONEY}, ["المبلغ"], "kx_opex_c")
    with t2:
        _table(e, "المصروفات", "kpi_opex", {"المبلغ": FMT_MONEY}, ["المبلغ"], "kx_opex") if not e.empty else _empty()
    with t3:
        _table(w, "الهدر والتالف", "kpi_waste", {"الكمية": FMT_QTY, "التكلفة": FMT_MONEY}, ["التكلفة"], "kx_waste") if not w.empty else _empty()


def net_detail(cid, start):
    fs = reports.income_statement(cid, start, date.today())
    st.caption(f"قائمة الدخل من {start} حتى اليوم.")
    _table(fs["statement"], "قائمة الدخل", "kpi_income", {"المبلغ": FMT_MONEY, "% من المبيعات": "0.0"}, [], "kx_net")


def account_detail(cid, start, account):
    df, opening = treasury.ledger(cid, start, date.today(), account=account)
    a, b = st.columns(2)
    a.metric("الرصيد قبل الفترة", f"{opening:,.2f}")
    b.metric("الرصيد الحالي", f"{treasury.balance(cid, account)['balance']:,.2f}")
    if df.empty:
        return _empty()
    show = df.sort_values(["tx_date", "id"], ascending=False)[["tx_date", "source", "category", "description", "in_amt", "out_amt", "balance", "created_by"]]
    _table(show.rename(columns={"tx_date": "التاريخ", "source": "المصدر", "category": "البند", "description": "البيان", "in_amt": "وارد",
                                "out_amt": "منصرف", "balance": "الرصيد", "created_by": "المستخدم"}),
           f"حركة {treasury.ACCOUNT_AR[account]}", f"kpi_{account}", {"وارد": FMT_MONEY, "منصرف": FMT_MONEY, "الرصيد": FMT_MONEY},
           ["وارد", "منصرف"], f"kx_{account}")


def stock_detail(cid, start=None):
    df = query("""SELECT i.name AS "الصنف", CASE WHEN i.is_semi=1 THEN 'نصف مصنع' ELSE 'خامة' END AS "النوع", i.unit AS "الوحدة",
                  i.qty_on_hand AS "الرصيد", CASE WHEN i.avg_cost>0 THEN i.avg_cost ELSE COALESCE(i.last_price,0) END AS "تكلفة الوحدة",
                  i.qty_on_hand * CASE WHEN i.avg_cost>0 THEN i.avg_cost ELSE COALESCE(i.last_price,0) END AS "القيمة"
                  FROM items i WHERE i.client_id=? ORDER BY 6 DESC""", (cid,))
    if df.empty:
        return _empty("لا توجد أصناف.")
    neg, zero = df[df["الرصيد"] < -1e-9], df[(df["الرصيد"] > 1e-9) & (df["تكلفة الوحدة"] <= 0)]
    if not neg.empty:
        st.error("🔴 أصناف برصيد سالب: " + "، ".join(neg["الصنف"]))
    if not zero.empty:
        st.warning("⚠️ أصناف لها رصيد بلا تكلفة (قيمتها صفر): " + "، ".join(zero["الصنف"]))
    _table(df, "قيمة المخزون حسب الصنف", "kpi_stock", {"الرصيد": FMT_QTY, "تكلفة الوحدة": FMT_MONEY, "القيمة": FMT_MONEY}, ["القيمة"], "kx_stock")


def payables_detail(cid, start=None):
    pay = reports.income_statement(cid, date.today(), date.today())["payables"]
    if pay.empty:
        return _empty("لا توجد مستحقات للموردين.")
    st.caption("التفصيل الكامل لكل مورد (الفواتير والدفعات والمرتجعات): المشتريات والموردون ← كشف حساب مورد.")
    _table(pay, "مستحقات الموردين", "kpi_payables", {"الرصيد المستحق": FMT_MONEY}, ["الرصيد المستحق"], "kx_pay")


# ------------------------------------------------------------------ نظرة كل المطاعم
def by_restaurant_detail(df: pd.DataFrame, col: str, label: str):
    t = df[["المطعم", col]].sort_values(col, ascending=False).rename(columns={col: label})
    total = float(t[label].sum())
    t["الحصة %"] = (t[label] / total * 100).round(1) if total else 0.0
    st.caption("اختر المطعم من القائمة الجانبية لفتح تفاصيله الكاملة.")
    _table(t, f"{label} حسب المطعم", "kpi_by_restaurant", {label: FMT_MONEY}, [label], f"kx_ov_{col}")
