# 学期期末项目：Public Patent Candidate Research MVP

更新：2026-11-17。当前默认是 **BM25 + verification-mode=off**。

## 1. 项目问题与目标

研究者需要从公开专利中找到可检查的候选及其原文，而检索分数不能替代专业判断。
本项目在明确的隐私边界内，实现本地公开专利的两阶段检索、精确原文定位及可追溯报告。
输出为 retrieval candidates 和 candidate excerpts，由用户自行判断实际相关性。

## 2. 最终 MVP 范围

输入公开或虚构查询，读取声明为非保密的本地公开库，输出 JSON 和 Markdown。
默认不运行 verifier，不调用生成模型，不生成未经来源支持的技术总结。
支持标题、摘要及数据实际提供的 claims/description；当前 pilot 主要只有标题和摘要。
正文不存在时输出 `no_candidate_passages`。每篇专利默认最多一段，Top-K 是上限；
有足够可排名正文且每篇上限允许时返回 K 段，不因 lexical 拒绝而丢失候选。

## 3. 系统架构

```mermaid
flowchart LR
    Q[公开查询] --> R[专利级检索]
    R --> P[候选专利]
    P --> C[段落级检索]
    C --> E[可追溯候选片段]
    E --> O[Markdown/JSON 报告]
    O --> H[人工判断]
```

统一入口是 `scripts/run_public_research.py`；`scripts/run_demo_cases.py` 固定运行三个案例。
`documents.py` 负责声明检查、章节规范化和字符映射；`staged_retrieval.py` 负责排名；
`research.py` 负责选择和确定性报告；`verification.py` 保留原始实验性规则。

## 4. 隐私与数据边界

仅允许公开或虚构查询；保密发明不得输入当前系统。数据集必须在 `metadata.json`
显式声明 `contains_confidential_data: false`，已知 classification 等字段不能与此冲突。
这只是声明检查，不是自动识别保密信息，也没有实现查询过滤或隐私改写。
报告含查询和摘录，保存在被 Git 忽略的 `artifacts/`，需按本地文件管理要求保管。

BM25 全程离线。EmbeddingClient 只接受 loopback、禁用代理、拒绝重定向，不记录正文和向量。
Loopback 可能通过 SSH 隧道连接远程 GPU，并不等于数据绝不离开机器；本阶段仍只用公开数据。
没有外部 Web 搜索、云模型、Web UI 或生成式法律分析。

## 5. 检索、解释和报告结构

第一阶段对完整 `title + 两个换行 + abstract` 排名，默认取 20 篇。
第二阶段仅在这些专利内部对 abstract/claims/description 排名，排除 title-only chunk。
默认窗口 1000 个规范化字符，重叠 150；保留原始章节中的 Unicode 字符区间 `[start, end)`。
两阶段使用同一检索器，段落排名是所有候选专利正文片段上的全局排名，先排名再应用每篇上限。

BM25 使用小写 ASCII 字母数字分词，k1=1.5、b=0.75。
Embedding 使用两阶段 instructed query、内容哈希缓存和精确余弦，不使用 FAISS。
指令固定为 `Instruct: Retrieve patents relevant to this patent search query.` 加换行 `Query: ...`。
服务不可用时 CLI 返回简短错误，不自动切换检索器；BM25 演示完全独立。

Schema 3 包含 query、report_status、retrieval_method、verification_mode、patent_candidates、
candidate_passages、candidate_diagnostics、configuration、limitations 和确定性 run_metadata。
运行元数据记录源文件 SHA-256、pipeline 版本、offset 单位和分词方式；不写易变时间戳，
数据集使用仓库相对标识而非个人绝对路径；相同输入、配置和环境可生成相同内容。`status` 和 `evidence` 是旧接口的兼容别名，
`evidence` 不表示经过验证。原文、链接、chunk ID、两阶段分数和排名均保留。

默认每条候选标记 `verification_status: not_verified`、`verification_method: none`，
没有 direct/partial 结论。分数只用于排序，不是法律或技术相关性概率。
Matched query terms 是查询与原文的小写 ASCII 词项交集，既不作同义词推断也不调用 verifier。
Embedding 没有词项交集时显示 `semantic retrieval candidate; no strong lexical overlap`。

## 6. Benchmark v1 和 v2 pilot

以下为保留的历史实验结果，本阶段未重建标签或覆盖指标。指标衡量检索，不能推出法律正确率。
Recall/MRR 将 grade>0 视为相关，nDCG 使用 `2^grade-1`；未判定条目按零处理。

| 数据/系统 | Recall@5 | nDCG@5 | MRR |
| --- | ---: | ---: | ---: |
| v1 BM25 | 0.5205 | 0.7622 | 0.9000 |
| v1 plain embedding | 0.6238 | 0.8766 | 1.0000 |
| v1 instructed embedding | 0.6984 | 0.9734 | 1.0000 |
| v1 RRF plain | 0.6256 | 0.8798 | 0.9500 |
| v1 RRF instructed | 0.6298 | 0.8834 | 0.9500 |
| v2 pilot BM25 | 0.6463 | 0.6715 | 0.7986 |
| v2 pilot plain embedding | 0.8058 | 0.8764 | 1.0000 |
| v2 pilot instructed embedding | 0.8150 | 0.8927 | 1.0000 |

v1 为 30 篇、10 个查询、108 个 pooled judgments；v2 pilot 为 60 篇、12 个查询、
六个领域、177 个主审判断。小样本和定向选库限制外推。
Pilot instructed 相对 plain 的 nDCG@5 差值 +0.0163，95% CI [-0.0228, +0.0581]，
不能声称稳定优于 plain。Instructed 是历史语义检索基线，离线演示默认仍用 BM25。
方法和原始实验说明：[v1](retrieval_baseline.md)、[v2 pilot](benchmark_v2_pilot.md)。

## 7. 盲审与一致性

第二次盲审覆盖 48/177 对（27.1%），exact grade agreement 为 36/48（75.0%），
线性加权 Cohen’s kappa 为 0.6484，无 highly-relevant 与 not-relevant 的严重冲突。
36 对随机子样本 kappa 为 0.6897，指定 hard negative 仅 5/12 被独立识别。
12 个等级分歧和 9 个仅 hard-negative 分歧已 adjudicate，共 21 个。
低于预设 0.70 gate；两轮均为 AI 审查，没有真人专利专家或独立专业评审人员。
因此 pilot 是流程诊断，不是正式模型选择或法律评测。所有审查与 adjudication 数据继续冻结。

## 8. PatentMatch 外部实验

[冻结子集](../data/patentmatch_small/README.md) 包含 12 个 claim 查询、24 个 passage pair，
保留官方归档、行哈希、选择规则和 CC-BY-4.0 归属。每个查询排名全部 24 段，
跨查询未标注条目按零处理；样本小且标签稀疏，不能外推为通用检索质量。

| BM25 passage 实验 | Recall@5 | nDCG@5 | MRR |
| --- | ---: | ---: | ---: |
| verifier 前 | 0.9167 | 0.7207 | 0.6599 |
| verifier 后 | 0.0000 | 0.0000 | 0.0000 |

未重新运行在线 embedding；历史专利级 instructed 排名不能当成新的段落级 embedding 实验。
来源、评测定义和已有结果见 [public research](public_research.md)。

## 9. Verifier 失败及其意义

lexical-facets-v1 在 PatentMatch 上拒绝了所有正例。全部 288 个查询–段落组合为
0 direct / 1 partial / 287 rejected，唯一接受项还是负例；raw Top-5 内为 0 / 1 / 59。
Pilot 历史诊断为 0 / 14 / 256。规则误拒绝和误接受说明词项覆盖不能替代语义与专业判断。

因此 verifier 不作为默认功能。`--verification-mode lexical` 仅用于重现诊断：
direct/partial/rejected 均标记 `experimental_heuristic: true`，未经过专业人员验证；
rejected 仅留在 JSON diagnostics，不进入 Markdown 主候选列表。无接受项仍为
`insufficient_evidence`。历史评估入口显式选择 lexical，避免新默认值改变原实验定义。
未修改 verifier 规则、未采集新标注、未在 PatentMatch 测试集上调参。

## 10. 三个期末演示

| 公开查询 | 候选专利 | 候选片段 | verifier |
| --- | ---: | ---: | --- |
| battery thermal management during charging | 20 | 5 | off |
| detecting and tracking objects across video image frames | 20 | 5 | off |
| secure authentication and encrypted communication between network devices | 20 | 5 | off |

这些数量是输出覆盖，不是正确答案数。演示时展示标题、来源链接、精确摘录、两阶段排名和
not_verified，再由观众检查原文；不将 thermal 与 charging 等词项共现解释成已确认技术关系。
仓库内可直接审查的 Markdown 样例位于
[`examples/final_mvp/`](../examples/final_mvp/README.md)。完整 JSON diagnostics
和本地运行报告仍位于被忽略的 `artifacts/`。电池样例明确保留了一个仅匹配
`management` 的海洋设备误召回，用作已知失败案例，不能解读为有效证据。

## 11. 可复现命令与验收

在仓库根目录使用已有环境；首次配置可执行 `conda env create -f environment.yml`
（安装依赖需要可用包缓存或网络，演示运行本身不需要网络）。

```bash
conda activate patent-agent-client
python -m unittest discover -s tests -v
python scripts/run_demo_cases.py
```

默认演示前缀包含 UTC 时间和随机后缀，避免覆盖；报告内容保持确定性。明确命名可用：

```bash
python scripts/run_demo_cases.py --output-prefix artifacts/my_final_demo
python scripts/run_public_research.py \
  --query "battery thermal management during charging" \
  --data-dir data/public_patents_v2/pilot \
  --retriever bm25 --verification-mode off --candidate-k 20 --top-k 5 \
  --json-output artifacts/demo_battery.json \
  --markdown-output artifacts/demo_battery.md
```

已有文件会被拒绝，重跑需换前缀或文件名。诊断时将 off 改成 lexical 并使用新输出名。
Embedding 模式将 bm25 换成 embedding，并增加 `--cache artifacts/two_stage_embeddings.json`，
需已授权的本地服务/隧道。旧配置缓存被拒绝时选择新缓存文件，不删除已有实验缓存。

完整套件 **86 tests passed**（原 65 项、8 项 MVP 验收和 13 项安装交付可靠性测试）。原 verifier 特定测试显式 opt-in。
新增验收阻止 socket/HTTP、EmbeddingClient 和 verifier，且禁止演示读取数据目录中除
metadata.json/patents.jsonl 外的任何文件；检查三个案例、确定性、覆盖保护、精确 source span、
JSON/Markdown 一致、CLI 默认、服务错误、隐私声明及无词项重合解释。
验收不需要网络、GPU、外部模型或 benchmark judgments。

## 12. 当前限制

没有法律级先前技术判断；没有真人专利专家复核；不判断新颖性、创造性、有效性、侵权或可专利性。
不是全球完整先前技术搜索，不覆盖所有非专利文献；本地库小、主要基于标题/摘要，
原文缺失、章节覆盖不足、固定窗口断词、英文词法偏差都会影响检索。
零分候选也可能在排名末尾返回，不能把 Top-K 当成强相关保证。
来源区间证明摘录对应本地源文本，不证明网页当前内容、专利状态或数据完整性。
Embedding 缓存单写者，模型同名换权重可能无法检测；本阶段没有验证在线 GPU 服务状态。

## 13. 未来工作与下一步

当前下一步是**完成期末演示和项目报告**，保留冻结实验及失败分析。
后续可考虑人工审查与专业数据、经独立验证的复杂 verifier、语义 reranker、可靠全文来源、
外部搜索、隐私查询过滤与披露审批、本地生成模型和生成式分析。
生成式法律分析与专业判断仍是未来研究范围，不能以当前 MVP 声称完成。
本阶段不新增 verifier 数据集、不训练或调参、不继续收集专业标注、不做自动隐私改写。


## 安装交付补充

统一 CLI、安装步骤、错误分类及退出码见 [README](../README.md#install-and-run-the-offline-mvp)。
旧脚本和 Python 导入保持兼容；报告 schema/正文不变。BM25 使用稳定查询词项顺序，
两个不同 PYTHONHASHSEED 的独立进程生成三组字节一致报告。
同目录临时文件与不覆盖发布支持普通失败回滚；不承诺断电或 SIGKILL 后自动恢复。
独立 venv（不继承系统 site-packages）安装已验证：构建依赖与 NumPy 从正常包源获取后，
使用本地 wheel 安装；源码目录外的 CLI 验收禁止运行时网络。验证范围为 macOS arm64、
Python 3.12.15、NumPy 2.5.5，不代表所有平台。
