# 纽约市网约车市场增长质量与服务可靠性分析

[English](README_en.md)

观察期为 2025 年 5 月至 2026 年 5 月，完成行程 1.934 亿次。数据来自纽约市出租车与豪华车委员会公开行程记录，加工使用 Python 与 DuckDB。

## 分析目的

比较 2026 年 5 月与 2025 年 5 月的完成行程及请求至上车时长，判断行程增长是否伴随服务时长上升，并确定应优先核查的上车区域。

完成行程对应经营口径中的单量，请求至上车时长对应履约时效，分区排序对应区域核查清单。

## 主要结果

2026 年 5 月完成行程 1,535 万次，同比增长 2.1%。平均请求至上车时长 5.49 分钟，上升 8.8%；P90 为 10.44 分钟，上升 16.9%。

全市平均时长增加 0.442 分钟。其中，行政区内部变化为 0.449 分钟，地理结构变化为 −0.008 分钟，两项之和与观测值一致。曼哈顿与布鲁克林的新增行程相当于全市净增的 100.7%，其余行政区的减少抵消了部分增量。五个行政区的平均时长均上升。

23 个出租分区同时满足两项条件：完成行程不低于第 75 百分位，平均请求至上车时长高于全市。上述分区覆盖 299 万次行程，占当月 19.5%。拉瓜迪亚机场与肯尼迪机场的超额时长合计 127.5 万分钟，居各分区之首。该指标用于区域排序，不折算为乘客损失金额。凌晨 3 时的平均时长同比上升 18.5%，为各小时最高。

公开记录仅表明行程增长与服务时长上升同时出现，不足以判断因果关系。

[中文看板](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-1) · [中文报告](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/reports/uber_nyc_growth_quality_report_zh.html) · [指标定义](docs/METRIC_DEFINITIONS_zh.md)

## 看板

看板共三页，中英文使用同一套汇总结果。

[![市场概览](assets/dashboard/dashboard-cover-zh.jpg)](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-1)

[![市场效率](assets/dashboard/dashboard-page-2-marketplace-efficiency-zh.jpg)](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-2)

[![增长质量与优先区域](assets/dashboard/dashboard-page-3-growth-quality-priorities-zh.jpg)](https://raw.githack.com/TangsBigPiggy/ba-job-cases/main/01-uber-nyc/dashboard/uber_nyc_final_dashboard.html?lang=zh#page-3)

## 建议

1. 优先核查机场候车、放行及上车流程，并将深夜至凌晨时段单独列示。
2. 对上述 23 个分区进行分区核查。在取得未服务请求、取消、司机在线时长及动态加价之前，不扩大全市范围的需求刺激。
3. 将 00:00–07:00 列为监控时窗，同时观察完成行程、平均时长与 P90。
4. 原因判断需补充上款所列四项内部数据。

## 口径与方法

| 项目 | 说明 |
| --- | --- |
| 取数 | 以 DuckDB 执行 SQL，保留 `hvfhs_license_num = 'HV0003'` 的完成行程。请求至上车时长按 `DATE_DIFF('second', request_datetime, pickup_datetime) / 60` 计算，仅纳入 0–60 分钟，分别汇总均值与 P90。看板使用该汇总结果。 |
| 拆解 | 全市时长变化分为行政区内部变化与地理结构变化，两项合计等于观测变化。 |
| 排序 | 完成行程处于第 75 百分位及以上、且平均时长高于全市的分区，按超额时长由高到低排列。该排序不证明司机供给不足。 |
| 产出 | 执行报告一份，看板三页。 |

指标定义、数据限制和复现步骤见 [指标定义](docs/METRIC_DEFINITIONS_zh.md)、[数据限制](docs/DATA_QUALITY_AND_CAVEATS_zh.md)、[复现](docs/REPRODUCTION_zh.md)。分区、日期和小时指标见 `data/processed/`。约 6 GB 的原始月度文件未纳入本仓库。

## 使用限制

以下判断超出本数据范围：行程增长导致时长上升；司机供给不足为时长上升的原因；基础车费与司机报酬之差为利润或平台抽成。
