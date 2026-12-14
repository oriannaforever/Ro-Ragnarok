# RO 裝備計算器 · 私人原站更新

在現有 Sites 專案套用兩項修正。沿用站點、插件識別碼、MCP 路徑、擁有者身分驗證、僅本人存取、授權和限流設定。保留目前版本以便回退。不要建立副本、分享、公開、增加外部服務或啟用付費資源。此包提供原站編輯用的程式與設定，不能直接在插件目錄匯入。

## 合併方式

1. 將 character.mjs 放在伺服器端。先合併現有實作，保留已上線的功能。reference/ 是 Python 參考碼，站點沿用原有 JavaScript 引擎，不啟動 Python 程序。附魔表和技能樹都從原站已鎖定的台服資料讀取。勿將遊戲資料、身分資料或金鑰傳到前端。
2. 依工具名稱合併 tools.json 的 17 個唯讀介面，對齊輸入驗證、處理器和輸出。重點是 engine_info、get_enchants、create_character_build、prepare_build、calculate_build 和共用換裝邏輯。插件沿用原有站點綁定。合併 plugin-update.json 描述、版本、範例和 usage.md 使用規則，保留本站的權限設定。
3. 僅於原站程式已接好相應功能時，才在 engine_info 的 character_features 回報 random_options（台服）和 later_points_for_earlier_skills。缺少資料或無法完成接線時，保留原站版本，明示缺項。不得把工具描述更新當作功能上線。

## 一、無道具 ID 的隨機附魔

從原站伺服器的台服原表建立兩份以效果代碼為鍵的對照表。labels 取自 AddRandomOptionNameTable.lua，templates 取自 EnchantName.lua。allowedFunctions、supplements 分別載入本包 allowed-functions.json 和 tw_random_options.json。全部為伺服器受信任輸入。使用原有的表格解析器，不執行文字或動態程式碼。

~~~js
import {createOptionAdapter, createSkillContext} from './character.mjs';
const adapter = createOptionAdapter({labels, templates, allowedFunctions, supplements});
~~~

- 查詢時以已解析的裝備 ID 與台服資料呼叫 `adapter.describe({itemId, item, boxes}, {query, offset, limit})`。boxes 是該裝備全部原生 Lapine 來源（含 profile.rows）。合併 random_option_sources 到 get_enchants 的 result，保留原有固定附魔。enchant_search_url 放入 tw_check，僅作官方公告搜尋入口，沿用原站的官網優先及核實狀態。
- 建立與換裝時，把部位的 random_options 另存為可序列化的 confirmed_options，保留原始記錄，不佔用 cards。替換整件裝備時，先清除該部位舊詞條。拒絕自訂 note、函數、公式和同時提供兩種欄位。以已驗證的裝備、部位、精煉及來源執行下列步驟。
- 在實際計算、比較與最佳化時，對每份機體建立獨立效果上下文。只在裝備效果結算時套用一次。下方 applyNativeEffect 代表原站既有的函數分派器，請對接其實際介面。不可執行玩家傳入的字串，亦不可在通用裝備腳本與詞條欄重複加入同一筆。

~~~js
const rolls = adapter.prepare({itemId, boxes, refine, includeKro}, spec);
for (const {name, args} of rolls.effects) applyNativeEffect(name, args);
~~~

- 回傳 confirmed_options[slot] = rolls.records。把 rolls.missing 的行號加入 unresolved_items，附上 rolls.warnings。空缺不推測，有缺項或未核實範圍時標記 partial。服飾石、卡片及固定附魔維持原辦法。欄位對照見 character.md。

## 二、跨轉職技能點

從角色職業的完整 Stage19 技能樹讀取 nodes、groups。把未獲裝備加成的 learned_skills 傳給 `createSkillContext(learned_skills, nodes, groups)`，由同一份上下文處理原版技能讀取及授予。不要把裝備授予技能當作已分配點數。

取 `context.snapshot()` 的 point_groups 和 point_budget，替換逐階超額判斷。後期點數先供本階使用，剩餘可支付前期技能。任務技能免計。僅對 shortfall 大於零的階段報點數不足，保留前置及等級檢查。在摘要中附上 point_budget，詳細結果用 character_trace.point_groups 列出 funded_by。

## 三、通用計算規範 V2.0

將 calculation-standard-instructions.mjs 作為原站伺服器端模組。合併其 calculationStandardInstructions 到現有 MCP initialize 的 instructions（SDK Server 選項 instructions，或平台等效欄位），保留現有權限與安全說明，並同步 usage.md 的調用規則及 calculation-standard-v2.md 全文至插件。不要新增角色、裝備、技能、素質、目標或門檻預設，不改傷害引擎、原工具參數或工具清單。若平台不支援 initialize instructions，須在插件調用指引完整綁定上述規則並明示限制。

僅在規範確實接線後，正常 engine_info（verify=false）回傳 calculation_standard_version: "2.0"；verify=true 的自測回執保持原格式。此欄僅證明規範配置版本，不代表每次結果都已合法或精算驗證。保留既有站點及插件 ID，不替換完整站點程式。更新後以新對話確認普通 engine_info 標記和實際調用指引，另由維護者確認完整機體、不同職業、套裝非強制及未達施法條件候選的處理。不以任何個人構築預設作為全域規範。

## 更新範圍

依擁有者要求，本次不執行回歸測試或傷害自檢。完成接線後在原站依平台權限私下部署，更新原插件並刷新 MCP 工具清單。回報實際站點版本及是否已刷新，分開說明待驗狀態。若需要擁有者在原站完成發布，停在原站的私人草稿並告知。
