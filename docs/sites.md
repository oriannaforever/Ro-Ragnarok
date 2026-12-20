# Plus 私人 Sites 驗收

## 已安裝版本與本倉庫

依擁有者提供的 2026-12-14 第 2 版部署記錄，Sites 已安裝且僅本人可用。其 JavaScript 版由另一個私有開發環境部署，原始碼提交不在本倉庫。變更此處的 Python 程式不會自動更新該站。不要將私人網址、完整記錄、個人識別資料或遊戲資料庫提交到 Git。

- 部署記錄列出 17 項工具自檢，Worker MCP 對照 58/58、20 種職業 75/75。僅有摘要，未逐筆重驗。兩組單次傷害、道具 600030 名稱、核心版本、提交和資料版本均已與本機獨立基準核對。
- 本倉庫以 Node MCP SDK 記憶體傳輸呼叫 Python，實測物理、魔法、換裝各 31 欄一致。精簡自測另在無網路、唯讀、非 root 的容器通過。這些證據無法代替線上 JavaScript 完整欄位對照、實際客戶端調用或遊戲實測。
- 台服資料查證優先使用 [GNJOY](https://event.gnjoy.com.tw/Ro/RoItemSearch)。2026-12-14 雲端網路規則已生效。GNJOY 實際回應 HTTP 403 驗證頁。以這次回應重播官網失敗情境，並即時取得 [RagnaPlace 台服 600030](https://ragnaplace.com/zh-t/ro/tw/item/600030) 的公開連結預覽。名稱、說明摘要去除顏色碼及空白後與引擎一致。官網條目及已部署站點的連線仍未驗收。

## 一般聊天

| 客戶端 | 使用者實測 | 證據 |
|---|---|---|
| 電腦版 | 2026-12-14 通過 | 使用者回報 `passed=true`，物品名稱與兩組傷害區間均符合下列基準。尚未獨立檢視工具調用記錄。 |
| 網頁版 | 待驗 | 尚未收到結果 |
| 手機版 | 待驗 | 尚未收到結果 |

使用同一帳號及工作區，在網頁、電腦及手機各開一個新對話，選取「RO 裝備計算器」後送出下列訊息。

> 執行 engine_info，verify=true。只回報物品名、物理和魔法傷害區間及是否通過。

分別確認有本次工具調用和對照結果。道具 600030 為黯淡冰晶雙手巨劍 [1]，物理 1,854,496–1,974,270，魔法 809,520–1,114,656。不要將測試答案放在測試問題中。若未出現調用或該端不支援，保留待驗狀態。只保留端別、時間、版本、是否有調用和結果。不要收集登入畫面、憑證或裝置識別碼。

依 [Sites 說明](https://help.openai.com/en/articles/20001339-creating-and-using-chatgpt-sites)、[託管插件](https://help.openai.com/en/articles/20001547-hosting-a-plugin-with-chatgpt-sites) 與[插件支援範圍](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt)，實際功能取決於帳戶、客戶端及平台額度。已安裝版本無須重新上傳插件或分享。未經確認不得付費或公開。

## 維護者複驗

在具備授權的私人環境按 docs/deploy.md 準備鎖定資料和 .private/native。若已備妥，直接執行以下檢查。

```sh
sha256sum -c fixtures/native.sha256
node sites/reference.mjs | diff -u fixtures/verification.json -
python sites/package.py
```

**RO-Sites-Plugin-0.6.0-alpha.4.zip** 包含建置期來源鎖定清單、校驗工具、施法與換裝的 JavaScript 處理、完整機體、跨階技能點與無道具 ID 隨機附魔。先備妥已校驗的上游，再用 `python sites/package.py --update-only` 單獨打包。按 [UPDATE.md](../sites/UPDATE.md) 在原站草稿合併，保留擁有者權限。此更新包不含完整資料庫或現有原站引擎。原站需用鎖定來源重建資料並驗證。雲環境網路設定的發布不會更新站點程式碼。

**RO-Sites-P0.zip** 適用於已存在的 JavaScript 站點。附帶 [P0.md](../sites/P0.md)、校驗程式、模擬網頁測試、三份合成輸入及參考摘要。保留既有部署，使用站點真實分派程式執行核對。若修改線上程式，需先驗證私有預覽和回滾點，再由擁有者確認費用及存取範圍、私下更新。

**RO-Sites-Private.zip** 是本機參考實作的原始碼包，需 Linux、Node.js 22+、Python 3.12 及子進程權限。依包內 START.md 於私有建置環境執行 prepare.py、npm ci --ignore-scripts --no-fund、npm test。17 項唯讀工具取自 server.py 和 docs/tools.json。套件不含上游資料、使用者資料、憑證或外部 Worker。程式碼有變動時先重建並複驗。此包不能直接匯入插件目錄。

## 可選的 GNJOY 查詢

Node 參考實作 createRoServer({isOwner}) 預設不聯網。測試方法見 [P0.md](../sites/P0.md)。僅在確認網站條款、實際回應格式、主機授權及測試均滿足要求後，才由服務端加入 enableGnjoy: true。這個開關不接受工具輸入。開啟時只有 get_item 標為 openWorldHint，台服模式才會送出單一道具 ID。不得外送角色資料、登入狀態或查詢文字。isOwner 從平台驗證身份，每次清單或調用均需通過，禁止直接公開 bridge.mjs。

配接器僅支援已標示欄位的公開 HTML 表格及原網址的 GET 查詢表單。僅接受 HTTPS 固定來源，禁止重導向，官方上限兩次讀取，每次 1 MiB。遇 HTTP 403 立即回報 access_denied，停止官方查詢。拒絕未知格式及多重命中。文字吻合不構成效果腳本或遊戲內驗證。遇到失敗時回報官網未核實，保留快照與原始警告，不得改公式。


若伺服器另有權限，可同時設定 enableGnjoy: true 和 enableRagnaPlace: true。只在單件台服查詢遇到官方資料缺漏、衝突或無法存取時讀取 RagnaPlace 公開預覽一次。官方與第三方共用 4 秒逾時，前者最多 2.6 秒。只解析前 128 KiB 內的頁首，固定網址和台服 ID，拒絕重導向。tw_check.status 始終屬於官網，第三方結果僅見 tw_check.reference。預覽比對不能更新資料庫。禁止批量調用。若需使用 [RagnaPlace 資料 API](https://ragnaplace.com/zh-t/api)，須另行向該站申請並核准專案金鑰，本專案未配置或使用。
