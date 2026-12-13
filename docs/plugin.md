# 私人接入與公開前檢查

草稿參照 [OpenAI plugins 清單範例](https://github.com/openai/plugins/tree/31d70cc1dabdeb08f4e12e9b2209de4d262e7f96) 的 .codex-plugin/plugin.json 與 .mcp.json。包含原創圖示、說明和技能。工具註解與參數由 MCP 發現，快照見 tools.json。執行 python scripts/package_plugin.py 產出單獨草稿，預留 .invalid 位址不可連線。未認證為 ChatGPT 可安裝格式。

1. 確定已授權、不增加費用的常駐主機、網域、TLS 和 OAuth 提供者。由管理員核准 client_id、回呼與本人 sub，完成 HTTPS preflight。用 `python scripts/package_plugin.py --origin "$RO_ORIGIN" --client-id "$PUBLIC_CLIENT_ID"` 產生候選包，僅允許公開客戶端識別碼。
2. 依當時官方規則與帳號介面確認[私人插件](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt)、[遠端 MCP](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)、[Sites](https://help.openai.com/en/articles/20001547-hosting-a-plugin-with-chatgpt-sites)。沒有直連權限時，先實測 Sites 私人橋接是否能安全委派 OAuth 及存取後端。不可嵌入固定令牌。未核准前不發布 Site。匯入副本不授予後端權限。
3. 擁有者登入、安裝及授權，普通網頁新聊天選取 @RO 裝備計算器，查道具 600030，再用測試機體重現報告。核對工具記錄、版本、傷害與撤權。第二個合資格帳戶需獨立授權後重驗，不以分享連結代替。
4. 開源與插件目錄分開審批。先核清第三方權利、GPL 義務、依賴與自有授權，審核 Git 歷史、容器和範例。再完成域名驗證、品牌審核、支援渠道、隱私與條款網址、授權測試帳戶、真實功能驗收、[認證](https://developers.openai.com/plugins/build/auth)、[MCP 規格](https://developers.openai.com/plugins/build/mcp-server)、[送審](https://developers.openai.com/plugins/deploy/submission)及[審查](https://developers.openai.com/plugins/deploy/app-review)。需另獲擁有者明確批准才可提交、公開或收費。

**隱私草案**　僅處理工具參數、授權身份和必要的配額資訊。不要求遊戲帳密，不保存機體、完整對話或請求正文。運算後銷毀工作進程。管理員可撤銷存取、移除允許清單。平台、託管方及選用外部 Worker 各有獨立資料政策。公開前明定資料控制者、地區、保存期限和刪除聯絡管道。

**使用條款草案**　私人非官方試用，結果為估算，請自行核對遊戲資料。不得嘗試繞過授權、抓取整庫或干擾服務。無永久免費、可用性或準確度保證。支援由私有倉庫維護者提供，公開支援入口待定。
