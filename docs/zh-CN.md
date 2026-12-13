# 使用说明

安装并连接后，在普通聊天中选择「RO 裝備計算器」。要验证客户端能否实际调用，请发送「执行 engine_info，verify=true，返回物品名、物理和魔法伤害区间及验证结论」。确认有当次工具调用记录。日常可问「查 600030 的完整说明和横挥斩附魔」或「沿用这个目标和技能，换成 600027 并卸下鞋子，伤害差多少？」官方资料优先，核对时查看来源。未经官网确认的结果仅代表引擎当前资料。

1. 先查 engine_info，按 ID 或唯一原名选择。繁体关键词较可靠。怪物只有列表、没有缓存时须明确提供目标值。
2. 参考 fixtures/physical.json 和 magic.json，填职业、等级、12 项素质、技能及等级、目标和实际装备。未选 BUFF 即关闭。手填目标字段为 size、element、element_lv、race、class、def、defc、res、mdef、mdefc、mres，另可填 monster_luk。编码按上游，勿凭猜测填写。
3. create_character_build 返回 build、overrides、include_kro。把三项传给 calculate_build。使用 detailed=true 查看原始状态和警告。仅接受 engine_info 列出的附加参数，拒绝自定义公式、脚本备注和绕过部位检查。
4. compare_builds 的 base 使用 build，另传 overrides 和同一资料模式。两套比较只需一条 variants，例如 `[{"label":"更换","equipment":{"右手(武器)":{"item":600027},"鞋子":null}}]`。按部位整件替换，卡片和附魔按四栏顺序排列，空位用 null。请重新提供要保留的精炼、品级和卡片。
5. 优化只遍历 groups 中给出的组合。带警告的方案单独列出。验证了部位、部分卡槽、附魔表与等级限制，不能证明完整职业穿戴、点数、附魔前置或触发条件合法。特殊机制请回游戏核实。
