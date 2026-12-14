# RO 裝備計算器私人站點增量更新

用於既有 JavaScript 站點。此包提供輔助函式、驗收與參考實作。實際線上引擎位於另一份私有原始碼，需在該站點的開發環境整合。保留僅限本人、現有權限及原生引擎。不得公開、開啟付費服務或將私人回歸資料放進前端、日誌、Git 或部署資源。

1. 在伺服器採用 tools.json 中 17 個工具的介面。保留原站點所有者檢查和官網優先規則。先讀 character.md 及 usage.md。reference/ 內的 Python 僅供對照，不必在站點啟動 Python。
2. 在 create_character_build 匯入選定職業完整的 Stage19 nodes 和 groups。每次計算建立獨立 createSkillContext(learned, nodes, groups)。用 snapshot() 的 point_groups 與 point_budget 取代舊版逐階上限判斷。只有 shortfall 大於 0 才提示技能點不足。接上兩個等級讀取函式。將授予技能的預處理接到 enable，主動施放接到 use。被動按原 skillbuff 資料執行一次。BUFF 等級資料僅按 reference/character_state.py 的核實條件補入，列明來源。不要改寫公式或把所有已學技能設為開啟。
3. 以 selectItemById 選中實際資料。仍要驗證部位與服飾石腳本，保留 item_ids。預處理、原生腳本及套裝都用相同的 ID。裝備更換、比較與最佳化都必須重建上下文，不要保留失效的套裝或詞條。preflight 與計算都拒絕任意 Lua 或自訂公式。
   - 隨機詞條獨立於 cards。以已核准的台服數字效果對照表建立 names，以 optionProfiles(itemId, boxes, supplements) 合併原生 Lapine 來源與 tw_random_options.json 的補充資料。多來源時依 box 指定，只有原生表缺漏才使用補充資料。不可將玩家提供的表或網頁腳本直接交給計算器。
   - 外部輸入用 random_options，兼容 confirmed_options。先確認部位、來源與精煉，再呼叫 resolveRolls(options, names, profile)。依 records 的 code、value 在原引擎套用一次，保留來源、未填行和缺表警告。換裝時清空舊紀錄。get_enchants 將 enchantSearchURL(item) 放在 tw_check.enchant_search_url。item 來自台服道具表，只使用公開道具名稱。僅提供連結時，仍要標記官網未核實。
4. 依 character.md 匯出角色、狀態、來源、缺項及實際等級。保留原生的負段數處理。checkSplitCast 只用於驗收只有單一主段的負 hits。makeQueue 供已驗證身份的私有伺服器使用。限制同時 2 次、排隊 4 次，逾時明示 BUSY。若底層共用可變狀態，先限制為 1 次。出隊再查權限，保留每分鐘限制。
5. 本次只整合修復，保留原站點私有權限，不執行複測。包內的 character-test.mjs、verify.mjs 與合成資料供日後選用。未實測的項目請標示待驗，只有實際更新線上站點後才能標示已部署。
