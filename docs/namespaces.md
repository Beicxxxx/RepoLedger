# 项目代号、类别别名、共用类别目录与对外检查

本文是这些能力的规格。第 1 步：项目代号、类别别名、共用类别目录、对外检查。第 2 步：一个账本放多个课题、迁移预览。第 3 步：导出、跨仓库快照核对、编号总表。迁移的正式执行与代号改名命令属于后续步骤，本版本不提供。

## 编号写法

规范写法是 `代号-类别-数字`，例如 `FRX-DEC-298`、`FRX2-TASK-16`、`A-TASK-1`。

- 代号：1–5 个字符，只用大写字母 A–Z 和数字 0–9，数字可在任何位置，至少含一个字母（`FRX`、`FRX2`、`F2X`、`3DP`）。全数字代号会让日期 `27-DEC-2026` 被拆成编号，所以拒绝。
- 一位代号只给某个领域的总台，配置里写 `role = "hub"`；带 `role = "hub"` 的代号必须是一位。
- 代号不能等于任何类别名或别名，包括随包分发的 research 类别目录里的全部名字（`TASK`、`DEC`、`DATA`、`PUB` 等）。
- 各段之间必须用短横线。解析从右往左：最后一段是编号数字，倒数第二段必须是已配置的类别名或别名（只含字母），剩下的是代号。所以 `FRX2-TASK-16` 与 `FRX-TASK-216` 不会混淆。

## `[namespaces]`

```toml
[namespaces]
default = "FRX"                 # 本账本的代号
external = ["ECP", "LCB"]       # 别的项目的代号：引用它们的编号时记入审计，不报错

[namespaces.keys.FRX]
name = "Font Repertoire Expansion"
former = ["FONT"]               # 曾用代号：永久可查，不能再分给别的项目
```

- 本账本的登记表仍存短写 `TASK-206`，不改写。`FRX-TASK-206`、`FONT-TASK-206` 与 `TASK-206` 是同一个实体。
- `check` 扫描到 `代号-类别-数字` 时：代号是本账本的（含曾用代号）就按本地编号核对，缺失报 `ERR_UNREGISTERED_ENTITY`；代号在 `external` 中就记入 `scope.namespaces.foreign_references`（最多 50 条，另有 `foreign_count`），不判错；其他代号报 `ERR_UNKNOWN_NAMESPACE`。
- 别的项目的编号必须写代号。不写代号的 `TASK-18` 一律按本账本核对，这样不会再把别的仓库的编号误判成本地编号后只能加豁免。
- 未声明 `[namespaces]` 时，`check` 的行为与输出和以前逐字节相同：带前缀的编号仍按旧规则跳过。开启只需在 `ledger.toml` 加上面的表。
- `lookup` 与 `search` 接受全部等价写法；`update` 仍只接受登记表里的当前 ID。
- 写了 `default` 时只能有一个代号（单课题账本）。不写 `default` 就是多课题账本，见下一节。

## 多课题账本

```toml
[namespaces]
external = ["FRX"]

[namespaces.keys.ECP]
name = "实验晶胞训练的有限温度势函数"
former = ["EXPC"]

[namespaces.keys.LCB]
name = "显式溶剂局部空腔玻尔兹曼生成器"
```

- 不写 `default`、声明一个或多个代号时，登记表里每个编号都写全：`ECP-TASK-16`、`LCB-DECISION-11`。不带代号的行、代号未声明的行、用曾用代号写的行都拒绝载入（`ERR_INVALID_ID_FORMAT`）。
- 每个「代号 + 类别」各自计数：`allocate TASK --namespace ECP` 取 ECP 的 TASK 最大号加 1，与 LCB 无关。多课题账本不给 `--namespace` 就报 `ERR_NAMESPACE_REQUIRED`；曾用代号也不能用来分配。主工作区的编号高水位按「代号-类别」记录。
- 编号数字不重排、不回填：ECP 已有 11…16，下一个是 `ECP-TASK-17`；1…10 永远空着。课题以后搬到自己的仓库时，登记行原样带走，新仓库写 `default = "ECP"`，账本存短写 `TASK-11…16`，下一个仍是 17。
- 正文里不带代号的 `TASK-17`：如果是某行登记的 legacy 别名（迁移前的旧写法），引用检查放过，`lookup` 能解码，退役代号守卫照常报告；否则报 `ERR_AMBIGUOUS_BARE_ID`，因为在多课题账本里它不指任何编号。
- `tree`、目录页和「只显示 ACTIVE 决定」都按编号里的类别部分识别类型。
- 已知局限：全名守卫与目录页的「补全名」只认不带代号的写法，带代号的编号暂不检查、不补名。

## 迁移预览 `repo-ledger migrate-namespace`

把一个旧的共用账本改成多课题账本之前，先看清会改什么。命令只读，不写任何文件。

```sh
repo-ledger migrate-namespace --map TASK-11..16=ECP --map TASK-17..20=LCB --map DECISION-11=LCB --json
```

- `--map` 写法：`类别-起..止=代号`、`类别-号=代号`、`类别=代号`（该类别全部行）；类别可写别名。可重复。
- 输出：
  - `rows`：每行的旧编号、新编号（数字不变）和将填入的 legacy 别名（就是旧编号）。
  - `relations`：将被改写的 parent 与 supersedes。
  - `unmapped`：没有分到代号的行。多课题账本要求每行都有代号，所以有未分配的行就不能迁移。
  - `conflicts`：一行分到多个代号；该行 legacy 列已有别名（每行只能存一个，旧编号会查不到）；新编号已是别的行的别名；某个范围一行都没对上。
  - `next_ids`：迁移后每个「代号-类别」的下一个编号。
  - `references`：扫描范围内提到旧编号的位置（最多 200 条，另有总数），并标出是否落在退役代号守卫的范围里。迁移后这些位置的旧写法会被守卫报告，要改写正文或缩小守卫范围。
  - `config`：要加进 `ledger.toml` 的 `[namespaces]` 表草稿。
- `status` 为 `READY`（退出码 0）或 `BLOCKED`（退出码 1）。
- 只有一个课题的仓库不需要迁移：写 `default` 即可，登记表一个字不用改。

## 迁移正式执行 `repo-ledger migrate-namespace --apply`

预览为 `READY` 后，加 `--apply` 正式执行。`BLOCKED` 时什么都不写。

```sh
repo-ledger migrate-namespace --map TASK-11..16=ECP --map TASK-17..20=LCB --map DECISION-11=LCB \
  --name ECP="EC 预测" --name LCB="LC 基准" --rewrite "docs/**/*.md" --apply --json
```

- 只能在主工作树里执行，持分配锁；已有 `[namespaces]`、或账本带归档表时拒绝。
- 登记表：每行改成 `代号-类别-号`，数字不变，legacy 列填旧编号；parent 与 supersedes 一并改写。
- `ledger.toml`：追加 `[namespaces]` 表（不写 `default`），每个代号一个子表；`--name 代号=名称` 写入名称（可重复）。新配置先在临时文件里校验，通过后才落盘。
- 分配高水位：每个「代号-类别」从本代号已有的最大号接着编（例如 ECP 用过 11–16，下一个是 ECP-TASK-17）。
- 正文：默认不改。只有路径匹配 `--rewrite GLOB`（可重复）的扫描文件里的旧编号会改成新编号；其余文件里的旧写法照旧由退役代号守卫报告。冻结的记录（例如提交时的审计稿）不要放进 `--rewrite`。
- 写入顺序：高水位 → 登记表 → `ledger.toml` → 正文。输出 `status` 为 `APPLIED`，并列出改写了哪些文件。
- 执行后运行 `repo-ledger check`，再把这些改动放进同一个提交。

## 改代号 `repo-ledger namespace rename OLD NEW`

课题名称或范围变了，可以改代号。旧代号永远保留为曾用代号，不会再分给别的项目。

```sh
repo-ledger namespace rename EXPC ECPX --json          # 预览，不写文件
repo-ledger namespace rename EXPC ECPX --apply --json  # 执行
```

- 新代号必须合规（1–5 位大写字母或数字，至少一个字母），不能是保留词、本账本已有代号或曾用代号、外部代号或快照里的代号。
- 单课题账本（有 `default`）：只改 `ledger.toml`——子表名、`default` 换成新代号，旧代号加进 `former`。登记表一个字不改，因为里面存的是不带代号的 `TYPE-N`。
- 多课题账本：另把该代号下每行的编号、parent、supersedes 改成新代号，高水位一并改名，号码接着编。
- 改完后旧写法仍能 `lookup`、仍通过 `check`；正文里的旧写法不强制改。
- 用了这个项目快照的别的仓库：请对方重新 `export`，本仓库再 `external sync`。命令输出的 `follow_up` 会写明这一点。

## 可疑写法报告 `repo-ledger suspects`

列出扫描范围里像编号、却不合规范的写法，供人判断哪些是临时代号。只报告，永远退出码 0，不影响 `check`。

- `case_or_separator`：大小写或分隔符不对，例如 `task16`、`Task-16`、`TASK16`、`task_16`（`TASK-16` 与代码里的 `TASK_16` 是合规写法，不报）。
- `letter_suffix`：数字后带小写字母，例如 `G0b`。
- `date_like`：类别加年份，例如 `DECISION-2026`。
- 已列入 `legacy_guard.forbidden_tokens` 或登记为 legacy 别名的写法不再报。
- 输出：`tokens`（每种写法的次数、出现在几个文件、次数最多的 3 个文件）、`hits`（前 200 处位置）、`hits_total`。
- 确认是临时代号后，把它加进 `legacy_guard.forbidden_tokens` 或登记为 legacy 别名，此后 `check` 会拦住它。很多命中来自目录名或数据文件（例如 `results/task28/`），这类不必处理。

## 跨仓库核对与编号总表

每个项目把自己的编号导出成一份 JSON；别的项目把这份文件复制进自己的仓库并提交（快照）。`check` 只读快照，不读别的仓库，不联网，结果可复现。做法同 sphinx-needs 的 `needimport`：导入别的项目的编号清单，按项目代号放进各自的命名空间。

### 导出 `repo-ledger export`

```toml
[export]
path = ".ledger/export.json"
check = true          # check 时核对导出文件与登记表一致
```

- 需要 `[namespaces]`。文件内容：schema（`repo-ledger-export/1`）、代号（含名称、角色、曾用代号）、类别（含别名、状态、说明）、每个编号的全写 `代号-类别-数字`、全名、状态、parent、supersedes、legacy。
- 输出确定：同一份登记表总是得到相同字节（UTF-8、LF、结尾一个换行）。`export --check` 只比较不写入；`[export] check = true` 时 `check` 发现不一致报 `ERR_EXPORT_STALE`。

### 快照 `[[external]]`

```toml
[[external]]
snapshot = ".ledger/external/FRX.json"     # 提交进本仓库的副本
source = "../font-repertoire-expansion"      # 只供同步命令使用：别的仓库目录或它的 export 文件
```

- `repo-ledger external sync`：校验后把 source 的导出复制到 snapshot。`repo-ledger external status`：列出每份快照的代号、编号数、摘要，以及与 source 相比是 current 还是 stale。
- 快照里的代号和曾用代号自动算作外部代号；快照里的类别别名也认（`FRX-DEC-1` 对到 `FRX-DECISION-1`），本仓库没有声明的类别也能核对。
- `check`：带快照所属代号的编号，在快照里找得到就记入 `foreign_references`（带 `verified` 字段），找不到报 `ERR_UNREGISTERED_ENTITY` 并写明是哪份快照。快照文件读不了报 `ERR_EXTERNAL_SNAPSHOT`，检查不完整（退出码 3）。快照过期不判错，只由 `external status` 提示，这样一个项目新增编号不会让别的项目变红。
- 同一个代号（含曾用代号）出现在两个项目里报 `ERR_NAMESPACE_REUSED`。
- 导出文件和快照不作为正文扫描，也不进退役代号守卫（`excluded` 原因为 `export or external snapshot parsed separately`）。
- `lookup` 查不到本地编号时，会到快照里找别的项目的编号，并注明来源。

### 编号总表 `repo-ledger total --out docs/ID_TOTAL.md`

- 一页 Markdown：开头是各项目一览（代号及曾用代号、项目名、编号数），后面每个项目一节，列出「编号 | 全名 | 状态」。
- 首行是生成标记和来源摘要；`--check` 只比较不写入；拒绝覆盖不是它生成的文件。
- 总表放在中台仓库（各项目快照都在那里）时就是各项目编号总表。

## 类别别名

```toml
[types.DECISION]
allowed_statuses = ["DRAFT", "ACTIVE", "DORMANT", "RETIRED"]
aliases = ["DEC"]
```

- 别名是同一类别的另一种拼写，共用一个计数器，不是第二个类别。`DEC-298` 与 `DECISION-298` 是同一个实体；`allocate DEC` 在 `DECISION` 的序列里取号。
- 登记表里的行仍用声明的类别名；别名只影响引用、查询和对外检查。
- 别名不能与任何声明的类别名或别的别名重复。
- `tree` 与目录页的「只显示 ACTIVE 决定」视图按别名识别决定类别（声明为 `DEC` 且别名含 `DECISION` 也生效）。
- 已知局限：全名守卫只认登记表里的拼写，写成别名的编号暂不检查是否紧邻全名。

## 共用类别目录 `extends = "research"`

`repo_ledger/presets/research.toml` 定义 14 个类别及其状态词表和说明。项目在 `[ledger]` 写 `extends = "research"`，然后只列自己用的类别：

```toml
[ledger]
extends = "research"

[types.TASK]          # 空表：全部取自目录
[types.DECISION]      # 用目录里的别名声明：状态取 DEC 的，DEC 自动成为别名
[types.HYP]
allowed_statuses = ["PROPOSED", "IN_FORCE"]   # 可以覆盖任一字段
```

不写任何 `[types]` 时启用整个目录。目录中的规范名与别名：TASK、ISSUE、DEC（DECISION）、RULE、GATE、EXP（EXPERIMENT）、ANLY（ANALYSIS）、DATA（DATASET）、MODEL、DOC（DOCUMENT）、HYP（HYPOTHESIS）、CLAIM、CAND（CANDIDATE）、PUB（PUBLICATION）。

## 对外检查 `[public_guard]`

```toml
[public_guard]
enabled = true
scope_globs = ["paper/**", "submission/**", "preprint/**"]
exclude_globs = ["paper/internal/**"]
flag_namespace_keys = false
exemptions = { "paper/main.tex" = ["TASK-2"] }
```

- 声明为对外的文件里出现内部编号就报 `ERR_INTERNAL_ID_IN_PUBLIC`。开启后 `check` 一并运行，`scope.public_guard` 记录扫描、排除和例外；`repo-ledger check-public` 单独运行，`--stdin` 检查从标准输入读入的文字（例如邮件草稿）。
- 认的写法：已配置类别及其别名的 `TYPE-N` 与 `TYPE_N`（可带任意代号前缀，已登记与未登记都算）；`full_name_guard.display_prefixes` 声明的中文写法；登记表中同时含字母和数字的 legacy 别名（不含字母的如 `2.3` 不认，避免把章节号当成编号）；`flag_namespace_keys = true` 时还认本账本的代号、曾用代号与 `external` 代号。
- 代码块、行内代码和 LaTeX 注释也扫，因为 arXiv 等平台会公开源文件。
- 只扫文本源文件（`.md`、`.tex`、`.bib`、`.txt`、`.csv` 等）；PDF 等二进制文件记入 `excluded`，原因是应检查生成它的源文件。
- 误报：确是内部编号就改文字；确实不是（例如外部基准名恰好叫 `TASK-2`）才在 `exemptions` 里按「文件 + 词」登记。不接受形状正则或整目录豁免；每次命中例外都记入 `scope.public_guard.suppressed`。
- `enabled = true` 时必须给 `scope_globs`。
