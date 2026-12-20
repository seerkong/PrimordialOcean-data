# PrimordialOcean-data

[PrimordialOcean.cs](https://github.com/seerkong/PrimordialOcean.cs) 配套的独立测试语料与评测脚本仓库，与主代码仓库物理隔离，用于验证多垂类知识抽取、口径治理与多跳检索评测。

## 目录结构

```text
PrimordialOcean-data/
├── corpora/
│   ├── enterprise-metrics/     # 合成企业指标口径语料（27 份，跨版本口径变更与冲突用例，仓库内随附）
│   └── cosmetics-compliance/   # 公开法规整理示例语料（38 份，含结构化标记文件，仓库内随附）
├── eval/
│   ├── gold/
│   │   ├── metrics-concepts-gold.json    # 企业指标口径金标集
│   │   └── cosmetics-concepts-gold.json  # 合规示例金标集
│   └── scripts/                # 可移植离线检索 / 端到端评测脚本（零硬编码本机路径）
├── workspaces/                 # [gitignored] 本机运行期生成的嵌入式 PostgreSQL 工作区
├── catalogs/                   # [gitignored *.sqlite] 可选本地只读 SQLite 档案库
├── models/                     # [gitignored] 可选本机重排/嵌入模型权重
└── eval/reports/               # [gitignored] 本地评测输出与断点文件
```

> **第三方开源基准说明**：为尊重上游许可证并控制仓库体积，`EnterpriseRAG-Bench`、`MultiHop-RAG`、`DomainRAG`、`TRACE-OU-Bench`、`OntologyBench`、`Text2KGBench`、`OAEI` 等第三方基准语料与大型派生工作区均已在 `.gitignore` 中排除，**不采用 `git submodule`**，也不随本仓库分发。仓库在 [eval/benchmarks.json](eval/benchmarks.json) 锁定了各基准的上游地址、commit 与许可证信息，可按需通过 [eval/scripts/fetch_benchmarks.py](eval/scripts/fetch_benchmarks.py) 拉取到 `external-benchmarks/`（或用 `PRIMORDIAL_OCEAN_BENCHMARKS_DIR` 指向本机已有目录）：
>
> ```bash
> # 查看全部外部基准清单、锁定 commit 与上游许可证
> python3 eval/scripts/fetch_benchmarks.py --list
>
> # 按需拉取指定基准（例如 EnterpriseRAG-Bench 或 MultiHop-RAG）
> python3 eval/scripts/fetch_benchmarks.py enterprise-rag-bench multihop-rag
>
> # 拉取非商用或未声明协议的基准（需显式确认上游条款）
> python3 eval/scripts/fetch_benchmarks.py domainrag --accept-restricted
> ```

## 快速开始

假设本仓库与主代码仓库位于同一父目录（`../PrimordialOcean.cs`）：

### 1. 零 API Key 运行企业指标口径（结构化预抽 + 自动发布 + 只读检索）

```bash
mkdir -p workspaces/enterprise-metrics-pg

# 1) 零 LLM 结构化预抽 + 自动发布
dotnet run --project ../PrimordialOcean.cs/src/PrimordialOcean.Studio -- \
  extract-batch ./workspaces/enterprise-metrics-pg ./corpora/enterprise-metrics --structured-only

# 2) 启动对外只读检索与 MCP 服务（http://127.0.0.1:5182）
PRIMORDIAL_OCEAN_Bind=loopback \
PRIMORDIAL_OCEAN_Pack__Name="企业指标口径知识库" \
dotnet run --project ../PrimordialOcean.cs/src/PrimordialOcean.Web -- \
  ./corpora/enterprise-metrics ./workspaces/enterprise-metrics-pg 5182
```

### 2. 启动 Studio 抽卡与治理工作台（需配置 LLM Provider）

在 `../PrimordialOcean.cs` 中复制配置模板并填入你自己的 OpenAI 兼容或 Ollama 端点：

```bash
cp ../PrimordialOcean.cs/config/llm-providers.example.json ../PrimordialOcean.cs/config/llm-providers.json
```

然后直接启动（`Studio` 会自动探测 `config/llm-providers.json`，也可用 `PRIMORDIAL_OCEAN_MODEL_CONFIG` 或 `PRIMORDIAL_OCEAN_Model__BaseUrl/Name/ApiKey` 覆盖）：

```bash
dotnet run --project ../PrimordialOcean.cs/src/PrimordialOcean.Studio -- \
  ./corpora/enterprise-metrics ./workspaces/enterprise-metrics-pg 5183
```

### 3. 运行合规示例语料（可选挂载本地只读 SQLite 目录库）

```bash
mkdir -p workspaces/cosmetics-compliance-pg

# 如已在 catalogs/cosmetics.sqlite 构建本地目录库，可额外传入 PRIMORDIAL_OCEAN_Catalog__Database
PRIMORDIAL_OCEAN_Bind=loopback \
PRIMORDIAL_OCEAN_Pack__Name="合规示例知识库" \
dotnet run --project ../PrimordialOcean.cs/src/PrimordialOcean.Web -- \
  ./corpora/cosmetics-compliance ./workspaces/cosmetics-compliance-pg 5180
```

## 评测脚本配置约定（`eval/scripts/`）

所有评测脚本共享 [eval/scripts/_common.py](eval/scripts/_common.py) 解析路径与模型配置，支持以下环境变量覆盖：

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `PRIMORDIAL_OCEAN_DATA_DIR` | 本仓库根目录 | 数据目录根路径 |
| `PRIMORDIAL_OCEAN_CODE_DIR` | `../PrimordialOcean.cs` | 主代码仓库路径（用于读取 Skill 文件与默认 `config/llm-providers.json`） |
| `PRIMORDIAL_OCEAN_BENCHMARKS_DIR` | `./external-benchmarks` | 第三方基准仓库父目录（支持 `ENTERPRISE_RAG_BENCH_DIR`、`MULTIHOP_RAG_DIR`、`DOMAINRAG_DIR`、`TRACE_OU_BENCH_DIR` 单独覆盖） |
| `PRIMORDIAL_OCEAN_MODEL_CONFIG` | 自动探测 `config/llm-providers.json` | Provider 配置 JSON 路径 |
| `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL` | — | 无 Provider JSON 时的直接环境变量回退 |

## 许可证

本仓库自研脚本、合成企业指标语料与评测清单采用 [MIT License](LICENSE) 开源；引用或下载的第三方公开基准数据集与官方公开法规资料各自遵循其上游条款。
