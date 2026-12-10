# 指标口径 SOP

本工作台所有指标遵循统一口径，口径文件位于 semantic/metrics.json，数仓落地于 ads 层。

## 核心指标定义

GMV（成交总额）：支付事件的金额合计。金额 = 单价 × 数量，按「分」四舍五入后累加，避免浮点误差。多日聚合使用 SUM(gmv)。

UV（独立访客数）：统计周期内去重后的 user_id 数量。单日取 ads_trade_daily.uv。

PV（浏览量）：view 事件的计数，等价于 view_count。

支付转化率：pay_count / view_count，衡量浏览到支付的转化效率。

次日留存率：D 日活跃用户在 D+1 日仍活跃的比例，取 retention_d1.retention_rate。

复购率：支付次数大于等于 2 次的用户数 / 支付用户数，取 repurchase.repurchase_rate。

## 口径一致性要求

任何报表、看板或对外沟通必须引用 semantic/metrics.json 的口径，不得自行定义同名指标。

指标口径变更需要同时更新 metrics.json、catalog/assets.json 与本文档，并重新运行对账脚本确认 PASS。
