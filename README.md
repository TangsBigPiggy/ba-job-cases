# Business Analytics Cases

两个围绕经营决策展开的商业分析案例。每个案例给出可复核的指标、明确的证据边界，以及可以直接进入运营讨论的建议。

## 案例

### 纽约市网约车市场增长质量与服务可靠性分析

基于 1.934 亿次完成行程，拆解 2026 年 5 月的行程增长与请求至上车时长变化，并给出优先排查的运营区域。包含双语 Dashboard、执行报告、指标定义与可复现脚本。

- [案例说明](01-uber-nyc/README.md)
- [English](01-uber-nyc/README_en.md)
- [中文 Dashboard](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-1)
- [English dashboard](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=en#page-1)
- [中文报告](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/reports/uber_nyc_growth_quality_report_zh.html)

[![看板](01-uber-nyc/assets/dashboard/dashboard-cover-zh.jpg)](01-uber-nyc/README.md)

### 服饰品类销售结构与库存健康度评估

90 天、390 个 SKU。销售额 4,968 万元，期末库存成本 1,232 万元。品类偏差最大 1.3 个百分点。线下库存成本比销售额占比多占 198.5 万元。停补名单 17 个 SKU、83.0 万元，已包含在渠道库存里，不能与这笔差额相加。

SKU 目录按服饰零售结构构造，随机种子固定，可用脚本复现。不是某一商家的经营抽取。业务侧可直接打开工作簿筛选。

- [案例说明](02-apparel-inventory/README.md)
- [完整分析](02-apparel-inventory/ANALYSIS.md)
- [业务工作簿](02-apparel-inventory/data/库存健康度.xlsx)
- [指标与规则](02-apparel-inventory/METHOD.md)
- [SKU 明细](02-apparel-inventory/data/sku_metrics.csv)
- [优先处理名单](02-apparel-inventory/data/priority_skus.csv)

![销量与周转](02-apparel-inventory/charts/sales_vs_turnover.png)
