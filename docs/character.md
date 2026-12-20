# 完整機體與傷害驗證

## 先施放，再換裝

台服的 buffs 代表指定生效的狀態。裝備只提供施法能力，不自動施放。下例使用 +12 潛能激發冒險帽-LT 施法，30 秒後已改戴另一頂頭冠。請將片段併入完整輸入，equipment 只列結算當下的裝備。

~~~json
{
  "buffs": [
    {"name":"魔法醒悟3","cast_item":{"item":400551,"refine":12},"elapsed_seconds":30},
    {"name":"赎罪","level":3}
  ]
}
~~~

- 魔法省悟的 BUFF ID 是 355，技能 ID 是 2206。3 級持續 120 秒。上述範例還剩 90 秒。卸下帽子不會留下該裝備的屬性、授予技能或技能點。換裝保留依玩家確認建模，未取得伺服器實測。cast_item 為選填的歷史來源，目前只支援這頂 +12 以上的帽子。不得推廣到卸下就解除的裝備。
- 贖罪的 BUFF ID 是 340，技能 ID 是 2053。墮落熾天使之戒-LT（491123，飾品右）可用 3 級，A 階可用 5 級。建立時已勾選而未給等級，依當前戒指選擇。明示 3 級會固定使用 3 級，210 秒內分別無視物理與魔法防禦 15%。未指定來源及等級的舊勾選仍走原版 5 級，標示 native_default。聊天請明確指定等級。
- elapsed_seconds 是單一狀態在本次計算已過的整秒，達到持續時間即停止套用。省略時視為玩家確認仍有效，不以聊天時間推算。可直接勾選仍有效的外部狀態，不要求角色已學。沒有明確來源時，魔法省悟只使用原生開關，selected_level 記錄指定等級，actual_level 可為 null。
- 摘要的 buff_status 列出這兩項的 active、available_level、selected_level 及已知時限。available_level 反映目前已學和當下裝備授予的等級。比較和換裝保留相同的施放記錄。再次施放或時間改變時更新原始輸入再建立。其他技能沿用既有規則。

## 使用方式

從原有 create_character_build 輸入開始。新欄位皆可省略。查已學技能用 search_skills，傳入 job_id 和 learned=true。搜尋結果包含客戶端名稱、原生名稱、代碼、等級上限和前置。查 BUFF 仍用 buffs=true。兩種 ID 不能混用。

以下是局部欄位示例。實際計算還要提供職業、等級、配點、裝備、攻擊技能和目標。示例不會自動套用。

~~~json
{
  "learned_skills": {"5450": 5, "5456": 1},
  "buffs": [{"name": "贖罪", "level": 3}],
  "combat_state": {"ap": 0, "rescue_angel": false, "use_client_supplements": false}
}
~~~

- learned_skills 的鍵是十進位技能 ID 字串，值是整數。省略的技能視為未學，原生裝備仍可授予技能。拒絕跨職業、超過等級上限和無效 ID。技能點依階段由高到低核算，先支付本階技能，餘額可以支付早期技能。不能把早期未用點數分給後期。任務技能沿用原版免計規則。缺少前置或可用點數不足時保留模擬並警告，不自動補點。character_trace.point_groups 列出每組來源 funded_by、剩餘與缺額，point_budget 彙總總額和用量。未提供配點而公式依賴 GSklv 時提示可能缺項。
- buffs 和舊 buff_ids 擇一。每項選 id 或 name，可加 level。原版互斥規則仍有效。天使之賜福、加速術、神威祈福、贖罪會先比對鎖定版 SkillDescript.lub 的最高級與原版固定效果，再依指定台服等級取值。舊 ID 沿用原腳本。心神凝聚依生效技能等級。僅有 UseSkill 的效果保留 requested_level、available_level 和 active，actual_level 為 null，沒有持續時間模擬。
- combat_state.ap 記錄當前 AP，不觸發技能或套用乘數。no_death_bonus 與原生開關同步，衝突時拒絕。沒有預設隨機觸發。只有明確設定 rescue_angel=true、已學救援天使並配戴對應石頭，才按鎖定台服說明補入使用者確認仍在時限內的效果。無法確認條件時列為未支援。
- use_client_supplements=true 可依台服客戶端補入原被動表缺少、有明確等級列的 ATK、MHP、MSP。現有匹配為 NV_BREAKTHROUGH。原腳本優先，不重算已有被動。受治癒量與其他缺少獨立被動紀錄的技能另列。補充來源見 character_trace.supplements。混服模式拒絕台服補充。
- 裝備以實際道具 ID 指定。服飾石放入對應服飾載體的 cards。原生同名時以 item_ids 保留欄位與 ID，單次計算的資料視圖排除未選同名項。沒有 ID 時回報候選。消耗品、錯誤部位、相同石頭重複以及同一次原生計算需同名不同 ID 時拒絕。
- 隨機附魔可直接提供原文與數值，欄位見下節。
- 儲存 create_character_build 原始輸入及輸出的 build、overrides、include_kro。新欄位使用原生戰鬥資料與版本標記。變更資料或模式時用原始輸入重建。換裝用 prepare_build 整件替換，清空舊附魔、來源與同名 ID。compare_builds、explain_build_difference、optimize_equipment 以同一模型重算。

## 沒有道具 ID 的隨機附魔

卡片及有 ID 的固定附魔仍放在 cards，隨機能力獨立放在裝備的 random_options。每行可用遊戲原文，或明列 line（從 1 開始）和 text。只知道第二條也可以單獨輸入。同時有多個附魔來源時，從 get_enchants 選擇 box。舊版 confirmed_options 的 code、value、source、box 仍可使用，兩種欄位擇一。source 可用 player、game_ui、replay。只填玩家確認過的實際值，不能用可選範圍推定滿值。

~~~json
{"左手(盾牌)":{"item":28945,"random_options":[{"line":2,"text":"攻擊後延遲-3%"}]}}
~~~

以上只示範格式，換裝時須同時帶上該部位原有的精煉、品級與卡片。其他裝備採用同一格式，例如 random_options 可填入一行「STR + 2」。額外能力使用遊戲內顯示的方向和單位。不要把本體或精煉效果重填。ASPD +1 是固定值，攻擊後延遲 -1% 是百分比，技能後延遲則是另一個效果。

1. get_enchants 分頁回傳 random_option_sources，包含已知詞條、行號、上下限、離散可選值和來源。可按 query 查文字或效果代碼。官網專頁線索見 tw_check.enchant_search_url，連結本身不代表已核實。僅按台服正式裝備名稱加「附魔 site:ro.gnjoy.com.tw」查詢，人工核對公告的裝備、材料、適用版本、分組及範圍。不要傳送角色資訊。
2. 先使用鎖定的原生 Lapine 表，缺表時使用 tw_random_options.json 的補充規則。targets 對應裝備 ID 和附魔材料 ID，詞條沒有物品 ID。required 指必有的行號，rows 每行為 group、option_code、min_value、max_value，可指定 value_choices。來源登記在 source。新增同類裝備只要補資料，無須改傷害公式。
3. 台服詛咒騎士盾牌、血腥騎士盾牌依使用者提供的附魔表補入兩行可選範圍。第一條可有變詠減少 1–5%，第二條可有攻擊後延遲減少 1–5%。沒有填寫的行保留為待確認。附魔材料對應沿用鎖定台服道具資料。此表沒有機率資訊。
4. 效果名以 AddRandomOptionNameTable.lua 辨識，數字效果只接受 EnchantName.lua 內核准的原生呼叫。缺少專屬表時，可按玩家確認的已知效果試算，標記該裝備的適用性與範圍未核實。碰到未辨識或有歧義的效果，將原文保留在 unresolved_enchants，避免代猜。拒絕任意 Lua、公式與越界值。角色換裝時要移除舊詞條。

## 結果解讀

| 欄位 | 意義 |
| --- | --- |
| calculation_status | complete 表示未偵測到缺項，partial 保留有警告的結果，failed 或 insufficient_data 不應顯示零傷害。輸入錯誤另回 MCP 錯誤 |
| missing_components、unsupported_effects、unresolved_items、warnings | 缺少欄位、未支援效果、待確認道具與原生警告。含警告的候選另列於 flagged_not_ranked |
| character_trace.skills、effective_skill_levels、used_skills | 各技能已學及實際等級、授予候選來源與主動開關。候選來源只表示腳本有相符宣告。兩種讀取函式共用原生等級表 |
| character_trace.items、weapon、buffs、combat_state | 位置、道具 ID、腳本來源、武器等級、精煉、品級、BUFF 貢獻與條件 |
| stat_summary.stats、status、effect_trace | 基礎、Job 及裝備加成，MHP、MSP、ASPD 和逐條來源 |
| damage.breakdown.rows、damage.skill_timing | 前後 MATK、武器、攻擊屬性、目標屬性、種族、體型、階級、倍率、技能增傷與詠唱冷卻。展示列會重疊，不能直接連乘 |
| character_trace.defenses | 按原生種族、全種族、階級和來源彙總。MDEF 以 100% 顯示上限，原核心超過 99% 回傳倍率 1。MRES 自成一項，上限 50%。前 MDEF 減算另列 |
| damage.raw_segments、damage.segments、character_trace.hits | 負 hits 的主段先求整次，再除以段數截斷，乘回段數一次。顯示以 total_damage_min 和 total_damage 為準。組合技能保留原分段結果 |

## 複驗與限制

執行 scripts/verify.sh 時自動跑通用原版測試。本機如已放置 .private/character-regression.json，另跑完整案例和本機 MCP 複驗。使用此案例的程序只向回環地址發送，記錄不輸出使用者配裝。其他機器無私有樣本時明示略過。升級時先保留原預期再分析差異，避免用新輸出自動覆寫舊基準。GitHub 付費工作流程仍受擁有者開關控制。

test_character.py 以原版 Stage19 產生配點再直接呼叫未改動的 calculate_character_build，與適配器的輸入路徑核對。只在相同的原版資料條件下比較完整狀態，另驗證台服資料補充。此比對共用一個上游核心。Landgris 未完成獨立機體計算，遊戲傷害尚無實測證據。來源版本與使用授權見 THIRD_PARTY_NOTICES.md。
