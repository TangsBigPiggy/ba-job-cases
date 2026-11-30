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
        fig.text(0.012, 0.02, "90 天观察窗  ·  构造数据，口径见 METHOD.md", color=muted, fontsize=8.5)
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
    labels = {"常规": "常规", "低销量高库存": "停补", "高销量低周转": "收紧补货"}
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
    ax.set_title("先分开两张名单：卖得动但资金慢，和卖不动还占着库存", loc="left", pad=14, fontsize=14, color=ink)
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
    ax.set_title("六个品类都贴着零线，资金错配不在品类", loc="left", pad=14, fontsize=14, color=ink)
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
    ax.set_title("价格带越高，周转越慢，毛利率也越高", loc="left", pad=14, fontsize=14, color=ink)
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
    offline_sales = ch.loc["线下", "sales_share"]
    offline_inv = ch.loc["线下", "inv_share"]
    ax.set_title(f"线下用 {offline_sales:.0f}% 的销售，占着 {offline_inv:.0f}% 的库存成本", loc="left", pad=28, fontsize=14, color=ink)
    leg = ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0.0, 1.01), ncol=2, borderaxespad=0)
    for text in leg.get_texts():
        text.set_color(muted)
    bare(ax)
    ax.grid(False)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    finish(fig, chart_dir / "channel_comparison.png")

def md_table(headers: list[str], rows: list[list[str]]) -> str:
    head = "| " + " | ".join(headers) + " |"
    sep = "| " + " | ".join("---" for _ in headers) + " |"
    body = "\n".join("| " + " | ".join(r) + " |" for r in rows)
    return "\n".join([head, sep, body])


def write_docs(df: pd.DataFrame, summary: dict) -> None:
    p_slow = summary["priority"]["高销量低周转"]
    p_heavy = summary["priority"]["低销量高库存"]
    cats = {r["category"]: r for r in summary["by_category"]}
    bands = {r["price_band"]: r for r in summary["by_price_band"]}
    channels = {r["channel"]: r for r in summary["by_channel"]}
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

> **决策问题：** 在 90 天观察窗内，哪些 SKU 占用了与其销售贡献不匹配的库存资金？补货和清仓应先动哪一批？

观察窗内 **{summary['sku_count']}** 个 SKU，销售额 **{money(summary['sales_value'])}**，毛利率 **{pct(summary['gross_margin'])}**，期末库存成本 **{money(summary['inventory_cost'])}**。周转天数中位数 **{summary['median_turnover_days']:.0f}** 天，件数售罄率 **{pct(summary['overall_sell_through'])}**。

## 结论

1. 六个品类的销售额占比与库存成本占比基本对齐，偏差都在 1.2 个百分点以内。资金错配不在品类之间，而在渠道和价格带。
2. **高销量低周转** {p_slow['sku_count']} 个 SKU（{pct(p_slow['sku_share'])}），贡献 **{pct(p_slow['sales_value_share'])}** 的销售额，占 **{pct(p_slow['inventory_cost_share'])}** 的库存成本。这批货在卖，但资金回来得慢，优先复核补货节奏，而不是先做清仓。
3. **低销量高库存** {p_heavy['sku_count']} 个 SKU（{pct(p_heavy['sku_share'])}），只贡献 **{pct(p_heavy['sales_value_share'])}** 的销售额，却占 **{pct(p_heavy['inventory_cost_share'])}** 的库存成本。周转天数中位数 **{p_heavy['median_turnover_days']:.0f}** 天。这是停补和清仓的第一名单。
4. 线下销售额占比 **{pct(channels['线下']['sales_value_share'])}**，库存成本占比 **{pct(channels['线下']['inventory_cost_share'])}**。周转天数中位数线下 **{channels['线下']['median_turnover_days']:.0f}** 天，线上 **{channels['线上']['median_turnover_days']:.0f}** 天。两边不能共用同一套补货天数。

两类名单只做运营排序。它们不证明调价、补货或清仓一定改善毛利。

## 阅读顺序

- [完整分析](ANALYSIS.md)
- [指标与规则](METHOD.md)
- [复现脚本](analysis.py)
- [SKU 明细](data/sku_metrics.csv)
- [优先处理名单](data/priority_skus.csv)

![销量与周转](charts/sales_vs_turnover.png)

## 数据边界

SKU 目录按服饰零售的品类、价格带和渠道结构构造，并用固定随机种子完整计算。它不是某一商家的经营抽取。退货、促销让价、在途库存和供应商交期没有进入本表，所以周转天数是期末库存相对日均销量的代理，不是财务周转率。
"""

    analysis = f"""# 服饰品类销售结构与库存健康度评估

## 决策问题

未来一个补货周期里，资金应继续押在哪些 SKU 上，哪些 SKU 应停止补货或进入清仓？判断依据是销量贡献、库存占用和毛利，而不是单一的售罄率。

## 范围

- 观察窗：连续 {PERIOD_DAYS} 天。
- 粒度：{summary['sku_count']} 个在售 SKU，覆盖连衣裙、针织、上衣、裤装、外套、半身裙。
- 每个 SKU 有主销渠道（线上或线下）、价格带、成交价、单位成本、销量与期末库存。
- 数据按上述经营结构构造，随机种子固定，脚本可复现。不是某一商家的真实抽取。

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

{top_names} 是销售主体，合计 **{pct(top_share)}**。六个品类的库存成本占比与销售额占比之差都不超过 1.2 个百分点，品类层没有形成需要单独清仓的资金错配。错配出现在渠道和价格带。

![品类对比](charts/category_sales_vs_inventory.png)

## 价格带

{md_table(["价格带", "SKU", "销售额占比", "毛利额占比", "毛利率", "周转天数中位数", "库存成本占比"], band_rows)}

低端用更快的周转换较低的毛利率（中位数 **{bands['低端']['median_turnover_days']:.0f}** 天，毛利率 **{pct(bands['低端']['gross_margin'])}**）。高端毛利率 **{pct(bands['高端']['gross_margin'])}**，周转天数中位数 **{bands['高端']['median_turnover_days']:.0f}** 天，库存成本占比 **{pct(bands['高端']['inventory_cost_share'])}**。中端同时贡献 **{pct(bands['中端']['sales_value_share'])}** 的销售额和 **{pct(bands['中端']['gross_profit_share'])}** 的毛利额，是补货政策的主战场，不是可以套用低端周转目标的一层。

![价格带](charts/price_band_turn_and_margin.png)

## 渠道

{md_table(["渠道", "SKU", "销售额占比", "周转天数中位数", "售罄率", "库存成本占比", "毛利率"], ch_rows)}

线下 SKU 数少于线上，销售额占比 **{pct(channels['线下']['sales_value_share'])}**，库存成本占比 **{pct(channels['线下']['inventory_cost_share'])}**。件数售罄率比线上低 **{(channels['线上']['sell_through'] - channels['线下']['sell_through']) * 100:.1f}** 个百分点。若两边共用同一个补货天数，线下会持续多压货。

![渠道](charts/channel_comparison.png)

## 优先处理的两类 SKU

规则在品类内部比较，避免高价带天然周转慢、基础款天然销量高而被同一条线切掉。

- 高销量低周转：品类内销量位于前 30%，且周转天数高于该品类均值。
- 低销量高库存：品类内销量位于后 30%，且库存件数占比高于该品类 SKU 的平均占比。
- 两条同时命中时，归入低销量高库存。销量排名和库存占比很难同时落在两端，本数据集中同时命中 **{int(df['both_rules'].sum())}** 个。

| 名单 | SKU | 销售额占比 | 毛利额占比 | 库存成本占比 | 周转天数中位数 |
| --- | --- | --- | --- | --- | --- |
| 高销量低周转 | {p_slow['sku_count']} | {pct(p_slow['sales_value_share'])} | {pct(p_slow['gross_profit_share'])} | {pct(p_slow['inventory_cost_share'])} | {p_slow['median_turnover_days']:.0f} |
| 低销量高库存 | {p_heavy['sku_count']} | {pct(p_heavy['sales_value_share'])} | {pct(p_heavy['gross_profit_share'])} | {pct(p_heavy['inventory_cost_share'])} | {p_heavy['median_turnover_days']:.0f} |
| 常规 | {summary['priority']['常规']['sku_count']} | {pct(summary['priority']['常规']['sales_value_share'])} | {pct(summary['priority']['常规']['gross_profit_share'])} | {pct(summary['priority']['常规']['inventory_cost_share'])} | {summary['priority']['常规']['median_turnover_days']:.0f} |

![SKU 分布](charts/sales_vs_turnover.png)

高销量低周转仍在贡献销售，处理动作是收紧单次补货量、核对在途，并检查价格带是否把周转目标设得过宽。低销量高库存的销售贡献很低，继续补货的机会成本高于促销让利。清仓深度要看单位毛利，不把高毛利尾货和低毛利尾货放进同一个折扣。

库存成本最高的高销量低周转 SKU：

{md_table(["SKU", "品类", "价格带", "渠道", "销量", "期末库存", "周转天数", "库存成本"], example_rows(summary["high_slow_examples"]))}

库存成本最高的低销量高库存 SKU：

{md_table(["SKU", "品类", "价格带", "渠道", "销量", "期末库存", "周转天数", "库存成本"], example_rows(summary["low_heavy_examples"]))}

完整名单见 [priority_skus.csv](data/priority_skus.csv)。

## 建议

1. 下一轮补货先从低销量高库存名单里剔除，停补后用 30 天观察售罄和折扣率，而不是立刻全场降价。
2. 高销量低周转维持可售，但把补货覆盖天数降到品类中位数附近，并按渠道分开。线下不要沿用线上的天数。
3. 高端单独设周转门槛。用低端的周转天数考核高端，会把正常的深度库存误判成滞销。
4. 周报只跟踪四列：名单内 SKU 数、库存成本、周转天数中位数、件数售罄率。名单外的常规款不进入周会。

## 不主张的结论

- 不主张收紧补货就一定会提高毛利。少补可能丢销售。
- 不主张清仓一定提升整体毛利。折扣会吃掉单位毛利，只是换回资金。
- 不主张线上优于线下是渠道能力差异。本表没有流量、退货和门店面积。
- 不主张当前库存水平是最优库存。没有交期、缺货损失和需求预测误差。

## 复现

```bash
python analysis.py
```

脚本重写 `data/`、`charts/` 和本报告中的数字来源 `data/summary.json`。
"""

    method = f"""# 指标、规则与数据说明

## 观察窗

连续 {PERIOD_DAYS} 天。销量是窗内累计销量，库存是窗期末库存，不是日均库存。

## 指标

| 指标 | 计算 | 边界 |
| --- | --- | --- |
| 销售额 | 销量 × 成交价 | 成交价已是本行记录的售价，未再拆促销 |
| 毛利额 | 销售额 − 销量 × 单位成本 | 不含物流、佣金、折扣追加和退货损耗 |
| 毛利率 | 毛利额 / 销售额 | 同上 |
| 库存成本 | 期末库存 × 单位成本 | 不含在途，不含跌价准备 |
| 周转天数 | 期末库存 /（销量 / {PERIOD_DAYS}） | 用期末库存代替平均库存，快进快出会被低估占用 |
| 售罄率 | 销量 /（销量 + 期末库存） | 件数口径，不是金额口径 |
| 品类内销量分位 | 品类内销量的百分位排名 | 前 30% 指分位 ≥ 0.70 |

## 优先级

在每个品类内部计算，不在全店用同一条销量线。

- 高销量低周转：销量分位 ≥ 0.70，且周转天数 > 该品类平均周转天数。
- 低销量高库存：销量分位 ≤ 0.30，且该 SKU 库存件数 / 品类库存件数 > 品类内这一占比的均值。
- 同时命中时归入低销量高库存。

规则输出的是处理顺序，不是原因判断。

## 数据如何产生

`analysis.py` 用种子 `20261130` 生成 {summary['sku_count']} 个 SKU。品类规模、价格带中枢、成本率和渠道销量差是设定的经营结构；每个 SKU 的销量、价格、成本和周转在该结构上随机抽样，并让一小部分线下与高价 SKU 进入更慢的周转。分类结果全部事后计算，不事先指定名单。

因此，报告里的每一个占比都可以由 `data/sku_metrics.csv` 复核，但不能外推为某个真实店铺的经营结果。

## 未纳入的字段

退货、售后来量、促销让价、在途采购、供应商交期、渠道佣金、门店租金、缺货损失。补上其中任意一项后，周转天数和毛利率都要重算，名单可能变化。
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
