# 化妆品跨境合规数据（欧盟 CosIng / 美国 FDA / 中国 IECIC）

本目录是**本地 Python 数据处理脚本**，从官方公开入口采集化妆品成分与合规相关数据，写入本云电脑，不建网站、不建 Git 仓库。

MVP 范围：护肤品场景下的「中国成分表（INCI/中文名）→ 欧盟规则核对 + 美国宣称风险（警告信）」。
**不做**口服保健品药典，**不扩展** PubMed。

## 重要声明（必须阅读）

- **CosIng 仅供参考，没有法律效力。** 能否使用某种物质、在何种条件下使用，只以欧盟官方公报中的《化妆品法规》(EC) No 1223/2009 及其附件为准。成分被收入 CosIng 成分清单**不等于**获准使用。
- **中国《已使用化妆品原料目录》（IECIC）是已使用原料的客观收录，不是安全评价，也不是使用许可。** 若原料同时属于禁用、限用或准用管理，须遵守《化妆品安全技术规范》等强制性要求。
- **FDA 警告信**描述的问题，事后可能已被企业整改或被后续函件改变状态，不能单独当成当前执法结论。
- **MoCRA** 设施注册与产品上市清单的逐条微观数据目前**没有**官方公开批量下载；本项目只保存官方说明页和已公布的汇总指标。

讨论里“CosIng 可直接导出现行及历史成分表 CSV”的说法已核对：**附件 II–VI 的官方 CSV/XLS/PDF 导出是存在的**（由 CosIng 2.0 公开 API 按需生成，不是旧版静态 `COSING_*_v2.xls` 文件）。**全量成分清单（Inventory of Ingredients）当前没有公开的无认证 CSV 批量导出**（相关 `/api/cosmetics/export-csv` 返回 401，本脚本不会尝试登录或绕过认证），改为使用 CosIng 官网前端配置里公布的官方检索 API 分页获取。

## 官方数据源（已核验）

| 来源 | 入口 | 采集方式 |
| --- | --- | --- |
| 欧盟 CosIng 附件 II–VI | `https://api.tech.ec.europa.eu/cosing20/1.0/api/annexes/{II–VI}/export-csv`（以及 export-xls、export-pdf） | 官方批量导出，无需登录 |
| 欧盟 CosIng 成分/物质检索 | `https://webgate.ec.europa.eu/es/search-api/rest/search`（API 地址与公钥来自官网 `assets/env-json-config.json`） | 官方检索 API，按 `itemType=ingredient/substance` 分页；实测单页上限 200 条，可翻过界面“只显示前 1 万条”的展示限制，结果会再按官方 reference 去重 |
| 美国 FDA 警告信 | 警告信检索工具页及其 DataTables AJAX、官方 XLSX 导出 | 先打开公开页面再取官方接口；**遵守 robots.txt 的 Crawl-delay: 30 秒**；不访问被禁止的 `/search/`。**本次首批**：官方 XLSX 导出实测上限 1,000 行（检索工具页曾显示 3,824）；完整 AJAX 索引与再次导出在后半段返回 HTTP 401 软拦截，未再长时间重试，也没有信函正文。详见 `SUMMARY.md`。 |
| 美国 MoCRA | FDA 法规说明页、注册/上市说明页、官方汇总指标 PDF、国会 enrolled 法案 PDF | 仅公开文件。设施/产品上市微观数据没有公开批量下载。部分指导页本次被 401 软拦截，已在 manifest 中记录。 |
| 中国 IECIC 目录Ⅰ静态表 | 国家药监局 2025 年第 61 号公告附件 XLSX（`nmpa.gov.cn/.../1750750503864012033.xlsx`） | 官方附件，为公告时点快照 |
| 中国 IECIC 动态查询 | 中检院信息中心查询页 `hzpsys.nidc.org.cn/hzpGS/ysyhzpylmla`（目录Ⅰ）与 `.../ysyhzpylmlb`（目录Ⅱ），及页面使用的 `queryYsyhzpylmlA/B` | 药监局公告指定的公开查询渠道；动态更新比 2025-06 附件新 |

## 如何运行

在本目录下：

```bash
python3 -m pip install -r requirements.txt
python3 crawl.py                 # 采集全部来源并标准化
python3 crawl.py --source cosing # 只跑欧盟
python3 crawl.py --source nmpa
python3 crawl.py --source fda    # 警告信正文仅下载与 cosmetics 相关的条目；索引是全量。FDA 请求间隔 30 秒，耗时较长
python3 crawl.py --parse-only    # 只根据已下载的 raw 重新生成 standardized 文件
python3 extract_pdf_text.py      # 把已下载的官方 PDF 本地转成 UTF-8 文本（不访问网络、不删原件；默认识别已校验文本则不覆盖）
python3 extract_pdf_text.py --force
python3 fetch_fda_letter_bodies.py          # 默认：若已记录 FDA 访问限制则不再发请求
python3 fetch_fda_letter_bodies.py --probe-once  # 仅一次探测官方警告信页是否已恢复；若仍受限则停止
python3 -m unittest tests/test_parse_dedup.py tests/test_pdf_text.py
```

脚本可重复运行：相同 URL/参数会走本地缓存，不重复打官方站；标准化结果按主键去重，再跑一遍应得到相同条数。已命中 HTTP 401 软拦截并写入缓存的 FDA 地址，直接重跑不会自动恢复，也不应长时间重试。

本次已验证首批的真实条数、文件大小、测试和源缺口写在同目录的 **[SUMMARY.md](SUMMARY.md)**（时区 Asia/Shanghai，UTC+8）。标准化于 2026-11-25 04:09 完成，核心结果：

- CosIng 附件 II–VI：2,385 条（与官方 CSV 行数一致）
- CosIng 成分 33,642 / 官方报告 33,658；物质 2,385 / 官方报告 2,389；合计 36,027
- IECIC：目录Ⅰ快照 8,985 + NIDC 目录Ⅰ 8,986 + 目录Ⅱ 12，并列合计 17,983
- FDA 警告信：官方 XLSX 1,000 行（非全量），关键词含 cosmetic 的 13 行，正文 0 篇
- 采集阶段单元测试 6/6 通过，加上 PDF 转写测试后共 16/16 通过；`python3 crawl.py --parse-only` 连续两次条数相同
- 数据总量约 762 MiB，低于 2 GiB 预算
- 2026-11-25 10:06–10:07（Asia/Shanghai）已将目录内 12 份真实官方 PDF 转为文字：成功 12、失败 0、待 OCR 0、排除错误页 1（缓存中指标 PDF 地址的 401 HTML，不是 PDF）。文本与索引在 `data/processed/pdf_text/`，详见 `SUMMARY.md`。本次**没有**抓取 CROSS。
- 2026-11-25 17:26–17:28 Europe/Istanbul（UTC+3；即 22:26–22:28 Asia/Shanghai）尝试补抓 FDA 警告信正文：**新增正文 0 篇**。对官方列表页与 robots 中的 sitemap 各做了一次当前探测后，被重定向到 `apology_objects/abuse-detection-apology.html`（HTTP 404，正文 `Not found\n`），该路已停止，没有换 IP/镜像、也没有继续请求函件页。详见 `SUMMARY.md` 与 `data/processed/fda_letter_body_coverage.json`。

## 产出目录

- `data/raw/` 原始官方文件（CSV/XLS/XLSX/PDF/HTML/JSON 分页）
- `data/cache/` 请求缓存（含状态码、hash、抓取时间）
- `data/processed/` 标准化 `jsonl`、`csv` 和 `cosmetics.sqlite`
- `data/processed/pdf_text/` 已下载官方 PDF 的本地转写（独立 UTF-8 txt、页分隔、来源映射）；索引为 `pdf_text_index.jsonl` 与 `pdf_text_index.csv`
- `data/raw/fda/discovery/` 与 `data/processed/fda_letter_body_coverage.json`：警告信正文补抓的探测记录、访问限制和公开索引中发现但**未检索保存**的函件 URL（未写入 `official_item_url`）
- `data/manifest.json` 每个文件的来源 URL、大小、SHA-256、记录数、时间、失败与阻止项、范围说明
- `logs/crawl.log` 运行日志
- `SUMMARY.md` 本次首批实际跑出来的条数、体积、覆盖、命令、测试和缺口（请以该文件为准）

缺失字段保持空值，不补写、不臆造浓度或法规结论。

## 合规采集约定

- 遵守 robots.txt；FDA 默认间隔 30 秒。
- 对 429/5xx 退避重试；支持断点（checkpoint）和去重。
- 不绕过访问阻挡、付费墙或注册登录，不代发消息。
- 磁盘预算不超过 2 GB。
- 对已确认的访问阻挡（例如 FDA 的 HTTP 401 软拦截）只记录阻碍，不绕过、不长时间反复探测。


## 官方条目原文链接（2026-11-25）

CosIng 清单 36,027 条已按 `substance_id` 补上官方详情页 `https://ec.europa.eu/growth/tools-databases/cosing/details/{id}`。附录表在 annex+ref 唯一对应一种物质时同样补上（2,364/2,385）。IECIC 与 FDA 警告信导出没有已验证的稳定条目页，未写入猜测链接。原清单/文件级 `source_url` 保留。
