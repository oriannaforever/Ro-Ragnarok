# 私人部署與維護

## 既有安裝升級

先備份目前設定和原始機體輸入。新版本在獨立工作目錄執行以下重現步驟，使用新的 upstream、.private/snapshot 及 .private/native。不要覆蓋舊版，也不要讓不同版本共用原版參考輸出。保留既有身分驗證設定。暫存驗收可用 `RO_PORT=8767 docker compose -p ro-stage up -d --wait` 和 `bash scripts/verify.sh http://127.0.0.1:8767/mcp`。核對版本、data_tree、時限與破防後，依下方回滾方式保留可還原的映像與配套快照，再切換服務。更新後從儲存的原始輸入重建機體。

## 重現

在已授權的 Linux 主機，使用 Python 3.12、Git、Docker BuildKit、Compose 2.24 以上。以獨立非管理員帳戶執行，先確認有權使用上游資料，勿在公開 CI 執行。工作目錄為倉庫根目錄，使用預設 upstream 路徑。

```bash
bash scripts/setup.sh
source .venv/bin/activate
scripts/container.sh
docker compose up -d --wait --wait-timeout 75
curl -fsS http://127.0.0.1:8766/readyz
scripts/verify.sh
```

不使用容器時執行 `python scripts/new_access.py`，再以 `RO_ACCESS_FILE=.private/access.json python server.py` 啟動。另一個已啟用虛擬環境的終端執行 `scripts/verify.sh http://127.0.0.1:8765/mcp`。不要同時在同一埠啟動兩份服務。/healthz 為存活探針，/readyz 代表啟動自檢通過。用 preflight.py 加上實際 fixture 和 /mcp 驗證計算。停止容器用 docker compose down。

## 資料流與安全

Streamable HTTP POST → gateway 驗證憑證、來源、大小及配額 → FastMCP → 預載原版資料的 forkserver → 每次工具獨立子進程 → 原版核心。每個換裝方案另建計算上下文；批次只在同一工作進程暫存原版技能 CSV 查詢列的副本，不共用計算結果。停用任意備註、公式、非白名單欄位與網址。Landgris 僅在管理員明確設定已授權的 LANDGRIS_WORKER_URL 後可發送資料，預設留空。

- 本機測試用 .private/token 與存放 SHA-256 對應身份的 access.json。容器掛載 .private/secrets，僅放必要的 access.json 與簽章驗證公鑰。絕不可把 token 放進該掛載、映像、命令列或 Git。撤權時原子替換對應的 access.json，下一次請求立即重讀。開發金鑰不得移往正式環境，勿共用含本機憑證的快照。
- 正式環境使用秘密管理器與外部 OAuth 授權服務。按 .env.example 同時設定 RO_ORIGIN、RO_ISSUER、RO_PUBLIC_KEY、RO_CLIENT_IDS。access.json 改為授權 sub 到獨立配額身份的對應。僅接受 RS256、at+jwt、正確 iss、單一 aud 為 HTTPS 完整 /mcp、核准 client_id、ro:read、有效 iat 和 exp，最長一小時。公鑰輪替後重啟。沒有自建授權端，須由提供者支援授權碼、PKCE S256、註冊與撤權。核對正式客戶端、回呼域名及受保護資源探索。未實測前不開放。
- HTTPS 反向代理只轉發 /mcp 與 /.well-known/oauth-protected-resource[/mcp]，保留 Host、Authorization、Accept，禁止快取、重新導向和記錄正文或憑證。保留內網探針。邊界另設連線及未認證速率限制，封鎖不必要出站。不要直接公開 8765 或 8766。
- 預設每身份每分鐘 60 次 POST（含協議交握），單實例同時 2 請求，128 KiB 請求，8 秒收件、30 秒運算、2 MB 工具結果。CPU 與 768 MiB 位址空間限制作用於計算子進程。容器設定 2 CPU、1 GiB、64 PID；部署前驗證 cgroups 實際生效。429 依 Retry-After 重試。逾時縮小範圍，不採用部分排名。多副本需共享配額閘道。
- 日誌只需狀態計數、耗時與記憶體。監控錯誤率、429、逾時和 RSS。啟動失敗有限重試，失去健康時查核資料校驗與授權，修復後 docker compose restart calculator。未配置外部告警或持久儲存。

## 維護與回滾

管理員確認費用及權利後才可開啟 RO_CI_APPROVED。PR 和 main 執行無資料檢查。另設 RO_NATIVE_APPROVED 並手動觸發 main，才可由具 Docker 權限的一次性私有 ro-private-ephemeral runner 驗收原版。不得在該 runner 上跑不可信 PR。工作流程不推送鏡像、Release 或生產服務。

維護者保留上版映像、唯讀資料快照、驗收摘要與配置。候選上游使用新資料夾，比對授權、資料格式、公式、欄位與版本，審核 integrity.py 固定值。重跑獨立採集，比對舊版差異，審核後才更新 fixtures/native.sha256。測試通過後用不可變版本標籤在暫存環境驗收，取得批准再切換。勿直接覆蓋舊快照。回滾時在原版部署目錄使用對應快照與授權檔，執行 `RO_IMAGE="$PREVIOUS_IMAGE" docker compose up -d --force-recreate --wait`，再跑 scripts/verify.sh。任何不一致即停止接流量。

## 完整機體測試

每個實例預設兩個執行名額與四個等待名額，最長排隊兩秒，出隊重查權限。HTTP 429 以 BUSY 或 RATE_LIMIT 區分，並附 Retry-After。只有私有複驗程式會對開始運算前的 429 按指定秒數重試一次。逾時、參數錯誤及已啟動的計算不自動重送。完整樣本須放在私有測試主機的 .private/character-regression.json，限制本人讀取，永不放入映像。詳見 [character.md](character.md)。
