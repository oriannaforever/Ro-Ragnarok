# RO 裝備計算器 MCP v0.5.1-dev

**部署前開發版，非已安裝插件。** 不包含個人裝備規範、角色、職業、BUFF、首領或一般怪的固定設定。不修改原版遊戲傷害公式。

## V0.5.1 可靠性修正

- 核心啟動前拒絕無法核對或不符合指定 commit 的上游版本；這是 HEAD 版本檢查，不是所有工作樹檔案的完整性驗證。
- 空字串裝備視為空欄，不接受空欄精煉、卡片、品級或備註。
- 缺失、非有限值、負數、反向傷害區間均標為不可用，不當成成功計算。
- 快照比對中的 null/null 或非有限數值不算驗證通過；布林值不當成傷害數字。
- 未改動原版公式、工具接口及個人配裝設定。此版未增加已驗證的原版計算功能。

## 本版功能（19 個 MCP 工具）

| 工具 | 功能 |
|---|---|
| engine_info | 原版核心版本、資料筆數、職業/素質欄位、部位及 commit |
| search_items / get_item | 裝備、卡片、原始描述與效果腳本 |
| get_enchants | 原版附魔表、欄位、條件及選項 |
| search_skills / get_skill | 原版技能、公式、段數、完整資料列 |
| search_jobs | 職業 ID 與資料 |
| search_monsters / get_monster | 怪物列表、原版可用快取及防禦等明細 |
| create_character_build | 明確角色素質、技能、目標及裝備轉原版 CharacterBuild |
| prepare_build | 以 ID 或精確名稱更新部位；清除被替換部位的舊卡片、附魔、備註及品級 |
| calculate_build | 原版完整角色狀態、傷害範圍、技能時間及效果來源 |
| compare_builds | 基準與最多 24 個候選方案獨立重算 |
| generate_equipment_candidates | 依原版部位搜尋、分頁生成候選清單 |
| optimize_equipment | 對指定部位候選組合進行笛卡兒積窮舉（單次至多 256 組）；排序、警告及錯誤分列 |
| explain_build_difference | 原版傷害拆解欄位與效果來源差異；不假定每一欄都是獨立乘區 |
| compare_engine_snapshots | 對兩個獨立結果的指定等義欄位比較、差異及容差 |
| landgris_status / landgris_native_compute | 選用經授權的 Landgris 相容 Worker；原始 ATK/MATK/ASPD 輸入/輸出，未自動轉換完整配裝 |

## 直接呼叫方式

1. `engine_info` 查詢欄位定義；`search_jobs`、`search_skills`、`search_items`、`get_item`、`get_enchants` 查詢實際 ID、詞條及附魔。怪物快取缺失時明確提供目標數據，不猜測數值。
2. 優先使用原版計算器匯出的完整 CharacterBuild JSON。也可呼叫 `create_character_build`，提供 `job, base_level, job_level, stats, equipment, skill_id, skill_level` 及 `target` 或 `monster_id`。`stats` 為 STR/AGI/VIT/INT/DEX/LUK/POW/STA/WIS/SPL/CON/CRT 十二個原始配點；`target` 為 size, element, element_lv, race, class, def, defc, res, mdef, mdefc, mres。數字編碼應使用原版資料，不能猜。自選 BUFF 使用 `buff_ids` 或 `native_fields`；未指定則不新增。原版技能、精煉品級、裝備穿戴及角色等級合法性仍需核對。
3. 裝備格式示例（僅格式，不是已核實的完整配裝）：`{"頭上":{"item":400551,"refine":12,"grade":"A","cards":[300915]}}`。卡片與附魔使用原版最多四個欄位，按實際順序提供。`prepare_build` 的替換為整件替換，沒有填入的舊卡、舊精煉、舊附魔、舊備註均不繼承。只改卡片時需重新提供該部位其他選項。
4. `calculate_build` 使用 `create_character_build` 回傳的 `build`、`overrides`、`include_kro`。傷害缺失為未算出，不等於零。`include_kro` 是原版混合資料模式，不是純韓服保證。
5. `compare_builds` 接收 `base`、`variants=[{"label":"候選","equipment":{...}}]`；`explain_build_difference` 回傳原版拆解及來源。目標或技能不一致時不輸出提升百分比。`optimize_equipment` 接收 `groups={"頭上":[整件規格1,整件規格2],"鞋子":[整件規格3,整件規格4]}`，會重新計算所有四個組合。排名依最大、最小或區間中點傷害；區間中點不是統計期望值。帶警告或失敗的結果與乾淨排名分開；不保證整個遊戲的全域最優解，也不把原版警告直接視為不合法。

## Landgris 依賴與限制

檢視 https://github.com/Landgris/ROCalculator 提交 `39d1fe89988330994bb72f3c1d6f563c343ce330`（gh-pages）。`index.html` 中的 `BuildComputeATKInput()`、`BuildComputeMATKInput()` 及 `FetchAndApplyASPD()` 使用 `/compute-atk`、`/compute-matk`、`/compute-aspd`；原作者的 `tools/golden/skill_context.mjs` 也要求 Worker 可用。單靠公開前端不能重現全部運算。專案有 GPL 文本，但 package.json 標示 ISC；發布前確認程式和資料各自適用授權。

本版不預設公用 Worker URL、不嘗試繞過限流/授權；由部署者設定 `LANDGRIS_WORKER_URL` 指向自己控制或已獲許可的相容服務（HTTPS 或本機 HTTP）。原始輸入需由相應前端生成。部分技能須多次呼叫及前端後處理；例如連鎖閃電的四段相加。沒有完成 Python 配裝到 Landgris 完整配裝的自動映射，也沒有取得並驗證 Worker 源碼。`compare_engine_snapshots` 不能自動證明兩個結果使用相同輸入或來自聲稱的版本。

## 本地啟動及部署

需 Python 3.12、Git、網路。上游源碼與資料不隨此包散布，請先核對原版授權與資料來源。上游： https://github.com/z2911902/ROItemSearchApp ，鎖定提交 `28e122903326b24bb718d0b81764013688f114bc`；已讀源碼中核心版本 v0.22.13。

```sh
python setup_upstream.py
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python cli.py info
python server.py
```

預設 MCP Streamable HTTP：`http://127.0.0.1:8000/mcp`。可用 Dockerfile 建置；預設僅本地測試。Docker 的 HOST=0.0.0.0 只供容器連線。**服務沒有內建認證，不得直接暴露公網。** 對外部署需 HTTPS、身份驗證（與 ChatGPT 連線方式相容）、資源/請求大小及逾時限制。尤其需要審查上游對自訂公式、Lua 備註及覆寫欄位的處理；只允許可信使用者存取。是否能在 ChatGPT Sites 運行 Python、載入完整資料或提供相容 MCP transport 必須實測；如不支援，使用合適的外部 Python 容器服務。

原版資料保留其授權；setup_upstream.py 不覆蓋已有未提交改動。更新時應使用獨立目錄、鎖定新提交並重新驗證；本版無自動更新或回滾執行器。

## 驗收流程（部署前必做）

- `python -m compileall -q .` 和 `python -m unittest discover -s tests -v`：適配層及本地假 Worker HTTP 合約測試，與實際遊戲傷害驗證不同。
- `python cli.py calculate request.json`：`request` 含 `build` 與 `overrides`；另有 `create`、`prepare`、`compare`、`optimize`、`explain` 子命令。
- 從原版計算器獨立記錄實際輸出及完整機體，建立 `fixture.json`，含 `build, overrides, include_kro, reference, fields, tolerance`。`fields` 格式為 `[{"primary":"damage.total_damage","reference":"max_damage"}, ...]`。至少核對最大傷害，建議也核對最小傷害、ASPD、咏唱及防禦。不提供虛構 golden 值。
- `python verify_native.py fixture.json` 比對原版獨立基準；`python preflight.py --fixture fixture.json --mcp-url http://127.0.0.1:8000/mcp` 進行核心、版本、獨立結果及 MCP 工具發現/呼叫檢查，任何未驗證項均返回非零。
- 完整驗收涵蓋一般/首領、物理/魔法、附魔、不同種族/體型/屬性、ASPD、MDEF/MRES、換裝清除、套裝重新判定、失敗時不返回偽造傷害。先確認真實結果一致，再發布到 ChatGPT。

## 開發環境中的真實驗證結果

- 37 項適配層／本機模擬 HTTP 測試通過；Python 語法檢查通過。
- GitHub DNS 無法解析，完整上游庫未克隆；環境未安裝 MCP SDK。未進行原版資料庫實際載入、實際傷害、真 Worker、雙引擎一致性、DPS 模型、MCP 端到端或 ChatGPT Sites 部署驗證。
- `preflight.py` 在當前環境故意返回失敗（核心、SDK、獨立基準、MCP endpoint 均未準備）。V0.5.1-dev 是功能源碼開發版，不是生產驗收完成的 V1.0。不要將測試中的假數值視為真實遊戲數據。
