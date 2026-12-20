# 化妆品赛道首批采集结果（SUMMARY）

记录时区：**Asia/Shanghai（UTC+8）**。本文只报告本云电脑上实际跑出来的条数、体积、测试和源缺口，不把未拿到的数据写成已完成。

首批于 **2026-11-25 04:09** 收敛并完成标准化。用户授权范围为在云电脑上编写并运行爬虫（原授权：开始分别编写这几个赛道的爬虫并把数据抓到云电脑，次日查看）。本目录是本地 Python 脚本，**没有**建 Git 仓库或网站。

## 结论（先看这里）

已验证的首批足以支撑 MVP 的「中国成分表（INCI/中文名）→ 欧盟 CosIng 附件规则核对」：

- **欧盟 CosIng 附件 II–VI**：官方 CSV/XLS/PDF 全部拿到，标准化后 **2,385** 条（与五份官方 CSV 行数之和一致）。
- **欧盟 CosIng 成分/物质清单**：官方检索 API 去重后 **成分 33,642 / 官方报告 33,658（99.95%）**，**物质 2,385 / 官方报告 2,389（99.83%）**，合计标准化 **36,027** 条。
- **中国 IECIC**：国家药监局 2025 年第 61 号公告目录Ⅰ官方 XLSX **8,985** 行；中检院 NIDC 实时查询目录Ⅰ **8,986** 条、目录Ⅱ **12** 条（含 2026-11-17 新增的「杖藜（CHENOPODIUM GIGANTEUM）籽提取物」「羟乙基咪唑烷酮」）。标准化后三份来源并列保存，共 **17,983** 条，不去掉快照与实时之间的重复，以便对照。

**美国 FDA 警告信与部分 MoCRA 页面是首批的主要缺口**，不是“已采全”：

- 已保存：MoCRA 法规说明页、注册/上市说明页、国会 enrolled 法案 PDF（P.L. 117-328）、同一次任务早先成功下载的官方汇总指标 PDF、化妆品警告信说明页、警告信检索工具页 HTML。
- 警告信索引：官方 XLSX 导出实测 **上限 1,000 行**（不是检索工具页当时显示的 **3,824** 条全量）。后文用“cosmetic”关键词从这 1,000 行里筛出 **13** 条，**正文 0 篇**。这 13 条多数是 CDER 对药品 GMP 的函件，只是企业名称里带 Cosmetics，**不能当成完整的化妆品警告信集合**。
- 同一次任务后半段，对警告信检索工具的 DataTables AJAX、XLSX 再取、若干 MoCRA 指导页和指标 PDF 的再次请求，返回 **HTTP 401 软拦截**（约 5,327 字节的 “Page not found” HTML，并非登录墙）。已记录在 `data/manifest.json` 的 `blocked`（8 条），**没有继续长时间重试**。设施/产品上市逐条微观数据官方本身未作为公开批量数据集发布。

磁盘用量约 **762 MiB**（精确见下表），低于 2 GiB 预算。

## 真实记录数

| 数据集 | 原始/官方计数 | 标准化条数 | 说明 |
| --- | ---: | ---: | --- |
| CosIng 附件 II（禁用） | 1,758 | 1,758 | 官方 CSV，文件生成日 24/11/2026，Last update 13/11/2026 |
| CosIng 附件 III（限用） | 381 | 381 | 同上 |
| CosIng 附件 IV（准用着色剂） | 154 | 154 | 同上 |
| CosIng 附件 V（准用防腐剂） | 58 | 58 | 同上 |
| CosIng 附件 VI（准用紫外线过滤剂） | 34 | 34 | 同上 |
| CosIng 附件合计 | 2,385 | **2,385** | 标准化按 annex+编号+名称+CAS 去重后与官方行数相同 |
| CosIng 成分 inventory | 官方报告 33,658；去重实收 33,642 | 33,642 | 全量无过滤检索在第 51 页触发 1 万条上限，后按 INCI 前缀分区补全；仍缺 16 条（0.05%） |
| CosIng 物质 substance | 官方报告 2,389；去重实收 2,385 | 2,385 | 未触达 1 万上限；仍缺 4 条 |
| CosIng inventory 合计 | — | **36,027** | 成分+物质，类型间无主键碰撞 |
| IECIC 目录Ⅰ（药监局 2025 年第 61 号 XLSX 快照） | 8,985 | 8,985 | `nmpa.gov.cn/.../1750750503864012033.xlsx` |
| IECIC 目录Ⅰ（NIDC 实时查询） | 8,986 | 8,986 | `queryYsyhzpylmlA`，成功码为字符串 `"2000"` |
| IECIC 目录Ⅱ（NIDC 实时查询） | 12 | 12 | `queryYsyhzpylmlB`，含 2026-11-17 两条新收录 |
| IECIC 合计（三份来源并列） | 17,983 | **17,983** | 快照与实时目录Ⅰ会有大量同名重复，这是有意保留 |
| FDA 警告信官方 XLSX 导出 | 1,000（有上限，非全量） | **1,000** | 检索工具页曾显示 3,824；本导出 Posted Date 范围为 2022-01-06 至 2024-06-11 |
| 其中关键词含 cosmetic | 13 | 13 | 见下方名单；**无正文、无信函 URL** |
| SQLite 表 | 4 | 4 | `cosing_annex` / `cosing_inventory` / `iecic` / `fda_warning_letters` |

### 关键词筛出的 13 条（官方 XLSX，非完整化妆品函件集）

| 企业名称 | Letter Issue Date | Subject | Issuing Office |
| --- | --- | --- | --- |
| Tropicosmeticos SA de CV | 08/10/2021 | Finished Pharmaceuticals/Unapproved New Drug/Misbranded | Center for Drug Evaluation and Research |
| GuangZhou YouXing Cosmetic Co., Ltd | 09/30/2021 | CGMP/Finished Pharmaceuticals/Unapproved New Drug/Misbranded/Adulterated | CDER |
| DongBang Cosmetics Co., Ltd. | 10/22/2021 | CGMP/Finished Pharmaceuticals/Unapproved New Drug/Misbranded/Adulterated | CDER |
| Guangzhou Shiruoni Cosmetics Co., Ltd | 12/07/2021 | CGMP/Finished Pharmaceuticals/Adulterated/Misbranded | CDER |
| Seoul Cosmetics Co., Ltd. | 10/02/2023 | CGMP/Finished Pharmaceuticals/Unapproved New Drug/Misbranded/Adulterated | CDER |
| Handock Cosmetics Co., Ltd. | 10/04/2023 | CGMP/Finished Pharmaceuticals/Adulterated/Misbranded/Failure to Register/Unapproved New Drug | CDER |
| Cosmetic Specialty Labs, Inc. | 02/29/2024 | CGMP/Finished Pharmaceuticals/Adulterated | Division of Pharmaceutical Quality Operations II |
| Global Cosmetics Company Limited | 04/30/2024 | CGMP/Finished Pharmaceuticals/Adulterated | CDER |
| Zhejiang Qimei Cosmetics Co., Ltd. | 11/07/2024 | CGMP/Finished Pharmaceuticals/Adulterated | CDER |
| Sombra Cosmetics, Inc. | 12/18/2024 | CGMP/Finished Pharmaceuticals/Adulterated | CDER |
| Taizhou Jingshang Cosmetics Technology Co., Ltd. | 04/02/2025 | CGMP/Finished Pharmaceuticals/Adulterated | CDER |
| Patcos Cosmetics Pvt. Ltd. | 03/12/2026 | Finished Drug Products/Adulterated | CDER |
| Purolea Cosmetics Lab | 04/02/2026 | CGMP/Finished Pharmaceuticals/Adulterated/Unapproved New Drug | CDER |

## 文件大小（精确字节）

| 路径 | 字节 | 约合 |
| --- | ---: | ---: |
| `data/raw/cosing/` | 349,855,601 | 333.7 MiB |
| `data/raw/nmpa/` | 5,572,358 | 5.3 MiB |
| `data/raw/fda/` | 5,546,423 | 5.3 MiB |
| `data/raw/` 合计 | 360,974,382 | 344.3 MiB |
| `data/cache/`（2,072 个缓存文件） | 281,619,191 | 268.6 MiB |
| `data/processed/cosing_annex.jsonl` | 4,817,489 | |
| `data/processed/cosing_annex.csv` | 1,715,994 | |
| `data/processed/cosing_inventory.jsonl` | 74,580,555 | |
| `data/processed/cosing_inventory.csv` | 19,872,055 | |
| `data/processed/iecic.jsonl` | 12,145,431 | |
| `data/processed/iecic.csv` | 6,273,051 | |
| `data/processed/fda_warning_letters.jsonl` | 1,155,065 | |
| `data/processed/fda_warning_letters.csv` | 795,160 | |
| `data/processed/cosmetics.sqlite` | 34,607,104 | |
| `data/processed/` 合计 | 155,961,904 | 148.7 MiB |
| `data/` 合计（含 manifest、checkpoint） | 798,617,637 | 761.6 MiB |
| 本项目 `cosmetics/` 合计 | 799,145,586 | 762.1 MiB |
| 磁盘预算 | 2,147,483,648（2 GiB） | 已用约 37% |
| 云电脑当时剩余空间 | — | 约 92 GiB 可用 |

原始文件 1,051 个。FDA 恢复入库的官方文件（同一授权任务中更早的 HTTP 200，导入时没有再请求）：

- `data/raw/fda/warning-letters-official-export-capped-1000.xlsx` 53,193 字节，SHA-256 前缀 `cbdbbd6e8b36771e`，抓取时间 2026-11-25 03:23
- `data/raw/fda/mocra/mocra_registration_listing_metrics.pdf` 277,899 字节，前缀 `fa6ddee3a9e5ef08`，03:21
- `data/raw/fda/warning-letters-search-tool.html` 77,604 字节，03:21
- `data/raw/fda/mocra/warning-letters-related-cosmetics.html` 32,337 字节，约 03:18
- 来源说明见 `data/raw/fda/session_official_recovery_provenance.json`

已有的 MoCRA 说明页和国会 PDF：`mocra.html`、`mocra_registration_listing.html`、`BILLS-117hr2617enr.pdf`（约 3.90 MB）。

## 运行命令与测试

在 `/workspace/knowledge-crawler/cosmetics` 下：

```bash
python3 -m pip install -r requirements.txt
# 已执行过的采集（CosIng、NMPA 走缓存即可重跑；不要对已 401 的 FDA URL 长时间重试）
python3 crawl.py --source cosing --skip-parse
python3 crawl.py --source nmpa --skip-parse
# 标准化（可单独重跑，不访问网络）
python3 crawl.py --parse-only
python3 -m unittest tests/test_parse_dedup.py
```

实际验证：

- `python3 -m unittest tests/test_parse_dedup.py`：6 个测试全部通过，耗时 0.025 秒（2026-11-25 04:09，Asia/Shanghai）。覆盖附件 III 多行 CSV、附件去重、IECIC XLSX 解析、FDA 化妆品相关过滤、标准化流水线幂等。
- `python3 crawl.py --parse-only` 连续跑两遍，标准化条数完全相同：`cosing_annex=2385`，`cosing_inventory=36027`，`iecic=17983`，`fda_warning_letters=1000`，`sqlite_tables=4`。SQLite 四表行数与 JSONL 一致。`fetched_at` 会随标准化时间刷新，这是预期行为，不是条数变化。
- 采集阶段对已成功的 CosIng / NMPA / 早先 FDA 200 响应使用本地缓存，**没有为收敛首批而重新下载这些文件**。

## 源缺口与明确阻碍（不再长时间探测）

1. **FDA 警告信全量索引和正文未拿到。** 检索工具页曾报告 3,824 条；官方 XLSX 导出实测只有 1,000 行且日期覆盖不完整。完整索引用的 DataTables AJAX（`https://www.fda.gov/datatables/views/ajax`）以及对该 XLSX 的再次请求，在 2026-11-25 04:05–04:06（Asia/Shanghai）返回 HTTP 401 软拦截。未下载任何信函正文。缓存里已有这些 401 响应，直接重跑会命中缓存，不会自动恢复。
2. **部分 MoCRA 指导页被同一类 401 拦住**（未再试）：强制召回 Q&A、记录调取权限、化妆品 GMP 草案指导、FDA Voices 说明页。指标 PDF 和化妆品警告信说明页在同一次任务的更早请求中是 200，已按当时字节入库，并在 manifest 的 `blocked` 条目上注明后续 401 与恢复关系。
3. **MoCRA 设施注册/产品上市微观数据**：官方未作为公开批量数据集发布，不是抓取失败。
4. **CosIng 成分清单没有公开的无认证 CSV 导出**（`/api/cosmetics/export-csv` 返回 401，未尝试登录或绕过）。现有数据来自官网配置里公布的检索 API；因 1 万条检索上限，按 INCI 前缀分区后仍比报告总数少 16 条成分、4 条物质。可能是没有 INCI 名称、前缀分箱未覆盖，或报告总数含重复，未编造补齐。
5. **EUR-Lex 法规 PDF** 曾遇到 CloudFront WAF 质询，未采用。法律文本缺口存在：CosIng 附件表**不能**代替 (EC) No 1223/2009 官方公报。
6. **nmpa.gov.cn/hzhp/** 与 **nifdc.org.cn** 部分入口 TLS 握手失败（EOF）。因官方 XLSX、英文公告和 NIDC 查询 API 已成功，没有继续对这两处加压探测。
7. 清单或目录收录**不是**使用许可。FDA 警告信事后状态可能已变化。详见 README 声明。

`data/manifest.json` 现有 **0** 条有效 failures（此前 2 条 NMPA「api-code-2000:请求成功!」是把成功码误记为失败，已删除），**8** 条 FDA `blocked`（http-401-soft-block）保留。

## 建议查看顺序

1. 本文件与 `README.md`（声明、入口、运行方式）。
2. `data/processed/cosmetics.sqlite` 或对应 JSONL/CSV，做中国 INCI/中文名到欧盟附件的对照。
3. `data/manifest.json` 查看每个原始文件的 URL、大小、哈希、条数、阻止项。
4. 不要把 `fda_warning_letters.*` 的 1,000 行或其中 13 条当成美国化妆品警告信全量。
5. PDF 转写结果见下方专节，以及 `data/processed/pdf_text/`。
6. FDA 警告信正文补抓结果见下方专节（本次新增正文为 0，官方入口现为 abuse-detection 限制）。

## PDF 转文字（2026-11-25 10:06–10:07，Asia/Shanghai）

范围仅限本化妆品目录里**已经下载**的官方 PDF 的本地转写，使用 poppler `pdftotext` 25.03.0。**没有**抓取 CROSS，**没有**新增网络采集，**没有**删除或覆盖原 PDF，也**没有**建 Git 仓库。缓存里与 raw 重复的 PDF 副本未再转一遍。

### 计数

| 项目 | 数量 |
| --- | ---: |
| `data/raw/` 下清点到的 `.pdf` | 12 |
| 魔数为合法 `%PDF` 且成功抽出非空 UTF-8 文本 | **12** |
| 失败 | **0** |
| 待 OCR（文本为空或过稀） | **0** |
| 排除的错误文件 | **1** |
| 本机 OCR 工具（tesseract / ocrmypdf） | 未安装，且本次无需 OCR |

排除的 1 个错误文件是缓存里后来对同一指标 PDF 地址的 HTTP 401 软拦截页（5,327 字节 HTML，`<!DOCTYPE`，不是 PDF）：

`/workspace/knowledge-crawler/cosmetics/data/cache/www.fda.gov__media_186218_download__1edae89fde202824608ea3b7.bin`

对应 URL：`https://www.fda.gov/media/186218/download`。真正可用的官方指标 PDF 已在 `data/raw/fda/mocra/mocra_registration_listing_metrics.pdf`（277,899 字节，SHA-256 前缀 `fa6ddee3a9e5ef08`），并已转写。

### 文本与索引的准确路径

- 文本目录：`/workspace/knowledge-crawler/cosmetics/data/processed/pdf_text/`
- 索引 JSONL：`/workspace/knowledge-crawler/cosmetics/data/processed/pdf_text/pdf_text_index.jsonl`（13 行，含 12 份成功转写 + 1 份排除记录）
- 索引 CSV：`/workspace/knowledge-crawler/cosmetics/data/processed/pdf_text/pdf_text_index.csv`
- 本次运行摘要：`/workspace/knowledge-crawler/cosmetics/data/processed/pdf_text/pdf_text_run.json`
- 日志：`/workspace/knowledge-crawler/cosmetics/logs/pdf_text.log`

索引字段包括：原 PDF 路径、来源 URL、文本路径、页数、字符数、PDF/文本 SHA-256、状态。每份 txt 开头有来源映射元数据（标明不是官方 PDF 正文），正文用 `----- page N of M -----` 分页，原 PDF 保留不动。`pdf_text/` 合计 6,722,645 字节。

### 12 份已转写文件（抽查开头均为非空有效正文）

| 原 PDF | 页数 | 正文字符数 | 文本路径 | 抽查开头 |
| --- | ---: | ---: | --- | --- |
| `data/raw/cosing/CosIng_FO.pdf` | 19 | 35,040 | `data/processed/pdf_text/cosing/CosIng_FO.txt` | DG GROW DIGITAL SOLUTIONS / Guide to Consulting CosIng |
| `data/raw/cosing/annexes/COSING_Annex_II_v2.pdf` | 72 | 325,215 | `.../cosing/annexes/COSING_Annex_II_v2.txt` | File creation date: 24/11/2026 |
| `data/raw/cosing/annexes/COSING_Annex_III_v2.pdf` | 80 | 708,123 | `.../cosing/annexes/COSING_Annex_III_v2.txt` | File creation date: 24/11/2026 |
| `data/raw/cosing/annexes/COSING_Annex_IV_v2.pdf` | 12 | 83,681 | `.../cosing/annexes/COSING_Annex_IV_v2.txt` | File creation date: 24/11/2026 |
| `data/raw/cosing/annexes/COSING_Annex_V_v2.pdf` | 6 | 45,770 | `.../cosing/annexes/COSING_Annex_V_v2.txt` | File creation date: 24/11/2026 |
| `data/raw/cosing/annexes/COSING_Annex_VI_v2.pdf` | 6 | 40,258 | `.../cosing/annexes/COSING_Annex_VI_v2.txt` | File creation date: 24/11/2026 |
| `data/raw/cosing/annexes/COSING_Annexes.pdf` | 2 | 2,828 | `.../cosing/annexes/COSING_Annexes.txt` | List of Regulation Annexes / Preamble to Annexes II to VI |
| `data/raw/cosing/annexes/COSING_Functions.pdf` | 4 | 12,446 | `.../cosing/annexes/COSING_Functions.txt` | List of Functions |
| `data/raw/cosing/annexes/COSING_cosmetic_regulations.pdf` | 4 | 9,294 | `.../cosing/annexes/COSING_cosmetic_regulations.txt` | List of Regulations |
| `data/raw/cosing/annexes/COSING_other_regulations.pdf` | 1 | 1,186 | `.../cosing/annexes/COSING_other_regulations.txt` | List of Other Regulations |
| `data/raw/fda/mocra/BILLS-117hr2617enr.pdf` | 1,653 | 5,324,475 | `.../fda/mocra/BILLS-117hr2617enr.txt` | H. R. 2617 / One Hundred Seventeenth Congress |
| `data/raw/fda/mocra/mocra_registration_listing_metrics.pdf` | 4 | 7,460 | `.../fda/mocra/mocra_registration_listing_metrics.txt` | Domestic Registered Facilities by State/Territory |

说明：`BILLS-117hr2617enr.pdf` 是国会 enrolled 的整部 P.L. 117-328（1653 页），MoCRA 只是其中一节；转写覆盖整份官方 PDF，文本中可检索到 “Modernization of Cosmetics”。附件类 PDF 用 `-layout` 保留表格空位，第 1 页前部可能有较宽空白，但首条有效文本如上，并非空页。

### 重跑命令与验证

在 `/workspace/knowledge-crawler/cosmetics` 下：

```bash
python3 extract_pdf_text.py           # 默认不覆盖已校验可用的文本
python3 extract_pdf_text.py --force   # 仅在需要强制重抽时使用
python3 -m unittest tests/test_pdf_text.py tests/test_parse_dedup.py
```

实际验证（Asia/Shanghai）：

- 2026-11-25 10:06:27–10:06:30 首次抽出 12 份，状态均为 `ok`，每份非空，抽查开头如上。
- 紧接着 10:07:03–10:07:04 再跑一遍（不加 `--force`）：12 份均为 `ok_kept`（未覆写已校验文本），并补记上述 1 条排除的 401 错误页。原 12 个 PDF 仍在 `data/raw/`，魔数仍为 `%PDF`。
- `python3 -m unittest tests/test_pdf_text.py tests/test_parse_dedup.py`：16 个测试全部通过（含 PDF 魔数/错误页拒绝、页分隔、空文本标待 OCR、不覆写已校验文本）。


## 官方条目原文链接（2026-11-25 Asia/Shanghai）

- CosIng 清单：36,027 条新补官方详情路由；抽样 5 个 ID HTTP 200。该站是前端应用，源 HTML 不含物质名；官方模式与渲染页一致。
- CosIng 附录：2,364 条按唯一 substance_id 补链；21 条 annex+ref 不唯一，留空。
- IECIC 17,983 与警告信 1,000：仍只有目录/导出地址。警告信 XLSX 无函件 URL，不能从公司名稳定构造。

## FDA 警告信正文补抓（2026-11-25 17:26–17:28 Europe/Istanbul，UTC+3）

对应 Asia/Shanghai 时间为 **22:26–22:28**。本轮只补化妆品赛道的 FDA 警告信正文缺口，**没有**抓 CROSS，**没有**改其他语料，**没有**把未验证链接写入 `official_item_url` / `url_source`（CosIng 已补链接的 36,027 / 2,364 条保持原样；IECIC 与警告信表的这两个字段也未覆盖）。

### 计数

| 项目 | 数量 |
| --- | ---: |
| 新增已保存的官方函件正文（HTML/PDF + 干净 UTF-8） | **0** |
| 与已有官方 XLSX 1,000 行匹配且已入库正文 | **0** |
| 13 条 cosmetic 关键词候选中，公开索引出现且公司名+发函日期一致的官方样式 URL | 13 |
| 上述 13 条已向 fda.gov 抓取并验证的正文 | **0** |
| 明确为化妆品或膳食补充剂产品函件并已保存正文 | **0** |
| 本次新增 HTTP 请求 | 4（均向 www.fda.gov） |
| 本次新增磁盘 | 约 54 KiB（探测记录，远低于 300 MiB 上限） |

### 官方入口探测（各一次，随后停止该路）

遵守 robots.txt：`User-agent: *` 的 **Crawl-Delay: 30**，且 **Disallow: /search/**（未使用 FDA 站内搜索）。先前失败的入口只做了合理的一次当前探测，未循环重试。

| 时间（Asia/Shanghai） | URL | 结果 |
| --- | --- | --- |
| 22:26:45 | `https://www.fda.gov/robots.txt` | HTTP 200，2,505 字节，声明 `Sitemap: https://www.fda.gov/sitemap.xml` |
| 22:27:15 | `https://www.fda.gov/sitemap.xml` | 被重定向到 `https://www.fda.gov/apology_objects/abuse-detection-apology.html`，HTTP 404，正文 10 字节 `Not found\n` |
| 22:27:46 | 官方警告信检索工具页 | 同上，同一 10 字节正文，SHA-256 前缀 `493fda53120050f8` |
| 22:28:16 | 官方「与化妆品相关的警告信」说明页 | 同上 |

这是明确的 **abuse-detection / WAF 类访问限制**，不是普通缺页。已停止继续请求 www.fda.gov（包括那 13 条候选函件页）。没有换 IP 或主机镜像，没有用变形 URL 规避限制，没有登录 Data Dashboard API（该 API 需要申请凭证），也没有使用被 robots 禁止的 `/search/`。

同日前半段保存在 `data/raw/fda/warning-letters-search-tool.html` 的官方 200 页面里，可以读出检索工具首页的 10 条真实函件链接；主题分别为食品、药品 GMP、烟草、FSVP 等，**不属于**化妆品或膳食补充剂，按「非相关勿充数」未抓正文。

### 公开索引中看到、但未验证保存的 13 条候选 URL

路径：`/workspace/knowledge-crawler/cosmetics/data/raw/fda/discovery/discovered_letter_urls.jsonl`（及同目录 `.csv`）。公司名与 XLSX 发函日期能对上，但**不是**本次从官方站点成功 GET 并哈希的原件，因此没有写入主表的 `official_item_url`，也没有把搜索摘要当作正文入库。公开索引摘要还显示：这 13 家虽然公司名含 Cosmetic，函件本身多为 **CDER 成品药 / OTC（常见为免洗洗手液等）CGMP**，不宜计为「化妆品或膳食补充剂产品函件」覆盖。

### 仍存在的缺口

- 主库 `fda_warning_letters` 仍是 1,000 行官方 XLSX 导出（有上限，非全量 3,824），`body_text` 仍为 0，`official_item_url` 仍为 0。
- 13 条候选的官方样式 URL 已记下但未取回正文；当前主机访问官方列表/sitemap/（按政策也包括函件页）已被 abuse-detection 拦住。
- 没有可用的无登录官方批量函件 URL 清单：XLSX 不含链接；sitemap 入口当前不可用；仪表盘 Compliance Actions API 要注册登录。
- 真正以化妆品或膳食补充剂为主题的函件集合仍未建立。

### 重跑命令与路径

```bash
cd /workspace/knowledge-crawler/cosmetics
python3 fetch_fda_letter_bodies.py
# 仅当需要再做一次「限制是否解除」的官方页探测时：
python3 fetch_fda_letter_bodies.py --probe-once
```

默认命令在已记录限制时**不会**再向 FDA 发请求。不要循环探测。

- 限制与覆盖：`/workspace/knowledge-crawler/cosmetics/data/processed/fda_letter_body_coverage.json`
- 探测记录：`/workspace/knowledge-crawler/cosmetics/data/raw/fda/discovery/`（含 `robots.txt`、`access_restriction.json`、`discovery_log.jsonl`）
- 发现的 URL 清单：`.../discovery/discovered_letter_urls.jsonl` 与 `.csv`
- 主数据未改正文：`data/processed/fda_warning_letters.jsonl`、`.csv`、`data/processed/cosmetics.sqlite`
