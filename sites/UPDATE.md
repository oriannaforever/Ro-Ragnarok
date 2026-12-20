# RO 裝備計算器 · 私人原站更新

在現有 Sites 私人草稿合併 0.6.0-alpha.4。沿用站點、插件識別碼、MCP 路徑、擁有者身分驗證、僅本人存取、授權和限流設定。保留目前版本以便回退。不要建立副本、分享、公開、增加外部服務或啟用付費資源。此包提供原站編輯用的程式與設定，不能直接在插件目錄匯入。

## 引擎及資料更新

1. 先讀 native-lock.json。上游為 z2911902/ROItemSearchApp 的 8dfcd5dadc599ec2f25f1319440aa6efce234b39，核心 v0.22.14。既有 v0.22.13 基準為 28e122903326b24bb718d0b81764013688f114bc。比對實際原站版本後合併，保留原站既有功能。原版 version.txt 未隨資料更新，請核對 data_tree 和逐檔 SHA-256。
2. 只在獲授權的私人建置環境執行 `node stage-source.mjs /path/to/checkout ./verified-input`，或有 GitHub 存取權時使用 `node stage-source.mjs --download ./verified-input`。先驗證每個檔案再建立輸出，異常時保留上一版。包內只有來源清單與雜湊，沒有原版資料庫。不得於玩家每次請求時下載。
3. 用原站建置器重建伺服器端資料。更新 TW、USER、附魔與改造、技能及魔物快取，KRO 維持選用且只補缺項。移植核心差異，保留裝備搜尋的效果記錄限制，處理技能樹職業篩選。禁止將新核心的 attack_triggers 或原文公式直接開放給工具輸入。台服應載入 21,460 筆物品、45 個本機魔物明細檔，抽查魔物 22527。用 get_item 按 ID 區分純說明與缺少物品。不要從舊版 build 直接複製 calculation_source。
4. 無法取得來源、缺少原站建置器或校驗不符時，停止該項切換，回報所缺資料。禁止僅修改版本標籤。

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

## 三、施法狀態和換裝

僅台服啟用。將 buffs.mjs 和 timed-buffs.json 放在伺服器端。目錄資料由鎖定版客戶端技能表產生。每次計算建立新的技能上下文。先將裝備名稱解析成台服 ID，再正規化勾選。玩家未勾選的授予技能不可自動施放。

~~~js
import {createTimedBuffs} from './buffs.mjs';
const timed = createTimedBuffs(catalog); // timed-buffs.json
const entries = input.buffs ?? (input.buff_ids ?? []).map(id => ({id:Number(id)}));
const {selected, other} = timed.prepare(entries, resolvedEquipment);
// 只把 other 交給舊的通用 BUFF 迴圈，沿用其等級、互斥與輸入驗證。
// 將 selected 連同已選等級和施法來源存入 build。換裝時保留這份紀錄。
// 在裝備授予結算之後、傷害運算之前，執行一次。
const buff_status = timed.apply(selected, context, applyNativeEffect);
~~~

- 拒絕同時傳入非空 buff_ids 和 buffs。resolvedEquipment 採用各部位的 {item,refine,grade}。applyNativeEffect 使用既有原生效果分派器，將兩項忽視效果記入技能來源。不要再從固定效果表重複加上 25%。傷害計算讀取 context.active(2206)，不要求目前裝備仍授予該技能。cast_item 永不進入目前裝備列表。elapsed_seconds 達到時限時不套用並提示已到期。
- 用 timed.itemTerm 正規化搜尋詞，timed.lookup 正規化這兩項技能或 BUFF 的搜尋。lookup 可依技能 ID 查資料，勾選時只使用 BUFF ID。其他技能沿用舊路徑。get_item 的 buff_grant 取自 catalog.items。保留 get_item 原本的官網優先查證規則。
- 在 calculate_build 的摘要和 character_trace、換裝比較各方案回傳 buff_status。接線成功後，engine_info 才能回報 data_snapshot、precast_magic、timed_buffs、expiatio_level，後三項在 character_features 內。混服模式不得標示台服時限支援。

## 驗收與回退

在建置目錄執行 `node --test buffs-test.mjs`。使用原站實際工具分派器 call(name,args) 執行 verify.mjs 的 verifySite(call, reference, inputs) 及 verify-buffs.mjs 的 verifyBuffs(call, inputs.magic)。reference 為 fixtures/verification.json，inputs 為 fixtures 中的 physical、magic、replacement。應通過 3 組共 93 欄及 5 項狀態檢查。不得將預期結果寫進處理器。若部署需本人確認，停在私人草稿。僅在原站通過核對後，按擁有者授權私下更新並刷新 MCP 清單。若有差異，退回先前私有版本及對應資料。回報真正載入的核心、data_tree、檢查結果與是否完成刷新。
