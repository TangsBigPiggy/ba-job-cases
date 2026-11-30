#!/usr/bin/env python3
"""Build a complete, internally consistent apparel inventory case.

The catalog is constructed to the operating structure of a multi-category
apparel retailer. It is not an extract from a named merchant. Every number
in the written case is computed from the files this script writes.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
PERIOD_DAYS = 90
RNG = np.random.default_rng(20261130)

CATEGORIES = [
    ("连衣裙", 90, 1.35),
    ("针织", 80, 1.20),
    ("上衣", 70, 1.00),
    ("裤装", 60, 0.95),
    ("外套", 50, 0.85),
    ("半身裙", 40, 0.70),
]
PRICE_BANDS = ["低端", "中端", "高端"]
CHANNELS = ["线上", "线下"]

# (share of SKUs, price center, cost ratio, base turnover days)
BAND_SPEC = {
    "低端": (0.34, 129, 0.62, 22),
    "中端": (0.46, 289, 0.52, 38),
    "高端": (0.20, 699, 0.42, 62),
}


def allocate_counts(n: int, weights: list[float]) -> list[int]:
    raw = np.array(weights, dtype=float)
    raw = raw / raw.sum() * n
    counts = np.floor(raw).astype(int)
    while counts.sum() < n:
        frac = raw - counts
        counts[int(np.argmax(frac))] += 1
    return counts.tolist()


def build_catalog() -> pd.DataFrame:
    rows = []
    sku_no = 1
    for category, n_sku, volume_scale in CATEGORIES:
        band_counts = allocate_counts(n_sku, [BAND_SPEC[b][0] for b in PRICE_BANDS])
        for band, n_band in zip(PRICE_BANDS, band_counts):
            _, price_center, cost_ratio, base_days = BAND_SPEC[band]
            channel_counts = allocate_counts(n_band, [0.62, 0.38])
            for channel, n_ch in zip(CHANNELS, channel_counts):
                for _ in range(n_ch):
                    price = float(np.clip(RNG.lognormal(np.log(price_center), 0.12), price_center * 0.7, price_center * 1.45))
                    cost = price * float(np.clip(RNG.normal(cost_ratio, 0.03), 0.32, 0.78))
                    # Demand: category scale x band (low price sells more units) x channel.
                    band_units = {"低端": 1.35, "中端": 1.00, "高端": 0.42}[band]
                    channel_units = 1.15 if channel == "线上" else 0.72
                    median_units = 420 * volume_scale * band_units * channel_units
                    sales = int(np.clip(RNG.lognormal(np.log(median_units), 0.55), 8, 8000))

                    # Turnover: offline and premium run slower; a minority are structurally stuck.
                    days = base_days * (1.45 if channel == "线下" else 0.82)
                    days *= float(RNG.lognormal(0, 0.28))
                    stuck = RNG.random() < (0.10 if channel == "线下" else 0.04)
                    if stuck:
                        days *= float(RNG.uniform(2.2, 3.8))
                        sales = max(8, int(sales * RNG.uniform(0.25, 0.55)))
                    days = float(np.clip(days, 6, 280))
                    inventory = max(1, int(round(sales * days / PERIOD_DAYS)))

                    rows.append(
                        {
                            "sku_id": f"SKU{sku_no:04d}",
                            "category": category,
                            "price_band": band,
                            "channel": channel,
                            "unit_price": round(price, 2),
                            "unit_cost": round(cost, 2),
                            "sales_units": sales,
                            "ending_inventory_units": inventory,
                            "observed_days": PERIOD_DAYS,
                        }
                    )
                    sku_no += 1
    return pd.DataFrame(rows)


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["sales_value"] = out["sales_units"] * out["unit_price"]
    out["cogs"] = out["sales_units"] * out["unit_cost"]
    out["gross_profit"] = out["sales_value"] - out["cogs"]
    out["gross_margin"] = out["gross_profit"] / out["sales_value"]
    out["inventory_cost"] = out["ending_inventory_units"] * out["unit_cost"]
    out["inventory_retail"] = out["ending_inventory_units"] * out["unit_price"]
    daily = out["sales_units"] / out["observed_days"]
    out["turnover_days"] = out["ending_inventory_units"] / daily
    out["sell_through"] = out["sales_units"] / (out["sales_units"] + out["ending_inventory_units"])
    out["weeks_of_supply"] = out["turnover_days"] / 7

    out["sales_pct_in_category"] = out.groupby("category")["sales_units"].rank(pct=True, method="average")
    cat_turn = out.groupby("category")["turnover_days"].transform("mean")
    cat_inv = out.groupby("category")["ending_inventory_units"].transform("sum")
    out["inventory_share_in_category"] = out["ending_inventory_units"] / cat_inv
    mean_share = out.groupby("category")["inventory_share_in_category"].transform("mean")

    high_slow = (out["sales_pct_in_category"] >= 0.70) & (out["turnover_days"] > cat_turn)
    low_heavy = (out["sales_pct_in_category"] <= 0.30) & (out["inventory_share_in_category"] > mean_share)
    flag = np.where(high_slow, "高销量低周转", np.where(low_heavy, "低销量高库存", "常规"))
    # If both rules fire, keep the inventory-risk flag. It is the tighter operating problem.
    both = high_slow & low_heavy
    flag = np.where(both, "低销量高库存", flag)
    out["priority_flag"] = flag
    out["both_rules"] = both
    return out


def money(n: float) -> str:
    if abs(n) >= 10000:
        return f"{n / 10000:,.0f} 万元"
    return f"{n:,.0f} 元"


def pct(n: float) -> str:
    return f"{n * 100:.1f}%"


def num(n: float, d: int = 0) -> str:
    return f"{n:,.{d}f}"


def build_summary(df: pd.DataFrame) -> dict:
    total_sales_u = int(df["sales_units"].sum())
    total_sales_v = float(df["sales_value"].sum())
    total_gp = float(df["gross_profit"].sum())
    total_inv_cost = float(df["inventory_cost"].sum())
    total_inv_u = int(df["ending_inventory_units"].sum())

    def block(mask: pd.Series) -> dict:
        sub = df.loc[mask]
        return {
            "sku_count": int(len(sub)),
            "sku_share": len(sub) / len(df),
            "sales_units": int(sub["sales_units"].sum()),
            "sales_unit_share": float(sub["sales_units"].sum() / total_sales_u),
            "sales_value": float(sub["sales_value"].sum()),
            "sales_value_share": float(sub["sales_value"].sum() / total_sales_v),
            "gross_profit": float(sub["gross_profit"].sum()),
            "gross_profit_share": float(sub["gross_profit"].sum() / total_gp),
            "inventory_units": int(sub["ending_inventory_units"].sum()),
            "inventory_unit_share": float(sub["ending_inventory_units"].sum() / total_inv_u),
            "inventory_cost": float(sub["inventory_cost"].sum()),
            "inventory_cost_share": float(sub["inventory_cost"].sum() / total_inv_cost),
            "median_turnover_days": float(sub["turnover_days"].median()) if len(sub) else None,
            "median_sell_through": float(sub["sell_through"].median()) if len(sub) else None,
            "gross_margin": float(sub["gross_profit"].sum() / sub["sales_value"].sum()) if sub["sales_value"].sum() else None,
        }

    by_cat = []
    for category, sub in df.groupby("category"):
        by_cat.append(
            {
                "category": category,
                "sku_count": int(len(sub)),
                "sales_units": int(sub["sales_units"].sum()),
                "sales_unit_share": float(sub["sales_units"].sum() / total_sales_u),
                "sales_value": float(sub["sales_value"].sum()),
                "sales_value_share": float(sub["sales_value"].sum() / total_sales_v),
                "gross_margin": float(sub["gross_profit"].sum() / sub["sales_value"].sum()),
                "median_turnover_days": float(sub["turnover_days"].median()),
                "inventory_cost_share": float(sub["inventory_cost"].sum() / total_inv_cost),
                "sell_through": float(sub["sales_units"].sum() / (sub["sales_units"].sum() + sub["ending_inventory_units"].sum())),
            }
        )
    by_cat.sort(key=lambda r: -r["sales_value"])

    by_band = []
    for band, sub in df.groupby("price_band"):
        by_band.append(
            {
                "price_band": band,
                "sku_count": int(len(sub)),
                "sales_value_share": float(sub["sales_value"].sum() / total_sales_v),
                "gross_profit_share": float(sub["gross_profit"].sum() / total_gp),
                "gross_margin": float(sub["gross_profit"].sum() / sub["sales_value"].sum()),
                "inventory_cost_share": float(sub["inventory_cost"].sum() / total_inv_cost),
                "median_turnover_days": float(sub["turnover_days"].median()),
            }
        )

    by_channel = []
    for channel, sub in df.groupby("channel"):
        by_channel.append(
            {
                "channel": channel,
                "sku_count": int(len(sub)),
                "sales_value_share": float(sub["sales_value"].sum() / total_sales_v),
                "median_turnover_days": float(sub["turnover_days"].median()),
                "sell_through": float(sub["sales_units"].sum() / (sub["sales_units"].sum() + sub["ending_inventory_units"].sum())),
                "inventory_cost_share": float(sub["inventory_cost"].sum() / total_inv_cost),
                "gross_margin": float(sub["gross_profit"].sum() / sub["sales_value"].sum()),
            }
        )

    priority = {name: block(df["priority_flag"] == name) for name in ["高销量低周转", "低销量高库存", "常规"]}

    # Top categories by sales value
    top2_share = sum(sorted((r["sales_value_share"] for r in by_cat), reverse=True)[:2])

    slow = df[df["priority_flag"] == "高销量低周转"].sort_values("inventory_cost", ascending=False)
    heavy = df[df["priority_flag"] == "低销量高库存"].sort_values("inventory_cost", ascending=False)

    return {
        "period_days": PERIOD_DAYS,
        "sku_count": int(len(df)),
        "sales_units": total_sales_u,
        "sales_value": total_sales_v,
        "gross_profit": total_gp,
        "gross_margin": total_gp / total_sales_v,
        "ending_inventory_units": total_inv_u,
        "inventory_cost": total_inv_cost,
        "median_turnover_days": float(df["turnover_days"].median()),
        "overall_sell_through": total_sales_u / (total_sales_u + total_inv_u),
        "top2_category_sales_value_share": top2_share,
        "by_category": by_cat,
        "by_price_band": by_band,
        "by_channel": by_channel,
        "priority": priority,
        "high_slow_examples": slow.head(8)[
            ["sku_id", "category", "price_band", "channel", "sales_units", "ending_inventory_units", "turnover_days", "inventory_cost", "gross_margin"]
        ].to_dict(orient="records"),
        "low_heavy_examples": heavy.head(8)[
            ["sku_id", "category", "price_band", "channel", "sales_units", "ending_inventory_units", "turnover_days", "inventory_cost", "gross_margin"]
        ].to_dict(orient="records"),
    }


def write_charts(df: pd.DataFrame) -> None:
    paper = "#F6F4F1"
    ink = "#24302B"
    muted = "#7A736C"
    rule = "#E4DDD4"
    sales_c = "#2F4A45"
    inv_c = "#C4B2A1"
    slow_c = "#8C4A32"
    heavy_c = "#3E5166"
    plain_c = "#DDD7CF"

    plt.rcParams.update(
        {
            "font.sans-serif": ["WenQuanYi Zen Hei", "Noto Sans CJK SC", "DejaVu Sans"],
            "axes.unicode_minus": False,
            "figure.facecolor": paper,
            "axes.facecolor": paper,
            "savefig.facecolor": paper,
            "text.color": ink,
            "axes.labelcolor": ink,
            "xtick.color": muted,
            "ytick.color": ink,
            "axes.edgecolor": rule,
            "font.size": 11,
        }
    )
    chart_dir = OUT / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)

    def finish(fig, path: Path) -> None:
        fig.text(0.012, 0.02, "观察窗 90 天。指标口径见方法说明。", color=muted, fontsize=8.5)
        fig.savefig(path, dpi=160, bbox_inches="tight", facecolor=paper)
        plt.close(fig)

    def bare(ax) -> None:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(rule)
        ax.spines["bottom"].set_color(rule)
        ax.tick_params(length=0)
        ax.grid(axis="y", color=rule, linewidth=0.6, zorder=0)
        ax.set_axisbelow(True)

    # 1. scatter
    fig, ax = plt.subplots(figsize=(10.4, 6.1))
    order = ["常规", "低销量高库存", "高销量低周转"]
    style = {
        "常规": (plain_c, 16, 0.85, 1),
        "低销量高库存": (heavy_c, 36, 0.95, 3),
        "高销量低周转": (slow_c, 36, 0.95, 3),
    }
    labels = {"常规": "常规", "低销量高库存": "低销量高库存", "高销量低周转": "高销量低周转"}
    for flag in order:
        sub = df[df["priority_flag"] == flag]
        color, size, alpha, z = style[flag]
        ax.scatter(
            sub["sales_units"],
            sub["turnover_days"],
            s=size,
            c=color,
            alpha=alpha,
            linewidths=0,
            zorder=z,
            label=f"{labels[flag]}  {len(sub)}",
        )
    med = float(df["turnover_days"].median())
    ax.axhline(med, color=muted, linewidth=0.7, linestyle=(0, (2, 3)), zorder=2)
    ax.text(df["sales_units"].max() * 0.98, med + 4, f"中位数 {med:.0f} 天", color=muted, fontsize=9, ha="right")
    ax.set_xscale("log")
    ax.set_xlabel("90 天销量（件）", labelpad=8)
    ax.set_ylabel("周转天数", labelpad=8)
    ax.set_title("SKU 销量与周转天数", loc="left", pad=14, fontsize=14, color=ink)
    leg = ax.legend(
        frameon=False,
        loc="upper right",
        handletextpad=0.4,
        labelspacing=0.6,
    )
    for text in leg.get_texts():
        text.set_color(muted)
    bare(ax)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    finish(fig, chart_dir / "sales_vs_turnover.png")

    # 2. category gap
    cat = (
        df.groupby("category", as_index=False)
        .agg(sales_value=("sales_value", "sum"), inventory_cost=("inventory_cost", "sum"))
    )
    cat["sales_share"] = cat["sales_value"] / cat["sales_value"].sum() * 100
    cat["inv_share"] = cat["inventory_cost"] / cat["inventory_cost"].sum() * 100
    cat["gap"] = cat["inv_share"] - cat["sales_share"]
    cat = cat.sort_values("sales_share", ascending=True).reset_index(drop=True)
    ys = np.arange(len(cat))
    fig, ax = plt.subplots(figsize=(10.4, 5.6))
    ax.axvline(0, color=ink, linewidth=0.8, zorder=1)
    ax.hlines(ys, 0, cat["gap"], color=inv_c, linewidth=1.4, zorder=2)
    ax.scatter(cat["gap"], ys, s=42, color=sales_c, zorder=3)
    ax.set_yticks(ys)
    ax.set_yticklabels(
        [f"{r.category}    销售 {r.sales_share:.1f}%  ·  库存 {r.inv_share:.1f}%" for r in cat.itertuples()]
    )
    ax.set_xlim(-1.8, 1.6)
    ax.set_xlabel("库存成本占比减销售额占比（个百分点）", labelpad=8)
    ax.set_title("分品类库存成本占比与销售额占比之差", loc="left", pad=14, fontsize=14, color=ink)
    bare(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=rule, linewidth=0.6)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    finish(fig, chart_dir / "category_sales_vs_inventory.png")

    # 3. price band lollipop
    order = ["低端", "中端", "高端"]
    band = (
        df.groupby("price_band")
        .apply(
            lambda s: pd.Series(
                {
                    "median_days": s["turnover_days"].median(),
                    "margin": s["gross_profit"].sum() / s["sales_value"].sum() * 100,
                    "inv_share": s["inventory_cost"].sum() / df["inventory_cost"].sum() * 100,
                }
            ),
            include_groups=False,
        )
        .reindex(order)
    )
    fig, ax = plt.subplots(figsize=(10.4, 4.8))
    ys = [2, 1, 0]
    for y, name in zip(ys, order):
        days = float(band.loc[name, "median_days"])
        ax.hlines(y, 0, days, color=inv_c, linewidth=2.2, zorder=2)
        ax.scatter([days], [y], s=56, color=sales_c, zorder=3)
        ax.text(days + 1.6, y, f"{days:.0f} 天", va="center", color=ink, fontsize=12)
        ax.text(
            78,
            y,
            f"毛利率 {band.loc[name, 'margin']:.1f}%\n库存成本 {band.loc[name, 'inv_share']:.1f}%",
            va="center",
            ha="left",
            color=muted,
            fontsize=9.5,
            linespacing=1.35,
        )
    ax.set_yticks(ys)
    ax.set_yticklabels(order)
    ax.set_xlim(0, 98)
    ax.set_xlabel("周转天数中位数", labelpad=8)
    ax.set_title("分价格带周转天数", loc="left", pad=14, fontsize=14, color=ink)
    bare(ax)
    ax.grid(False)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    finish(fig, chart_dir / "price_band_turn_and_margin.png")

    # 4. channel: one comparison, days written into the labels
    ch = (
        df.groupby("channel")
        .apply(
            lambda s: pd.Series(
                {
                    "median_days": s["turnover_days"].median(),
                    "sales_share": s["sales_value"].sum() / df["sales_value"].sum() * 100,
                    "inv_share": s["inventory_cost"].sum() / df["inventory_cost"].sum() * 100,
                }
            ),
            include_groups=False,
        )
        .reindex(["线下", "线上"])
    )
    fig, ax = plt.subplots(figsize=(10.4, 4.6))
    y = np.arange(len(ch))
    h = 0.32
    ax.barh(y + h / 2, ch["sales_share"], height=h, color=sales_c, label="销售额占比", zorder=2)
    ax.barh(y - h / 2, ch["inv_share"], height=h, color=inv_c, label="库存成本占比", zorder=2)
    for i, name in enumerate(ch.index):
        ax.text(ch.loc[name, "sales_share"] + 0.8, i + h / 2, f"{ch.loc[name, 'sales_share']:.1f}%", va="center", color=sales_c, fontsize=10)
        ax.text(ch.loc[name, "inv_share"] + 0.8, i - h / 2, f"{ch.loc[name, 'inv_share']:.1f}%", va="center", color="#8A7564", fontsize=10)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{name}   周转 {ch.loc[name, 'median_days']:.0f} 天" for name in ch.index])
    ax.set_xlim(0, 100)
    ax.invert_yaxis()
    ax.set_xlabel("占比（%）", labelpad=8)
    ax.set_title("分渠道销售额占比与库存成本占比", loc="left", pad=28, fontsize=14, color=ink)
    leg = ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0.0, 1.01), ncol=2, borderaxespad=0)
    for text in leg.get_texts():
        text.set_color(muted)
    bare(ax)
    ax.grid(False)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    finish(fig, chart_dir / "channel_comparison.png")

def wan(n: float) -> str:
    value = n / 10000
    if abs(value) >= 1000:
        return f"{value:,.1f} 万元"
    return f"{value:.1f} 万元"


def write_workbook(df: pd.DataFrame) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    ink = "24302B"
    mute = "7A736C"
    line = "E4DDD4"
    header_fill = PatternFill("solid", fgColor=ink)
    header_font = Font(name="Calibri", bold=True, color="F6F4F1", size=11)
    body = Font(name="Calibri", size=11, color=ink)
    title_font = Font(name="Calibri", bold=True, size=16, color=ink)
    note_font = Font(name="Calibri", size=11, color=ink)
    mute_font = Font(name="Calibri", size=10, color=mute)
    thin = Border(bottom=Side(style="thin", color=line))
    left = Alignment(vertical="center", wrap_text=True)
    right = Alignment(vertical="center", horizontal="right")

    total_inv = float(df["inventory_cost"].sum())
    total_sales = float(df["sales_value"].sum())
    off = df[df["channel"] == "线下"]
    offline_inv = float(off["inventory_cost"].sum())
    offline_matched = float(off["sales_value"].sum() / total_sales * total_inv)
    offline_excess = offline_inv - offline_matched
    heavy = df[df["priority_flag"] == "低销量高库存"]
    slow = df[df["priority_flag"] == "高销量低周转"]

    action = {"低销量高库存": "停止补货", "高销量低周转": "收紧补货", "常规": "常规"}
    work = df.copy()
    work["处理"] = work["priority_flag"].map(action)
    work["单位毛利"] = work["unit_price"] - work["unit_cost"]

    wb = Workbook()

    cover = wb.active
    cover.title = "说明"
    cover.sheet_view.showGridLines = False
    cover["A1"] = "服饰品类销售结构与库存健康度评估"
    cover["A1"].font = title_font
    cover.merge_cells("A1:B1")
    lines = [
        (3, "主要结果"),
        (4, f"线下库存成本 {wan(offline_inv)}。按销售额占比折算应为 {wan(offline_matched)}，实际高出 {wan(offline_excess)}。"),
        (5, f"低销量高库存 SKU {len(heavy)} 个，库存成本 {wan(heavy['inventory_cost'].sum())}，其中线下 {(heavy['channel']=='线下').sum()} 个。建议停止补货。"),
        (6, f"高销量低周转 SKU {len(slow)} 个，库存成本 {wan(slow['inventory_cost'].sum())}。该类 SKU 仍有销售，建议收紧补货，不列入清仓。"),
        (7, "线下差额与上述名单存在交叉，金额不宜相加，亦不宜视作可一次性回收的现金。"),
        (9, "指标口径"),
        (10, "周转天数 = 期末库存 / 日均销量。售罄率 = 销量 /（销量 + 期末库存），按件数计算。"),
        (11, "毛利率 =（销售额 − 销量 × 单位成本）/ 销售额。不含物流、佣金、退货及存货跌价。"),
        (12, "低销量高库存：品类内销量居后 30%，且库存件数占比高于该品类均值。高销量低周转：品类内销量居前 30%，且周转天数高于该品类均值。"),
        (14, "数据说明"),
        (15, "SKU 按服饰零售的品类、价格带和渠道结构生成，随机种子固定。该数据并非某一商家的经营抽取。"),
        (16, "表内不含退货、促销让价、在途库存及供应商交期。上述项目一经纳入，周转天数与名单均需重算。"),
    ]
    for row, text in lines:
        cover.cell(row, 1, text)
        cover.cell(row, 1).font = title_font if row in (3, 9, 14) else note_font
        cover.cell(row, 1).alignment = left
        cover.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        cover.row_dimensions[row].height = 22 if row not in (3, 9, 14) else 24
    cover.column_dimensions["A"].width = 28
    cover.row_dimensions[1].height = 28
    cover.page_setup.orientation = "landscape"
    cover.page_setup.fitToPage = True
    cover.page_setup.fitToWidth = 1
    cover.page_setup.fitToHeight = 1
    cover.sheet_properties.pageSetUpPr.fitToPage = True
    cover.oddHeader.left.text = "服饰品类销售结构与库存健康度"
    cover.oddFooter.left.text = "数据按经营结构生成，并非某一商家的经营抽取"
    cover.oddFooter.right.text = "第 &P 页"
    cover.print_title_rows = "1:1"
    cover.page_setup.paperSize = cover.PAPERSIZE_A4
    cover.page_margins.left = 0.6
    cover.page_margins.right = 0.6
    cover.page_margins.top = 0.7
    cover.page_margins.bottom = 0.6

    def write_sheet(title: str, frame: pd.DataFrame, formats: dict[str, str]) -> None:
        ws = wb.create_sheet(title)
        ws.sheet_view.showGridLines = False
        headers = list(frame.columns)
        for col, name in enumerate(headers, 1):
            cell = ws.cell(1, col, name)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(vertical="center")
        for r, row in enumerate(frame.itertuples(index=False), 2):
            for c, value in enumerate(row, 1):
                cell = ws.cell(r, c, None if pd.isna(value) else value)
                cell.font = body
                cell.border = thin
                name = headers[c - 1]
                if name in formats:
                    cell.number_format = formats[name]
                    cell.alignment = right
                else:
                    cell.alignment = Alignment(vertical="center")
            ws.row_dimensions[r].height = 18
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(frame) + 1}"
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        ws.row_dimensions[1].height = 22
        for col, name in enumerate(headers, 1):
            width = 12
            if name in ("SKU", "处理", "品类", "价格带", "渠道"):
                width = 14
            if name in ("销售额", "库存成本", "期末库存"):
                width = 14
            ws.column_dimensions[get_column_letter(col)].width = width
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = "1:1"
        ws.page_setup.horizontalCentered = True
        ws.sheet_view.zoomScale = 110
        ws.oddHeader.left.text = title
        ws.oddFooter.left.text = "数据按经营结构生成。指标口径见说明。"
        ws.oddFooter.right.text = "第 &P 页"
        ws.page_margins.left = 0.5
        ws.page_margins.right = 0.5
        ws.page_margins.top = 0.7
        ws.page_margins.bottom = 0.6

    priority = work[work["处理"] != "常规"].copy()
    priority["序"] = priority["处理"].map({"停止补货": 0, "收紧补货": 1})
    priority = priority.sort_values(["序", "inventory_cost"], ascending=[True, False])
    priority_out = priority.rename(
        columns={
            "sku_id": "SKU",
            "category": "品类",
            "price_band": "价格带",
            "channel": "渠道",
            "sales_units": "销量",
            "sales_value": "销售额",
            "gross_margin": "毛利率",
            "ending_inventory_units": "期末库存",
            "inventory_cost": "库存成本",
            "turnover_days": "周转天数",
            "sell_through": "售罄率",
        }
    )[
        ["处理", "SKU", "品类", "价格带", "渠道", "销量", "销售额", "毛利率", "期末库存", "库存成本", "周转天数", "售罄率"]
    ]
    write_sheet(
        "优先名单",
        priority_out,
        {"销量": "#,##0", "销售额": "#,##0", "毛利率": "0.0%", "期末库存": "#,##0", "库存成本": "#,##0", "周转天数": "0", "售罄率": "0.0%"},
    )

    def grouped(col: str, label: str) -> pd.DataFrame:
        rows = []
        for name, sub in df.groupby(col):
            sales = float(sub["sales_value"].sum())
            inv = float(sub["inventory_cost"].sum())
            units = float(sub["sales_units"].sum())
            stock = float(sub["ending_inventory_units"].sum())
            rows.append(
                {
                    label: name,
                    "SKU": int(len(sub)),
                    "销售额占比": sales / total_sales,
                    "库存成本": inv,
                    "库存成本占比": inv / total_inv,
                    "配比库存成本": sales / total_sales * total_inv,
                    "多占库存成本": inv - sales / total_sales * total_inv,
                    "周转天数中位数": float(sub["turnover_days"].median()),
                    "售罄率": units / (units + stock),
                    "毛利率": float(sub["gross_profit"].sum() / sales),
                }
            )
        return pd.DataFrame(rows)

    summary_formats = {
        "SKU": "0",
        "销售额占比": "0.0%",
        "库存成本": "#,##0",
        "库存成本占比": "0.0%",
        "配比库存成本": "#,##0",
        "多占库存成本": "#,##0",
        "周转天数中位数": "0",
        "售罄率": "0.0%",
        "毛利率": "0.0%",
        "占比差_百分点": "0.00",
    }
    channel_tbl = grouped("channel", "渠道")
    band_order = {"低端": 0, "中端": 1, "高端": 2}
    band_tbl = grouped("price_band", "价格带")
    band_tbl["_序"] = band_tbl["价格带"].map(band_order)
    band_tbl = band_tbl.sort_values("_序").drop(columns="_序")
    cat_tbl = grouped("category", "品类").sort_values("销售额占比", ascending=False)
    cat_tbl["占比差_百分点"] = (cat_tbl["库存成本占比"] - cat_tbl["销售额占比"]) * 100

    ws = wb.create_sheet("汇总", 1)
    ws.sheet_view.showGridLines = False
    cursor = 1

    def paste(subtitle: str, frame: pd.DataFrame) -> None:
        nonlocal cursor
        ws.cell(cursor, 1, subtitle).font = Font(name="Calibri", bold=True, size=13, color=ink)
        cursor += 1
        headers = list(frame.columns)
        for col, name in enumerate(headers, 1):
            cell = ws.cell(cursor, col, "占比差（个百分点）" if name == "占比差_百分点" else name)
            cell.fill = header_fill
            cell.font = header_font
        header_row = cursor
        cursor += 1
        for row in frame.itertuples(index=False):
            for col, value in enumerate(row, 1):
                cell = ws.cell(cursor, col, value)
                cell.font = body
                cell.border = thin
                name = headers[col - 1]
                if name in summary_formats:
                    cell.number_format = summary_formats[name]
            cursor += 1
        ws.auto_filter.ref = f"A{header_row}:{get_column_letter(len(headers))}{cursor - 1}"
        cursor += 2

    paste("渠道。多占库存成本为负，表示该渠道库存成本占比低于销售额占比。", channel_tbl)
    # only one autofilter per sheet; the channel filter is the useful one. Clear later filters by keeping the last.
    paste("价格带", band_tbl.drop(columns=[], errors="ignore"))
    paste("品类", cat_tbl)
    ws.freeze_panes = "A3"
    for col in range(1, 12):
        ws.column_dimensions[get_column_letter(col)].width = 16
    ws.column_dimensions["A"].width = 18
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:2"
    ws.oddHeader.left.text = "汇总"
    ws.oddFooter.left.text = "配比库存成本 = 销售额占比 × 全店库存成本"
    ws.oddFooter.right.text = "第 &P 页"
    ws.page_margins.left = 0.5
    ws.page_margins.right = 0.5
    ws.page_margins.top = 0.7
    ws.page_margins.bottom = 0.6

    detail = work.rename(
        columns={
            "sku_id": "SKU",
            "category": "品类",
            "price_band": "价格带",
            "channel": "渠道",
            "unit_price": "成交价",
            "unit_cost": "单位成本",
            "单位毛利": "单位毛利",
            "sales_units": "销量",
            "sales_value": "销售额",
            "gross_margin": "毛利率",
            "ending_inventory_units": "期末库存",
            "inventory_cost": "库存成本",
            "turnover_days": "周转天数",
            "sell_through": "售罄率",
        }
    )[
        ["处理", "SKU", "品类", "价格带", "渠道", "成交价", "单位成本", "单位毛利", "销量", "销售额", "毛利率", "期末库存", "库存成本", "周转天数", "售罄率"]
    ].sort_values(["品类", "库存成本"], ascending=[True, False])
    write_sheet(
        "SKU明细",
        detail,
        {
            "成交价": "#,##0.0",
            "单位成本": "#,##0.0",
            "单位毛利": "#,##0.0",
            "销量": "#,##0",
            "销售额": "#,##0",
            "毛利率": "0.0%",
            "期末库存": "#,##0",
            "库存成本": "#,##0",
            "周转天数": "0",
            "售罄率": "0.0%",
        },
    )

    for ws in wb.worksheets:
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.oddFooter.center.text = ""
    cover.sheet_view.showGridLines = False
    wb.save(OUT / "data" / "库存健康度.xlsx")


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    head = "| " + " | ".join(headers) + " |"
    sep = "| " + " | ".join("---" for _ in headers) + " |"
    body = "\n".join("| " + " | ".join(r) + " |" for r in rows)
    return "\n".join([head, sep, body])


def write_docs(df: pd.DataFrame, summary: dict) -> None:
    p_slow = summary["priority"]["高销量低周转"]
    p_heavy = summary["priority"]["低销量高库存"]
    channels = {r["channel"]: r for r in summary["by_channel"]}
    total_inv = float(summary["inventory_cost"])
    offline_inv = float(df.loc[df["channel"] == "线下", "inventory_cost"].sum())
    offline_matched = channels["线下"]["sales_value_share"] * total_inv
    offline_excess = offline_inv - offline_matched
    heavy_off = df[(df["priority_flag"] == "低销量高库存") & (df["channel"] == "线下")]
    slow_off = df[(df["priority_flag"] == "高销量低周转") & (df["channel"] == "线下")]
    max_gap_pp = max(abs(r["inventory_cost_share"] - r["sales_value_share"]) for r in summary["by_category"]) * 100
    bands = {r["price_band"]: r for r in summary["by_price_band"]}
    top_cats = summary["by_category"][:2]
    top_names = "、".join(r["category"] for r in top_cats)
    top_share = sum(r["sales_value_share"] for r in top_cats)

    # Inventory heavier than sales: categories where inv share exceeds sales value share by > 3pp
    imbalance = [
        r
        for r in summary["by_category"]
        if r["inventory_cost_share"] - r["sales_value_share"] >= 0.03
    ]
    imbalance_txt = "、".join(
        f"{r['category']}（销售 {pct(r['sales_value_share'])}，库存成本 {pct(r['inventory_cost_share'])}）" for r in imbalance
    ) or "没有品类的库存成本占比明显高于销售额占比"

    cat_rows = []
    for r in summary["by_category"]:
        cat_rows.append(
            [
                r["category"],
                str(r["sku_count"]),
                pct(r["sales_value_share"]),
                pct(r["gross_margin"]),
                f"{r['median_turnover_days']:.0f}",
                pct(r["inventory_cost_share"]),
                pct(r["sell_through"]),
            ]
        )
    band_rows = []
    for name in ["低端", "中端", "高端"]:
        r = bands[name]
        band_rows.append(
            [
                name,
                str(r["sku_count"]),
                pct(r["sales_value_share"]),
                pct(r["gross_profit_share"]),
                pct(r["gross_margin"]),
                f"{r['median_turnover_days']:.0f}",
                pct(r["inventory_cost_share"]),
            ]
        )
    ch_rows = []
    for name in ["线上", "线下"]:
        r = channels[name]
        ch_rows.append(
            [
                name,
                str(r["sku_count"]),
                pct(r["sales_value_share"]),
                f"{r['median_turnover_days']:.0f}",
                pct(r["sell_through"]),
                pct(r["inventory_cost_share"]),
                pct(r["gross_margin"]),
            ]
        )

    def example_rows(records: list[dict]) -> list[list[str]]:
        rows = []
        for r in records[:5]:
            rows.append(
                [
                    r["sku_id"],
                    r["category"],
                    r["price_band"],
                    r["channel"],
                    f"{r['sales_units']:,}",
                    f"{r['ending_inventory_units']:,}",
                    f"{r['turnover_days']:.0f}",
                    money(r["inventory_cost"]),
                ]
            )
        return rows

    readme = f"""# 服饰品类销售结构与库存健康度评估

观察窗为连续 90 天，在售 SKU **{summary['sku_count']}** 个。销售额 **{money(summary['sales_value'])}**，毛利率 **{pct(summary['gross_margin'])}**，期末库存成本 **{money(summary['inventory_cost'])}**。周转天数中位数 **{summary['median_turnover_days']:.0f}** 天，件数售罄率 **{pct(summary['overall_sell_through'])}**。

## 结论

线下库存成本为 **{wan(offline_inv)}**。按销售额占比折算，对应库存成本为 **{wan(offline_matched)}**，实际高出 **{wan(offline_excess)}**。六个品类中，库存成本占比与销售额占比之差最大为 **{max_gap_pp:.1f}** 个百分点。各品类毛利率接近，原因是成本率按价格带设定，未按品类分别设定。

低销量高库存与高销量低周转两份名单用于确定处理顺序。名单内库存已计入相应渠道，不与上述差额重复加总。

1. 低销量高库存 SKU **{p_heavy['sku_count']}** 个，库存成本 **{wan(p_heavy['inventory_cost'])}**，销售额占比 **{pct(p_heavy['sales_value_share'])}**，周转天数中位数 **{p_heavy['median_turnover_days']:.0f}** 天。其中 **{len(heavy_off)}** 个为线下，库存成本 **{wan(float(heavy_off['inventory_cost'].sum()))}**。建议停止补货。
2. 高销量低周转 SKU **{p_slow['sku_count']}** 个，库存成本 **{wan(p_slow['inventory_cost'])}**，销售额占比 **{pct(p_slow['sales_value_share'])}**。其中 **{len(slow_off)}** 个为线下。建议收紧补货，不列入清仓。
3. 周转天数中位数线下为 **{channels['线下']['median_turnover_days']:.0f}** 天，线上为 **{channels['线上']['median_turnover_days']:.0f}** 天。两个渠道不宜使用同一补货天数。

高出的 **{wan(offline_excess)}** 为结构比较结果，不表示可通过清仓一次性回收等额现金。

## 材料

- [分析报告](ANALYSIS.md)
- [指标与规则](METHOD.md)
- [库存健康度工作簿](data/库存健康度.xlsx)
- [计算脚本](analysis.py)
- [SKU 明细](data/sku_metrics.csv)
- [优先处理名单](data/priority_skus.csv)

![销量与周转](charts/sales_vs_turnover.png)

## 数据说明

SKU 目录按服饰零售的品类、价格带和渠道结构生成，随机种子固定，可由脚本复现全部计算。该数据并非某一商家的经营抽取。表内不含退货、促销让价、在途库存和供应商交期。周转天数以期末库存除以日均销量计算，与财务周转率不同。
"""

    analysis = f"""# 服饰品类销售结构与库存健康度评估

## 分析目的

确定下一补货周期内应继续补货的 SKU，以及应停止补货或转入清仓的 SKU。判断依据为销量、库存占用和毛利。

## 范围

- 观察窗：连续 {PERIOD_DAYS} 天。
- 粒度：{summary['sku_count']} 个在售 SKU，覆盖连衣裙、针织、上衣、裤装、外套、半身裙。
- 每个 SKU 记录主销渠道（线上或线下）、价格带、成交价、单位成本、销量与期末库存。
- 目录按上述结构生成，随机种子固定。该数据并非某一商家的经营抽取。

## 结果总览

| 指标 | 数值 |
| --- | --- |
| SKU 数 | {summary['sku_count']} |
| 销量 | {summary['sales_units']:,} 件 |
| 销售额 | {money(summary['sales_value'])} |
| 毛利额 | {money(summary['gross_profit'])} |
| 毛利率 | {pct(summary['gross_margin'])} |
| 期末库存 | {summary['ending_inventory_units']:,} 件 |
| 期末库存成本 | {money(summary['inventory_cost'])} |
| 周转天数中位数 | {summary['median_turnover_days']:.0f} 天 |
| 件数售罄率 | {pct(summary['overall_sell_through'])} |

售罄率 = 观察窗销量 /（观察窗销量 + 期末库存）。周转天数 = 期末库存 / 日均销量。

## 品类

{md_table(["品类", "SKU", "销售额占比", "毛利率", "周转天数中位数", "库存成本占比", "售罄率"], cat_rows)}

{top_names}合计销售额占比 **{pct(top_share)}**。六个品类的库存成本占比与销售额占比之差最大为 **{max_gap_pp:.1f}** 个百分点，品类之间未形成需单独清仓的库存错配。各品类毛利率接近，原因是成本率按价格带设定。库存与销售的偏差主要出现在渠道。

![品类对比](charts/category_sales_vs_inventory.png)

## 价格带

{md_table(["价格带", "SKU", "销售额占比", "毛利额占比", "毛利率", "周转天数中位数", "库存成本占比"], band_rows)}

低端周转天数中位数为 **{bands['低端']['median_turnover_days']:.0f}** 天，毛利率 **{pct(bands['低端']['gross_margin'])}**。高端毛利率 **{pct(bands['高端']['gross_margin'])}**，周转天数中位数 **{bands['高端']['median_turnover_days']:.0f}** 天，库存成本占比 **{pct(bands['高端']['inventory_cost_share'])}**。中端销售额占比 **{pct(bands['中端']['sales_value_share'])}**，毛利额占比 **{pct(bands['中端']['gross_profit_share'])}**，为补货政策的主要区间。高端不宜套用低端的周转天数。

![价格带](charts/price_band_turn_and_margin.png)

## 渠道

{md_table(["渠道", "SKU", "销售额占比", "周转天数中位数", "售罄率", "库存成本占比", "毛利率"], ch_rows)}

线下 SKU 数少于线上。销售额占比 **{pct(channels['线下']['sales_value_share'])}**，库存成本 **{wan(offline_inv)}**，占全部库存成本的 **{pct(channels['线下']['inventory_cost_share'])}**。按销售额占比折算，线下库存成本应为 **{wan(offline_matched)}**，实际高出 **{wan(offline_excess)}**。线下件数售罄率低于线上 **{(channels['线上']['sell_through'] - channels['线下']['sell_through']) * 100:.1f}** 个百分点。若两个渠道使用同一补货天数，该差额将延续至下一周期。

![渠道](charts/channel_comparison.png)

## 优先处理的两类 SKU

比较在各品类内部进行，以免高价带因周转较慢、基础款因销量较高而被同一阈值划入名单。

- 高销量低周转：品类内销量位于前 30%，且周转天数高于该品类平均值。
- 低销量高库存：品类内销量位于后 30%，且库存件数占该品类库存的比例高于品类内均值。
- 同时符合两项条件的，归入低销量高库存。本数据中同时符合的 SKU 为 **{int(df['both_rules'].sum())}** 个。

| 名单 | SKU | 销售额占比 | 毛利额占比 | 库存成本 | 库存成本占比 | 周转天数中位数 |
| --- | --- | --- | --- | --- | --- | --- |
| 高销量低周转 | {p_slow['sku_count']} | {pct(p_slow['sales_value_share'])} | {pct(p_slow['gross_profit_share'])} | {wan(p_slow['inventory_cost'])} | {pct(p_slow['inventory_cost_share'])} | {p_slow['median_turnover_days']:.0f} |
| 低销量高库存 | {p_heavy['sku_count']} | {pct(p_heavy['sales_value_share'])} | {pct(p_heavy['gross_profit_share'])} | {wan(p_heavy['inventory_cost'])} | {pct(p_heavy['inventory_cost_share'])} | {p_heavy['median_turnover_days']:.0f} |
| 常规 | {summary['priority']['常规']['sku_count']} | {pct(summary['priority']['常规']['sales_value_share'])} | {pct(summary['priority']['常规']['gross_profit_share'])} | {wan(summary['priority']['常规']['inventory_cost'])} | {pct(summary['priority']['常规']['inventory_cost_share'])} | {summary['priority']['常规']['median_turnover_days']:.0f} |

![SKU 分布](charts/sales_vs_turnover.png)

高销量低周转 SKU 仍有销售，建议减少单次补货量，并核对在途库存及价格带的周转标准。低销量高库存 SKU 的销售贡献较低。其中 **{len(heavy_off)}** 个为线下，库存成本 **{wan(float(heavy_off['inventory_cost'].sum()))}**，已包含在线下高出的 **{wan(offline_excess)}** 之中。清仓折扣应按单位毛利分别确定，不宜对高毛利与低毛利尾货使用同一折扣。

库存成本最高的高销量低周转 SKU：

{md_table(["SKU", "品类", "价格带", "渠道", "销量", "期末库存", "周转天数", "库存成本"], example_rows(summary["high_slow_examples"]))}

库存成本最高的低销量高库存 SKU：

{md_table(["SKU", "品类", "价格带", "渠道", "销量", "期末库存", "周转天数", "库存成本"], example_rows(summary["low_heavy_examples"]))}

完整名单见 [priority_skus.csv](data/priority_skus.csv)。可筛选的工作簿见 [库存健康度.xlsx](data/库存健康度.xlsx)。

## 建议

1. 下一补货周期按渠道分别设定补货天数，线下先行调整。高出的 **{wan(offline_excess)}** 来自渠道配比，并非集中于单一品类。
2. 低销量高库存名单停止补货，观察 30 日售罄率与折扣率，不立即进行全场降价。该名单库存成本为 **{wan(p_heavy['inventory_cost'])}**，小于渠道差额。
3. 高销量低周转 SKU 维持在售，补货覆盖天数向品类中位数靠拢。线下不沿用线上天数。
4. 高端单独设定周转标准。若以低端周转天数考核高端，会将正常的库存深度计入滞销。
5. 周报列示名单内 SKU 数、库存成本、周转天数中位数和件数售罄率。常规款不列入该项周报。

## 使用限制

- 收紧补货不一定提高毛利。减少补货可能同时减少销售。
- 清仓不一定提高整体毛利。折扣降低单位毛利，其作用是收回资金。
- 本表不能说明线上渠道优于线下。数据不含流量、退货和门店面积。
- 当前库存不表示最优库存。数据不含交期、缺货损失和需求预测误差。

## 复现

```bash
python analysis.py
```

脚本重写 `data/`、`charts/` 及本报告。报告中的数字来自 `data/summary.json`。
"""

    method = f"""# 指标、规则与数据说明

## 观察窗

连续 {PERIOD_DAYS} 天。销量为窗内累计销量，库存为窗期末时点，不取窗内日均库存。

## 指标

| 指标 | 计算 | 边界 |
| --- | --- | --- |
| 销售额 | 销量 × 成交价 | 成交价已是本行记录的售价，未再拆促销 |
| 毛利额 | 销售额 − 销量 × 单位成本 | 不含物流、佣金、折扣追加和退货损耗 |
| 毛利率 | 毛利额 / 销售额 | 同上 |
| 库存成本 | 期末库存 × 单位成本 | 不含在途，不含跌价准备 |
| 周转天数 | 期末库存 /（销量 / {PERIOD_DAYS}） | 用期末库存代替平均库存，快进快出会被低估占用 |
| 售罄率 | 销量 /（销量 + 期末库存） | 按件数计算，不按金额计算 |
| 品类内销量分位 | 品类内销量的百分位排名 | 前 30% 指分位不低于 0.70 |

## 优先级

在每个品类内部计算，不在全店用同一条销量线。

- 高销量低周转：销量分位 ≥ 0.70，且周转天数 > 该品类平均周转天数。
- 低销量高库存：销量分位 ≤ 0.30，且该 SKU 库存件数 / 品类库存件数 > 品类内这一占比的均值。
- 同时命中时归入低销量高库存。

规则只确定处理顺序，不判断形成原因。

## 数据如何产生

`analysis.py` 以种子 `20261130` 生成 {summary['sku_count']} 个 SKU。品类规模、价格带中枢、成本率和渠道销量差异为设定的经营结构。各 SKU 的销量、价格、成本和周转在该结构上抽样，并使一部分线下 SKU 与高价 SKU 的周转更慢。分类结果均在抽样后计算，不预先指定名单。

报告中的占比可由 `data/sku_metrics.csv` 复核，不能外推为某一真实店铺的经营结果。

`data/库存健康度.xlsx` 由同一脚本生成，供筛选后提交业务部门。多占库存成本 = 该渠道库存成本 − 销售额占比 × 全部库存成本。生成工作簿需要 openpyxl。

## 未纳入的字段

退货、售后数量、促销让价、在途采购、供应商交期、渠道佣金、门店租金、缺货损失。上述项目一经纳入，周转天数和毛利率均需重算，名单可能变化。
"""

    (OUT / "README.md").write_text(readme, encoding="utf-8")
    (OUT / "ANALYSIS.md").write_text(analysis, encoding="utf-8")
    (OUT / "METHOD.md").write_text(method, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "data").mkdir(exist_ok=True)
    (OUT / "charts").mkdir(exist_ok=True)
    # Remove the earlier 10-row sample so it cannot contradict the full case.
    sample = OUT / "sample_sku_metrics.csv"
    if sample.exists():
        sample.unlink()

    df = enrich(build_catalog())
    summary = build_summary(df)

    export_cols = [
        "sku_id",
        "category",
        "price_band",
        "channel",
        "unit_price",
        "unit_cost",
        "sales_units",
        "ending_inventory_units",
        "observed_days",
        "sales_value",
        "cogs",
        "gross_profit",
        "gross_margin",
        "inventory_cost",
        "inventory_retail",
        "turnover_days",
        "sell_through",
        "weeks_of_supply",
        "sales_pct_in_category",
        "inventory_share_in_category",
        "priority_flag",
    ]
    df.sort_values(["priority_flag", "inventory_cost"], ascending=[True, False])[export_cols].to_csv(
        OUT / "data" / "sku_metrics.csv", index=False
    )
    priority = df[df["priority_flag"] != "常规"].sort_values(["priority_flag", "inventory_cost"], ascending=[True, False])
    priority[export_cols].to_csv(OUT / "data" / "priority_skus.csv", index=False)
    (OUT / "data" / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_charts(df)
    write_workbook(df)
    write_docs(df, summary)

    # Copy the generator into the case so the folder reproduces itself.
    script_src = Path(__file__).resolve()
    script_dst = OUT / "analysis.py"
    script_dst.write_text(script_src.read_text(encoding="utf-8"), encoding="utf-8")
    print(json.dumps({
        "sku": summary["sku_count"],
        "sales_value": round(summary["sales_value"]),
        "margin": round(summary["gross_margin"], 4),
        "slow": summary["priority"]["高销量低周转"]["sku_count"],
        "heavy": summary["priority"]["低销量高库存"]["sku_count"],
        "slow_inv": round(summary["priority"]["高销量低周转"]["inventory_cost_share"], 4),
        "heavy_sales": round(summary["priority"]["低销量高库存"]["sales_value_share"], 4),
        "heavy_inv": round(summary["priority"]["低销量高库存"]["inventory_cost_share"], 4),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
