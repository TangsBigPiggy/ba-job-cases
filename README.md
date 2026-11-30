# 商业分析案例

收录两项经营分析。各项均给出指标定义、计算过程、可复核结果及使用限制。

## 案例

### 纽约市网约车市场增长质量与服务可靠性分析

观察期为 2025 年 5 月至 2026 年 5 月，完成行程 1.934 亿次。比较 2026 年 5 月与上年同期的行程规模及请求至上车时长，并列出优先核查的上车区域。材料包括看板、执行报告、指标定义及复现脚本。

- [案例说明](01-uber-nyc/README.md)
- [English](01-uber-nyc/README_en.md)
- [中文看板](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-1)
- [英文看板](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=en#page-1)
- [中文报告](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/reports/uber_nyc_growth_quality_report_zh.html)

[![看板](01-uber-nyc/assets/dashboard/dashboard-cover-zh.jpg)](01-uber-nyc/README.md)

### 服饰品类销售结构与库存健康度评估

观察窗 90 天，SKU 390 个。销售额 4,968 万元，期末库存成本 1,232 万元。品类库存成本占比与销售额占比之差最大为 1.3 个百分点。线下库存成本高于其销售额占比所对应的水平 198.5 万元。低销量高库存 SKU 17 个，库存成本 83.0 万元，已计入渠道库存，不另计。

目录按服饰零售的品类、价格带和渠道结构生成，随机种子固定，可由脚本复现，并非某一商家的经营数据。

- [案例说明](02-apparel-inventory/README.md)
- [分析报告](02-apparel-inventory/ANALYSIS.md)
- [库存健康度工作簿](02-apparel-inventory/data/库存健康度.xlsx)
- [指标与规则](02-apparel-inventory/METHOD.md)
- [SKU 明细](02-apparel-inventory/data/sku_metrics.csv)
- [优先处理名单](02-apparel-inventory/data/priority_skus.csv)

![销量与周转](02-apparel-inventory/charts/sales_vs_turnover.png)
