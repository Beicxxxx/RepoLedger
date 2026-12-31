<!-- schema: 1.0 -->
# RepoLedger 自身登记表

> RepoLedger 自己的工作登记在这里（DECISION-1）。规则同 README：`TYPE-N` 每类型单调、只追加、不复用；
> 铸号只在能把行与 ID 一起落地的提交里做（主工作树里 `repo-ledger allocate`）。

| id | name | status | parent | order | anchor | supersedes | date | legacy | note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DECISION-1 | RepoLedger 的工作在自己的登记表追踪 | IN_FORCE |  | 1 | AGENTS.md |  | 2026-09-26 |  | 所有者 2026-09-26 的决定（font-repertoire-expansion 项目侧登记为该项目的 DECISION-65）：RepoLedger 的改动在本仓库 .ledger/ENTITY_REGISTRY.md 追踪，与改动同一次落地；使用 RepoLedger 的项目只登记采用这一步。 |
| TASK-1 | 按类型编号总表 | DONE |  | 1 | repo_ledger/index.py |  | 2026-09-26 |  | repo-ledger index 为每个已声明类型写一页 Markdown 目录（父子关系用标题分级）并写总览页；[index] check = true 让 check、check-legacy 与 lint_all 核页面新鲜度，只有与再生成结果逐字节一致的页面才从引用扫描和退役代号守卫中排除。独立评审 REJECT 九项 → 返工（红先行，另带可选 1、6、10）→ 快速复跑一致；测试 183 → 199；未声明 [index] 时输出与之前逐字节相同。 |
| TASK-2 | 全名与字母序号守卫 | DONE |  | 2 | repo_ledger/naming.py |  | 2026-09-26 |  | 给人看的文字里孤立的 TYPE-N 与带字母的章节号、列表号机器拦截：[full_name_guard]、[letter_label_guard] 与只减不增的 [naming_baseline]，默认关闭，未配置时 check 输出与之前逐字节相同；check-naming --emit-baseline 生成历史基线。所有者 2026-09-25 的要求（font-repertoire-expansion 项目登记为该项目的 TASK-43 全名与字母序号守卫）。独立评审 REJECT 七项 → 返工（红先行，规则版本升为 2）→ 快速复跑九笔提交红绿一致；测试 199 → 388。 |
| TASK-3 | 归档登记表联合查询与决定激活视图 | DONE |  | 3 | docs/archive-registries.md |  | 2026-10-10 |  | 用户2026-10-10要求决定库归档支持；主表与归档联合lookup/check/allocate，主表独写、归档只读，索引按ACTIVE及DORMANT可见范围；6feab53干净归档语义测试9passed，原基点5failed/4passed；相关既有工具检查部分通过，4个Windows符号链接权限fixture失败保留，不声称完整套全绿。86db1187收拢索引单次读取主表文本与其digest一致，避免重读；实际使用项目名单另等用户确认。；323c8c0a干净主树归档语义9passed in 7.97s；同轮cleanup先干跑后apply，工具候选树整体移入待用户删除目录，archive标签远端已核，squash分支-d拒绝后保留，不永久删除。 |
| TASK-4 | 归档索引引用豁免与断号检查修复 | DONE | TASK-3 | 4 | tests/test_archive_registry.py |  | 2026-10-13 |  | 2026-10-13按用户要求修复两项P2：隐藏实体的路径、URL、行内代码先豁免，真实正文仍拒绝；联合断号检查改为排序后逐项比较，避免按最大编号分配内存。新增19个回归用例；修复前11failed/17passed，修复后归档测试28passed。沙箱外全套pytest -v：412passed/4failed，4项均在创建符号链接时触发WinError1314；浅克隆测试通过，不声称全套全绿。 |
| TASK-5 | 化学与材料文字的领域白名单 | DONE |  | 5 | tests/test_domain_allowlists.py |  | 2026-11-07 |  | 用户 2026-11-07 要求（化学项目的误报）：[letter_label_guard.allowed_tokens] 按标签类别放行字面领域记号（轨道 3d、Wyckoff 8b、晶格参数 (c)、立体描述符 (E)），配置加载时拒绝守卫不会以该类别报告的 token；[legacy_guard.ambiguous_tokens] 让 H2、D3 这类有歧义的退役代号只在声明的 glob 内报告。放行与抑制的命中都写入审计，未声明时输出不变。新增 24 个测试，HEAD 上 7 个功能测试红；测试 397 → 421 全绿。 |
