# 完整機體與傷害驗證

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

- learned_skills 的鍵是十進位技能 ID 字串，值是整數。省略的技能視為未學，原生裝備仍可授予技能。拒絕跨職業、超過等級上限和無效 ID。缺少前置或超過原生分組點數時保留模擬並警告，不自動補點。分組規則不代表遊戲內合法性。未提供配點而公式依賴 GSklv 時提示可能缺項。
- buffs 和舊 buff_ids 擇一。每項選 id 或 name，可加 level。原版互斥規則仍有效。天使之賜福、加速術、神威祈福、贖罪會先比對鎖定版 SkillDescript.lub 的最高級與原版固定效果，再依指定台服等級取值。舊 ID 沿用原腳本。心神凝聚依生效技能等級。僅有 UseSkill 的效果保留 requested_level、available_level 和 active，actual_level 為 null，沒有持續時間模擬。
- combat_state.ap 記錄當前 AP，不觸發技能或套用乘數。no_death_bonus 與原生開關同步，衝突時拒絕。沒有預設隨機觸發。只有明確設定 rescue_angel=true、已學救援天使並配戴對應石頭，才按鎖定台服說明補入使用者確認仍在時限內的效果。無法確認條件時列為未支援。
- use_client_supplements=true 可依台服客戶端補入原被動表缺少、有明確等級列的 ATK、MHP、MSP。現有匹配為 NV_BREAKTHROUGH。原腳本優先，不重算已有被動。受治癒量與其他缺少獨立被動紀錄的技能另列。補充來源見 character_trace.supplements。混服模式拒絕台服補充。
- 裝備以實際道具 ID 指定。服飾石放入對應服飾載體的 cards。原生同名時以 item_ids 保留欄位與 ID，單次計算的資料視圖排除未選同名項。沒有 ID 時回報候選。消耗品、錯誤部位、相同石頭重複以及同一次原生計算需同名不同 ID 時拒絕。
- 不明詞條填入該部位的 unresolved_enchants 字串陣列。get_enchants 的 random_option_sources 列出原生 Lapine 來源和是否有機率表。已從遊戲畫面或回放核對的詞條可改用 confirmed_options 陣列。每項必須含 box（對應的 key）、source（game_ui 或 replay）、code（VAR_PLUSASPD 或 VAR_PLUSASPDPERCENT）及正整數 value。用 enumvar.lua 解析效果編號，檢查目標與精煉範圍。只當作玩家申報資料，不保證可抽到。禁止輸入 Lua、公式或任意備註。
- 儲存 create_character_build 原始輸入及輸出的 build、overrides、include_kro。新欄位使用原生戰鬥資料與版本標記。變更資料或模式時用原始輸入重建。換裝用 prepare_build 整件替換，清空舊附魔、來源與同名 ID。compare_builds、explain_build_difference、optimize_equipment 以同一模型重算。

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
