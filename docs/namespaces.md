# 项目代号、类别别名、共用类别目录与对外检查

本文是这四项能力的规格（第 1 步）。多课题账本、跨仓库快照、迁移命令与代号改名命令属于后续步骤，本版本不提供。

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
- 本版本只支持一个账本一个代号；`keys` 里只能有 `default` 一项。多课题账本在后续步骤实现。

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
