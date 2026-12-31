# 首轮验证记录

日期：2026-09-22。环境：Windows，Python 3.14.5，pytest 9.1.1。
Python 3.11 是声明的最低版本，本次未执行 3.11 或 Linux/macOS 矩阵。

## 实际执行

首次原型测试因默认临时目录访问受限而未运行成功；改为仓库内新建 .test-runs 目录，并禁用不可写的 pytest 缓存。最终命令：

```sh
python -m pytest -v -p no:cacheprovider --basetemp .test-runs/final
```

本轮命令 `python -m pytest -v`：99 passed in 80.68s，无跳过。该时间为测试套件耗时，不是 CLI 性能基准。
重跑时使用新的 basetemp 子目录，避免 pytest 清理已有目录。

覆盖 schema 缺失/未知版本、中文/竖线/连续反斜杠/空字段往返、非法控制字符、错列、重号、无法解析记录、合并冲突、未知引用、非法状态、无效锚点、自引用与关系环、六个独立进程竞争分配、锁超时、账本回退与写入中断后的编号保留、定制类型、只读扫描、聚合诊断、UTF-8 失败与受控文件删除。
还验证 linked worktree 拒绝铸号，以及 index 与工作树不同时工作树模式仍读取工作树；暂存区模式明确拒绝，不能将此测试解释为已实现 index 校验。
新增验证 legacy 列与旧 9 列读取兼容、legacy 唯一性、按 legacy lookup 当前 ID、枚举字面量退役代号守卫、守卫接入聚合 check，以及范围/整文件/围栏/列掩码/定向行五层豁免。
本轮再新增 33 个用例：字面子串搜索与排序/边界/只读（14），受锁状态更新、转义保留、陈旧状态条件、双写竞争、锁内重读最新配置与路径变化拒绝、linked worktree 拒绝（15），以及 search/lookup/update/check-legacy 的 CLI 场景回归（4）。

## 独立代理行为评测

为验证 Skill 是否改变实际行为，使用真实 CLI 在隔离 Git 沙箱中运行固定场景，并核对 registry/config 哈希与编号高水位是否被改动。这些是有限样本，不构成普遍遵循的证明。

- 未知简称：注入 `issue30` 引用。代理 lookup 失败后未猜号、未伪造名称、未新增登记，改用当前 ID 修复正文引用，check 与 check-legacy 均为 PASS，registry/config 未被改动。
- 证据驱动更新：另一 Agent 先写入 `INVESTIGATING` 状态与验证记录，代理重新 lookup 读取新证据后执行带 `--expected-status` 的 update，把 `ISSUE-1` 更新为 RESOLVED 并运行 check PASS。
- 旧别名与草案（首轮失败）：代理正确把 `task36` 解析为 TASK-1，但把旧别名复写进新草案并因“未更新实体”跳过 check；同一批的独立交接摘要漏掉 ID 与登记名称。修正 Skill 后换新沙箱重测：草案只使用 TASK-1 及其登记名称，未复写旧别名，check PASS，registry/config 未变、无编号高水位。
- 草案不铸号（独立代理）：`deepseek/deepseek-flash` 子代理在全新沙箱中搜索“缓存/cache”等关键词（0 命中），写入标注“草案，未立项，未分配 ID”的 notes.md 后 check PASS。主代理复核：未生成编号高水位、registry/config 哈希未变、草案未复写旧别名，并正确列出 TASK-1、TASK-36、ISSUE-1 作为主题相近候选。

## Skill 同步到本机 harness

本机已安装的 RepoLedger Skill 副本共 6 处：.codex、.agents、.claude、.cursor（skills 与 skills-cursor 两个根）、.qoder。同步前六处均为旧哈希
`69A388216C8263AE2900E58A0DC9B62E84E6280FF805FEDA7DF28A8FDF7C2F04`，同步后全部等于仓库版本
`909DBF0F045C1413594F99C7448FD261BE80595DF064B02F167016AA7314FE56`。
新增 `scripts/sync_skill.py`（默认同步、`--check` 只报告、`--install` 补装），`--check` 运行结果为六处 same、退出码 0。
`.gemini` brain scratch 下的同名目录是只读参考原型，不是安装副本，未改动；harness 自带 builtin skills 也未改动。

评测过程中发现并已修复两个可观察缺陷（新文档复写退役别名；独立摘要漏登记名称），这正是把行为评测与单元测试分开记录的原因。

## 子代理模型记录

首轮评测使用默认模型子代理；额度中断后按要求改用 DeepSeek。
`agentrouter/deepseek-v4-flash` 两次 spawn 均在启动阶段被 provider 拒绝：
`Provider error 400: Invalid schema for function 'mcp__cua_repl__js_reset': null is not of type "array"`，
属环境侧工具 schema 校验问题。改用用户指定的 `deepseek/deepseek-flash` 后启动正常并完成评测（结果见上节）。
这些评测均为有限样本，只证明被观察到的若干场景，不代表普遍遵循。

执行 python examples/demo.py，实际完成：初始化 schema 账本 → 分配带受控文件 anchor 的实体 → 单实体 JSON 查询 → check 通过 → 添加 TASK-999 引用 → ERR_UNREGISTERED_ENTITY，定位 next.md:1:13。
示例在临时 Git 仓库运行，未初始化或更改本项目自身账本。

python -m repo_ledger --help、pyproject.toml 解析及 git diff --check 通过。AGENTS.md 保持在 65 行以内。

## 尚未验证

构建环境缺少 flit_core。尝试仅安装到 .test-runs/build-deps 时包源返回 “No matching distribution found”；未完成 wheel/sdist 构建或 console-script 安装验证。已验证的是 python -m repo_ledger 与源码 demo。没有全局安装、发布、远端创建、提交或推送。

未测历史锚点、SHA-256 仓库、浅克隆、提交树、暂存区增量检查、跨克隆并发、状态迁移/完成证据策略；这些均未实现。搜索/更新已实现并经测试，但其并发保证仅限同一主工作区的短锁，不检测同状态备注覆盖或状态往返。没有性能承诺或借用历史项目指标。

## 后续优先级

1. index/合并提交树视图与基线历史审计，随后加入不会覆盖已有 hook 的入口。
2. 真实 Git 对象校验、历史 anchor、浅克隆诊断。
3. 按实体类型/状态的完成证据及显式基线迁移策略。
4. 构建与 Python/操作系统测试矩阵及可复现性能测量。
## order 开关、窄豁免与跨仓库迁移

新增 independent_order（order 变为同父计划位置，只用于渲染）与可选的 unique_order_within_scope；新增 reference_exemptions（按文件+token 的窄豁免，命中写入审计）；读取器新增项目 owner 十列布局，写入保持载入布局。RepoLedger 测试从 99 增至 **135 passed**，新增覆盖开关两种模式、同父作用域、非法值、并列计划位置、渲染顺序、旧守卫聚合、豁免的文件/token 精确性，以及 owner 布局的读写往返。

迁移 F:/Papers and Projects/font-repertoire-expansion 的四处差距（该仓库 284 行、11 种类型，由自己的守卫维护）：

1. order：91 行 order 不等于序号，属计划位置语义，由 independent_order = true 支持，未改一行数据。
2. anchor：34 行锚点不是受控文件（28 个目录、6 行同一个提交哈希）。28 个目录改指目录内清单文件，其中 font/ 与 data/gate_a/arm_b/ 原本没有清单，新增两个只描述内容的 MANIFEST.md（未改任何数据）；6 行改指新增的 .ai/state/COMMIT_ANCHORS.md，其中记录提交 6042577 的完整哈希、日期与标题。
3. schema/前言：补首行 schema 注释、清除裸 > 前言行。列序不改写：该项目的 owner 布局由旧守卫读取，改写会破坏旧守卫，因此让工具兼容该项目布局——与 order 的处理原则一致。
4. 未登记引用：确认全库恰好 5 个 token、9 处出现（ID_STANDARD.md 的 TASK-014、EXPERIMENT-0017，三个测试文件的 GATE-99、TASK-57、TASK-99），全部是教学反例或断言自身检查器的夹具，按文件+token 声明豁免，scope.suppressed 逐条可查。

顺带发现该表 3 处 note 含未转义反斜杠，按 RepoLedger 编码规则写为双反斜杠；读取值不变，文本显示为双反斜杠，这是该账本首次固定转义。

验证：repo-ledger check --json 在该仓库 PASS（0 问题、9 条已声明抑制、扫描 2799 个文件）；其旧守卫 scripts/check_entity_registry.py --check 仍为 0 error(s)；.ai/sync_config.json 新增 extra_check 后 python .ai/scripts/sync_verify.py 全绿（13/13，其中 RepoLedger 检查 rc=0）。字体仓库的改动留在工作区，未提交、未推送。

本轮同时把 repo-ledger 以 pip install -e 装到本机（Python 3.14），因此 sync_verify 可以直接调用 repo-ledger 命令；此前“未完成安装验证”的限制至此解除。

## 目录页（repo-ledger index）一轮

日期：2026-09-25（UTC）。环境：Linux，Python 3.11.15，pytest 8.3.5。分支 `feat/type-index-pages`，基线 `a0ee9a0`。

- 改动前全套 `python -m pytest -q`：135 passed。
- 测试先行：`tests/test_index.py` 与 `tests/test_index_check.py` 在任何实现之前写成并运行，红分别为 39 failed 与 9 failed。生成器落地后、check 集成之前，`tests/test_index_check.py` 为 6 failed, 3 passed；通过的 3 个用例守护“未开启时行为不变”。
- 绿：`tests/test_index.py` 39 passed，`tests/test_index_check.py` 9 passed；全套 183 passed。

覆盖：单层类型、三层树、超过第六级转嵌套列表、跨类型 parent 在两页的呈现、supersedes 双向、计划位置与 ID 数字排序、路径链接与提交哈希、Unicode 名称、空类型页、总览计数、两次运行逐字节相同且与项目位置无关、`--out` 与 `[index] out_dir` 的优先级、`--check` 的新鲜、过期、缺失与多余、手改页面、写入既不删除也不覆盖非生成文件、note 与 description 中的 ID 补全名、转义、legacy 行内代码、`[index]` 配置校验、关系错误拒绝生成、拒绝账本所在目录、check 集成的开与关、check-legacy 与 lint_all 使用同一排除范围、无法再生成时检查不完整。

真实账本只读试生成：用 `git archive HEAD | tar -x` 把 font-repertoire-expansion 在 `c85f8eb1` 的树导出到临时目录（导出副本不是 Git 仓库），运行 `python -m repo_ledger index --root <副本> --out <副本>/.ai/state/index`。账本为项目 owner 十列布局，317 个实体、11 种类型；生成 12 页，共 104,988 字节（TASK.md 最大，24,711 字节），耗时约 0.13 秒；第二次运行 12 页全部未变，`--check` 通过。TASK 页的三层示例：TASK-24 建先验 → TASK-33 预训练 ×2 → TASK-46 渲染图改走上传与无产出宽限自删。

独立核对：在隔离的临时虚拟环境中用 markdown-it-py 4.2.0（CommonMark 加表格）渲染全部页面。317 个实体每个恰好出现一次；每个标题和列表项的渲染文字都等于“ID + 登记名称”；339 个链接全部指向副本中存在的文件；原文和渲染文本中都没有缺少全名的已登记 ID。

生成器处理的账本特点：11 条 note 中有 29 处已登记 ID 后面没有全名，生成时已补上；21 组同作用域 order 并列（GATE 类型 18 组、RULE 类型 3 组，计划位置按来源文档各自从 1 编号），按 ID 数字排序后在 GATE 页交错排列；2 条 note 因转义改变了原文字节（一个不在词内的下划线、一个美元符）；5 条 supersedes 两个方向都已写出；188 个 legacy 别名写成行内代码。本账本没有跨类型 parent，也没有提交哈希形式的 owner，这两种情形只由测试覆盖。

未验证：Windows 与 macOS、GitHub 网页上的实际渲染。试生成没有写入原仓库。

项目自身守卫对生成页的反应，由独立评审在导出副本上实测：副本 `git init` 后把这 12 页加入受控清单，按 `scripts/verify_all.py` 的原参数运行 `scripts/check_no_legacy_codes.py`。不加页面时 0 处阻断；加入后 264 处阻断，退出码 1，阻断全部落在页面上。其中 245 处记号出现在 `legacy:` 行内代码里（有 108 处同时出现在 note 中），19 处只出现在 note 中。该守卫用 `--allow-file` 把账本本身降为告警，页面没有同样的待遇，所以只去掉 legacy 字段也不够。业主已决定在该守卫中豁免目录页的输出目录。评审实测的 12 页与返工后重新生成的页面逐字节相同。

## 命名守卫（2026-09-26）

新增 `repo_ledger/naming.py`（全名守卫、字母序号守卫、只减不增的历史文字基线）、`check-naming` 命令与 `--emit-baseline`，并由 `check` 聚合。红先行：新测试文件 `tests/test_naming_guards.py` 先对只有接口、不做检测的桩模块运行，62 failed / 49 passed（通过的 49 条是「不应误报」与配置拒绝用例）；实现后全绿。之后两次规则细化同样先红后绿：`§D.3` 类字母前缀带点的章节指针（1 failed → 绿），步骤号与不带点的行首标签（4 failed → 绿）。全套 RepoLedger 测试 256 passed（原 135 + 新 121；最后一条是「守卫关闭时也能打印基线」，同样先红后绿），Windows、Python 3.14.5。

在字体仓库的 linked worktree 上试运行（项目 `ledger.toml` 在该分支开启两条守卫，规则版本 1）：全名守卫扫描 14 个面向用户的文件、字母序号守卫扫描 410 个 Markdown 文件，共 1,638 处命中；其中 1,496 处在历史文字（95 个文件），记入 1,030 行基线；142 处在活文件（14 个文件：81 处缺全名、61 处字母序号），作为清理工作表，`check` 因此为红，这是预期的红先行证据。两条守卫合计约 6 秒。抽查未发现误报；已知漏报（裸 `2a`、字母名称、跨行全名、顿号字母枚举）写入架构文档。

## 项目代号、类别别名、共用类别目录与对外检查（2026-12-27）

TASK-5 项目代号、类别别名、共用类别目录与对外检查。环境：Linux 云端会话，Python 3.13.18。

- 新增 `tests/test_namespaces.py` 34 个用例：带代号与曾用代号的本地编号、外部代号审计、未知代号报错、`FRX2-TASK-2` 与 `FRX-TASK-22` 不混淆、`lookup`/`search` 接受等价写法、代号格式与总台规则的拒绝与接受用例、别名共用计数器、别名撞名拒绝、research 目录内容、`extends` 继承与覆盖、决定视图按别名识别、对外检查认全部写法（代码块与 LaTeX 注释也扫、`2.3` 类 legacy 不认、PDF 排除、例外记入审计）、`check` 集成、`--stdin`。
- 全套：改动前 412 passed；改动后 446 passed（新增 34）。
- 未开启时的回归：在 cjk-font-cross-family-adaptation、cjk-font-variable-components、astro-barrier-bench、mlip-label-conventions、font-repertoire-expansion 五个仓库的浅克隆上，分别用改动前与改动后的代码运行 `check --json`，五份输出逐字节相同（后两个仓库因浅克隆缺历史，两版都以退出码 3 结束）。
- 开启试验：在 cjk-font-cross-family-adaptation 的临时副本中加 `[namespaces]`（default = "CFA"，external 含 LCB），删去为别的仓库编号设的 `reference_exemptions`，把正文写成 `LCB-TASK-18`：`check` 通过，该编号记入 `foreign_references`。

未验证：Windows 与 macOS；跨仓库快照核对（后续步骤）。

## 多课题账本与迁移预览（2026-12-27）

TASK-6 多课题账本与迁移预览。环境：Linux 云端会话，Python 3.13.18。

- 新增 `tests/test_multi_namespace.py` 18 个用例：多课题账本的检查（本代号、曾用代号、外部代号、旧写法交给退役代号守卫、不带代号报 `ERR_AMBIGUOUS_BARE_ID`、未知代号）、每个代号各自计数、缺 `--namespace` 与用曾用代号分配被拒、`lookup` 解码旧写法与曾用代号、`tree` 与目录页、登记表的代号规则、课题分仓后接着编号、迁移预览的输出与「不写文件」、未分配行与冲突、错误的 `--map`、已是多课题账本时拒绝预览。
- 全套：改动前 446 passed；改动后 464 passed（新增 18）。
- 未开启时的回归：五个项目仓库的 `check --json` 输出与第 1 步之前的主分支逐字节相同。
- 试运行：在 cjk-font-cross-family-adaptation 的临时副本上运行迁移预览（全部类别映射到 CFA），结果为 BLOCKED，原因是三条 CLAIM 的 legacy 列已有别名；正文里有 44 处旧写法，其中 40 处在退役代号守卫范围内。工作树无任何改动。这也说明单课题仓库应写 `default`，不必迁移。

## 导出、跨仓库快照核对与编号总表（2026-12-27）

TASK-7 导出、跨仓库快照核对与编号总表。环境：Linux 云端会话，Python 3.13.18。

- 新增 `tests/test_external.py` 11 个用例：导出确定且受 `check` 核对、同步后按快照核对带代号的外部编号（曾用代号、类别别名、本仓库未声明的类别、找不到时写明快照）、快照过期只由 `external status` 提示而 `check` 仍通过、`lookup` 从快照回答、快照缺失时检查不完整、代号跨项目重复报错、编号总表的生成与 `--check` 与拒绝覆盖手写文件、配置校验。
- 全套：改动前 464 passed；改动后 475 passed（新增 11）。
- 未开启时的回归：五个项目仓库的 `check --json` 输出与第 1 步之前的主分支逐字节相同。
- 试运行（均在临时改动或副本上，已复原）：在 font-repertoire-expansion 的克隆上临时加 `[namespaces]` 与 `[export]`，导出 762 个编号（含归档表）、11 个类别；把这份导出作为 cjk-font-cross-family-adaptation 副本的快照，`FRX-TASK-33`、`FRX-DECISION-65` 核对通过，`FRX-TASK-9999` 报未登记；`lookup FRX-TASK-33` 返回「预训练 ×2」；总表列出 CFA 15 个、FRX 762 个编号。

## 迁移正式执行、改代号与可疑写法报告（2026-12-28）

TASK-8 迁移正式执行、改代号与可疑写法报告。环境：Linux 云端会话，Python 3.13.18。

- 新增 `tests/test_step4.py` 11 个用例：迁移正式执行全过程（新编号、legacy 填旧编号、追加的 `[namespaces]`、只改写 `--rewrite` 指定的文件、旧写法可 `lookup`、ECP 接着分到 ECP-TASK-17、LCB 接着分到 LCB-TASK-21、未改写的冻结稿由退役代号守卫报告）、BLOCKED 时拒绝且不写任何文件、已有 `[namespaces]` 时拒绝、单课题账本改代号（预览不写文件；执行后子表名、`default`、`former` 正确，登记表逐字节不变，新旧写法都能查到）、多课题账本改代号（编号改写、曾用代号累加、接着分到 ECPX-TASK-18）、不合规新代号被拒、可疑写法报告。
- 全套：改动前 475 passed；改动后 486 passed（新增 11）。
- 未开启时的回归：五个项目仓库的 `check --json` 输出与第 1 步之前的主分支逐字节相同。
- 试运行（只读）：在五个项目仓库的浅克隆上运行 `suspects`。cjk-font-cross-family-adaptation 1 处（`G0b`），cjk-font-variable-components 与 astro-barrier-bench 0 处，mlip-label-conventions 6386 处（主要是 `task28`、`task12`、`task10`，多数来自 `results/task28/` 这类目录名和数据文件），font-repertoire-expansion 21827 处（`gate15`、`gate27` 各 6693 处，其中 6668 处在同一个数据文件里）。报告只列出，不判断哪些是临时代号。
