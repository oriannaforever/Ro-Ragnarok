# RO 裝備計算器私人站點增量更新

用於既有 JavaScript 站點。此包提供輔助函式、驗收與參考實作。實際線上引擎位於另一份私有原始碼，需在該站點的開發環境整合。保留僅限本人、現有權限及原生引擎。不得公開、開啟付費服務或將私人回歸資料放進前端、日誌、Git 或部署資源。

1. 在伺服器採用 tools.json 中 17 個工具的介面。保留原站點所有者檢查和官網優先規則。先讀 character.md。reference/ 內的 Python 僅供對照，不必在站點啟動 Python。
2. 在 create_character_build 匯入選定職業完整的 Stage19 nodes。每次計算建立獨立 createSkillContext。接上兩個等級讀取函式。將授予技能的預處理接到 enable，主動施放接到 use。被動按原 skillbuff 資料執行一次。BUFF 等級資料僅按 reference/character_state.py 的核實條件補入，列明來源。不要改寫公式或把所有已學技能設為開啟。
3. 以 selectItemById 選中實際資料。仍要驗證部位與服飾石腳本，保留 item_ids。預處理、原生腳本及套裝都用相同的 ID。裝備更換、比較與最佳化都必須重建上下文，不要保留失效的套裝或詞條。preflight 與計算都拒絕任意 Lua 或自訂公式。
4. 依 character.md 匯出角色、狀態、來源、缺項及實際等級。保留原生的負段數處理。checkSplitCast 只用於驗收只有單一主段的負 hits。makeQueue 供已驗證身份的私有伺服器使用。限制同時 2 次、排隊 4 次，逾時明示 BUSY。若底層共用可變狀態，先限制為 1 次。出隊再查權限，保留每分鐘限制。
5. 跑 node --test character-test.mjs，再以真實私有工具呼叫器驗證。call(name, args) 應回傳 structuredContent。以另行提供的私有樣本在測試範圍呼叫 verifyCharacter(call, fixture)，自測結果不含使用者配裝。對照舊三例可用 verify.mjs 和 fixtures。不得把預期答案送入計算函式。最後僅在原站點私人範圍更新，刷新 MCP 清單，回報版本與實測結果。若無權更新，保留待驗狀態。
