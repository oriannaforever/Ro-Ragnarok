# 來源與授權清單

| 來源 | 核實結果與處理 |
|---|---|
| [z2911902/ROItemSearchApp](https://github.com/z2911902/ROItemSearchApp/tree/8dfcd5dadc599ec2f25f1319440aa6efce234b39) | README 與 LICENSE 指程式碼為 GPL v3.0。執行時另取用，未修改其源檔。若散布結合成果，先確認 GPL 相容性、保留授權與作者，備妥完整對應源碼、變更及建置安裝腳本。 |
| 遊戲客戶端衍生表、腳本、文字、圖示、商標、USER/KRO 修訂及怪物快取 | 上游明列第三方權利保留。快取含 Divine Pride 相關資料，職業表亦引用 rAthena。逐項確認來源、網路服務及再分發權限前不得對外提供。未將檔案放入 Git、鏡像或插件。 |
| [Landgris/ROCalculator](https://github.com/Landgris/ROCalculator/tree/39d1fe89988330994bb72f3c1d6f563c343ce330) | README 與 gpl-3.0.txt 指 GPL 3，package.json 標 ISC。待作者釐清適用範圍。僅檢閱前端，未納入其程式或呼叫第三方 Worker。連鎖閃電有四次合計後處理。 |
| [Python 套件](docs/dependencies.md) | 鎖定 40 項套件並列出已安裝 wheel 授權資訊。散布前逐一核對內含庫、授權文字與通知，另審 Python、Debian 與基礎鏡像系統套件。 |
| 自有適配層、樣例與原創幾何圖示 | 來源為使用者提供的 0.5.1-dev 與本次修改。須確認權利鏈及原始貢獻者許可。若整合構成 GPL 衍生作品，可評估 GPL-3.0 相容方案，由擁有者批准後另行授權。 |

GitHub 可讀性無法證明第三方資料有再散布權。基準輸出留在授權機器，Git 僅收測試參數、校驗值及摘要。公開任何摘要前也應審核。未向第三方寄送資料或尋求授權。

Sites 私有配接器使用 @modelcontextprotocol/sdk 1.32.2（MIT）、Ajv 8.20.0（MIT）、parse5 8.1.1（MIT）及其相依套件 entities 9.0.0（BSD-2-Clause）。Node 的直接及間接版本和完整性值見 sites/package-lock.json。建置包不含 node_modules，再散布前核對其相依套件與授權文字。
