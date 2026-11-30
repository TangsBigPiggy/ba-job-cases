# 纽约市网约车市场增长质量与服务可靠性分析

[English](README_en.md)

**1.934 亿次完成行程 · 13 个月 · 公共行程数据 · Python / DuckDB**

> 2026 年 5 月行程在增长。请求至上车时长有没有一起变差，运营应先看哪些区域？

本案例对应国内经营分析里的同一类问题：完成行程是单量，请求至上车时长是履约时效，23 个分区是要先排查的区域或门店。

## 结果

2026 年 5 月完成行程同比 **+2.1%**，至 **1,535 万次**。平均请求至上车时长 **+8.8%**，至 **5.49 分钟**；P90 **+16.9%**，至 **10.44 分钟**。

全市平均时长增加 **0.442 分钟**。拆开之后，行政区内部变化 **+0.449 分钟**，地理结构变化 **−0.008 分钟**，两项加总回到观测值。曼哈顿与布鲁克林的新增行程相当于全市净增的 **100.7%**，其余行政区的减少抵消了一部分。平均时长则在五个行政区都上升。

23 个分区同时满足高体量（完成行程位于第 75 百分位及以上）和慢于全市平均，覆盖 **299 万次**，占当月 **19.5%**。拉瓜迪亚与肯尼迪机场合计超出全市平均 **127.5 万分钟**，是这份名单里最大的一块。这是排序用的负担，不是乘客损失金额。凌晨 3 点的平均时长同比上升 **18.5%**，是各小时里最大的一档。

这是增长与服务时长的同向记录，不是因果结论。

[打开中文看板](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-1) · [中文执行报告](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/reports/uber_nyc_growth_quality_report_zh.html) · [指标定义](docs/METRIC_DEFINITIONS_zh.md)

## 看板

三页，中英文切换，数字与下面的表同一套。

[![市场概览](assets/dashboard/dashboard-cover-zh.jpg)](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-1)

[![市场效率](assets/dashboard/dashboard-page-2-marketplace-efficiency-zh.jpg)](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-2)

[![增长质量与优先区域](assets/dashboard/dashboard-page-3-growth-quality-priorities-zh.jpg)](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-3)

## 建议

- 先保机场的上车体验，再考虑刺激需求。深夜和凌晨的排队、放行、上车流程单独复盘。
- 23 个优先分区做局部排查。没有内部供需数据之前，不做全市范围的需求刺激。
- 把 00:00–07:00 设为监控时窗。完成行程、平均时长、P90 一起看，不单看单量。
- 要判断原因，需要未服务请求、取消、司机在线时长和动态加价。这四项不在公共数据里。

## 分析怎么做的

| 步骤 | 做法 |
| --- | --- |
| 指标 | DuckDB SQL 过滤 `hvfhs_license_num = 'HV0003'`。请求至上车时长 = `DATE_DIFF('second', request_datetime, pickup_datetime) / 60`，只保留 0–60 分钟，均值和 P90 分开聚合。看板读这次聚合的结果。 |
| 拆解 | 全市时长变化拆成行政区内部变化和地理结构变化，两项必须加总回到观测值。 |
| 排序 | 体量在第 75 百分位及以上，且平均时长高于全市。按超额时长负担排序。这是排查名单，不是供给不足的证明。 |
| 交付 | 一页执行报告，加一份不依赖外部脚本的三页看板。 |

口径、数据限制和复现命令分别在 [指标定义](docs/METRIC_DEFINITIONS_zh.md)、[数据限制](docs/DATA_QUALITY_AND_CAVEATS_zh.md)、[复现](docs/REPRODUCTION_zh.md)。加工后的分区、日期和小时指标在 `data/processed/`。原始约 6 GB 的月度文件不放进仓库。

## 不主张

- 增长导致了时长上升。
- 司机供给不足是原因。
- 基础车费和司机报酬的差额是利润或抽成。
