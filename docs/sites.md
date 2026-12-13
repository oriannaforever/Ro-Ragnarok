# Plus 私人 Sites 路徑

依 [Sites 使用說明](https://help.openai.com/en/articles/20001339-creating-and-using-chatgpt-sites) 與 [託管插件](https://help.openai.com/en/articles/20001547-hosting-a-plugin-with-chatgpt-sites)，Plus 目前包含 Sites 託管，建立與修改使用 Codex 額度。帳戶上限及當下費用提示優先。未經確認不得付費或分享。

維護者先在已授權的開發目錄執行 python sites/package.py，生成 dist/RO-Sites-Private.zip。打包器驗證上游完整樹，再為實際必要子集建立獨立 SHA-256 清單，保留上游 LICENSE 取得步驟。上游檔案、憑證、使用者資料與兩個外部 Worker 相關工具不放入建置包。由 server.py 及 docs/tools.json 產生 17 個函式和描述。修改任一介面後需重建並測試。

在網頁「Work」上傳建置包，提及 @Sites，要求依 START.md 建立僅自己可用的 MCP 插件預覽。先確認帳號和執行環境相容。這不是遠端連線插件 ZIP。此工作區已實測 Linux、Node 24、Python 3.12 標準庫的私有後端，未實測 Sites 的原生註冊、跨裝置調用或託管相容性。不要將本地端口填進 Sites。不符合要求時保留未發布狀態。

預覽測試通過且確定限本人後，擁有者才可私人部署，從插件卡安裝並連接。依 [插件說明](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt) 各端支援可能不同。三端分別選同帳號和工作區，新聊天 @RO 裝備計算器 查 600030 並檢查工具呼叫。未支援的客戶端可嘗試瀏覽器版。

## MCP 註冊與檢查

新版建置包加入 Node 22+ MCP SDK 配接器。依 START.md 於私人伺服器端建置，沿用平台的傳輸及身份驗證。mcp.mjs 會在工具清單和每次呼叫時重新檢查 isOwner，未注入該函式會拒絕建立。不可直接把 bridge.mjs 暴露給客戶端。平台若無法提供可信身份，應停止部署。

npm test 已在解壓後的 Linux 環境以 SDK 記憶體傳輸驗證初始化、17 項唯讀工具、無權身份、輸入過濾、實際道具查詢、物理計算及撤權。這項測試不需要帳號或網路監聽。Sites 真實授權、傳輸與網頁、電腦和手機仍需分別驗收。
