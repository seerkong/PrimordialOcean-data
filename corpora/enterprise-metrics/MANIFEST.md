# 企业指标口径语料（合成）

由 PrimordialOcean 本体 P0 mission 生成，**不属于任何真实企业**，仅用于验证通用性。仓库外存放，不进入 git。

第一批导入目录：ecom、bi、finance、growth、cs、supply、ops、mgmt（不要导入 batch-2）。

| 现象 | 文档 |
| --- | --- |
| 同义不同名 | GMV / 成交额 / 交易总额；复购率 / 回购率；活跃用户数 / DAU；营业收入 / 营收；库存周转天数 / 周转天数 |
| 同名不同义（跨域） | 活跃用户数：增长（去重设备、自然日）vs 客服（咨询用户、自然月） |
| 同义不同时（口径版本） | GMV v1（2024）→ v2（2025）；订单履约率 v1 → v2（2025-07-01） |
| 多系统口径分歧 | 退款率：数据仓库（金额）vs BI 看板（订单数） |
| 事实更正 | 库存周转天数 2025-03-15 更正分母 |
| 只使用、不定义 | ops/weekly-review-2025w10.md、cs/monthly-report-2025-02.md、mgmt/board-summary-2025q1.md、ops/ambiguous-note.md |
| 域声明 | 带 `<!-- primordial-ocean-domain: … -->` 的文档声明域，其余需要推断 |

batch-2（P2 增量）：GMV v3 废止 v2；新同义词“日活”；财务域新同名异义“活跃用户数”；订单履约率 v2 更正；指标关系定义。
