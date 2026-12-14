# RO 裝備計算器 MCP · 0.6.0-alpha.3

私人開發版。非官方第三方整合，與 Gravity、遊戲營運商及上游作者無隸屬關係。模型結果僅供參考。擁有者提供的紀錄顯示 Sites 第 2 版已私人安裝。此倉庫維護 Python 參考實作，線上 JavaScript 版另行部署。詳見[驗收範圍](docs/sites.md)。

## 使用

構築、傷害計算與換裝比較採用 [RO 台服装备构筑与伤害计算通用规范 V2.0](plugin/skills/equipment/references/calculation-standard-v2.md)。規範只約束方法，不固定任何玩家機體、套裝或門檻。MCP 初始化說明和插件調用規則綁定此版本；正常 engine_info 的 calculation_standard_version 僅表示規範配置，不代表計算已驗證。現有獨立部署的 Sites 需依 [UPDATE.md](sites/UPDATE.md) 同步後才生效。

完整機體可傳 learned_skills、buffs、combat_state。後期技能點可補前期技能。沒有道具 ID 的隨機附魔用裝備的 random_options 傳入原文和數值。搜尋跨轉職技能時指定 job_id 和 learned=true。實際施放效果及裝備授予等級分開顯示。請先查看 calculation_status，再解讀傷害。詳見[完整機體與追蹤欄位](docs/character.md)。

直接查詢道具、技能或魔物 ID。要比較兩套裝備，請提供一套完整機體與一份差異。預設以台服資料加上鎖定版 USER 修訂計算。選用 include_kro 才會混入韓服資料。缺值時先確認，無法計算與零傷害分開處理。

台服裝備說明優先查 [GNJOY 官方道具查詢](https://event.gnjoy.com.tw/Ro/RoItemSearch)。Python MCP 的 `tw_check` 提供官方入口。Node 配接器預設關閉外部讀取。已核對 RagnaPlace 台服單件預覽。GNJOY 仍需網頁驗證，官網資料未核實。用戶端如有網頁權限，依[查證順序](plugin/skills/equipment/SKILL.md)核對。傷害計算仍依鎖定引擎，若有差異須另行標示。

| 類別 | 19 個工具 |
|---|---|
| 資料版本與欄位 | engine_info |
| 道具、卡片、附魔 | search_items、get_item、get_enchants |
| 職業、技能、BUFF | search_jobs、search_skills（buffs=true 查 BUFF）、get_skill |
| 目標 | search_monsters、get_monster |
| 建立、替換、計算 | create_character_build、prepare_build、calculate_build |
| 比較與篩選 | compare_builds、generate_equipment_candidates、optimize_equipment、explain_build_difference |
| 比對快照 | compare_engine_snapshots |
| 選用的第二引擎 | landgris_status、landgris_native_compute（預設停用） |

預設搜尋 5 筆。MCP 單次計算回傳摘要，detailed=true 取完整來源、效果與拆解。比較預設最多 4 個候選，窮舉預設預算 16 組、只列前 3 名。只計算指定項目，超預算會拒絕，不自動加選。比較相同技能、等級、攻擊屬性與目標。中點不代表期望值，段數已反映在合計，拆解列可能重疊。未驗證 DPS。

## 開發及自託管

限已獲授權的私人環境。先閱讀 [資料與授權](THIRD_PARTY_NOTICES.md)。使用 Linux、Git、Python 3.12，容器另需 Docker BuildKit 和 Compose v2.24+。在專案根目錄執行。

```sh
bash scripts/setup.sh
. .venv/bin/activate
mkdir -p .private
python cli.py create fixtures/physical.json > .private/example.json
python cli.py calculate .private/example.json
```

範例均為人造測試輸入。原版可重現基準在本機另外生成。見[部署與維護](docs/deploy.md)、[簡體使用說明](docs/zh-CN.md)、[驗收紀錄](docs/acceptance.md)、[工具結構](docs/tools.json)、[插件及公開前檢查](docs/plugin.md)。問題回報與貢獻見 [CONTRIBUTING](CONTRIBUTING.md) 和 [SECURITY](SECURITY.md)。

**English.** Private, unofficial RO equipment calculator using a pinned Python engine. Run the setup script in an authorized Linux environment, then follow the self-hosting guide. Data, credentials and third-party code are excluded. No guaranteed game accuracy or permanent free hosting.
