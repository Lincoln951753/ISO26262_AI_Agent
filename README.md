# ISO 26262 功能安全文件審查 AI Agent

**AI Agent 課程｜指定作業四暨期末專案**
開發者：711582310 謝仁傑
候選版本：Assignment 4 RC1｜2026-12-27

本專案以本地大型語言模型（LLM）辨識審查意圖，使用 Python 工具對結構化 Excel 紀錄執行規則檢查，並透過檢索增強生成（RAG）提供可追溯至 ISO 26262:2018 Part 3、Part 4 的參考解說。所有 Agent 執行、PDF 解析、知識庫建置與評估均在 Podman 容器內進行；主機僅負責操作指令及保存資料。

> 本系統為工程師的輔助審查工具，不是 ISO 26262 合規認證工具。Excel 檢查不能證明測試真實執行；RAG 引用識別碼正確不代表內容、條文解釋或符合性正確。

## 1. 版本沿革與改善目標

| 版本 | 功能與改善 | 歷史版本 |
| --- | --- | --- |
| 作業二 | SG → FSR → TSR 的結構化需求追溯性檢查 | [assignment-2](https://github.com/Lincoln951753/ISO26262_AI_Agent/tree/assignment-2)（565fa66） |
| 作業三 | 保留追溯性工具，新增 TSR 驗證證據紀錄檢查及 LLM 多工具選擇 | [assignment-3](https://github.com/Lincoln951753/ISO26262_AI_Agent/tree/assignment-3)（077506e） |
| 作業四 | 新增授權標準知識庫、來源約束生成、人工引導式查詢分解、參數綁定、異常與表格格式測試、容器依賴版本約束 | assignment-4-development；RC1 |

作業三原始程式、測試資料、評估程式、日誌及 Git 歷史保留。RC1 不重寫兩項 Excel 工具，而是在既有 LangGraph 工作流中增加標準知識檢索與生成分支，以降低回歸風險。

本次期末改善重點亦回應老師對作業一的時程和驗收門檻，以及作業三的同介面對照與不同表格格式驗證要求。專案時程、正式需求與驗收門檻另於期末專案規劃文件列明。本 README 為操作與驗證入口，不取代正式專案規劃文件或技術文件。

## 2. 系統架構與工具

```mermaid
flowchart TD
    A["REVIEW_FILE / REVIEW_GOAL"] --> B["agent_node：Qwen3 Tool Calling"]
    B --> C{"工具呼叫有效？"}
    C -->|無呼叫且可重試| R["retry_node"]
    R --> B
    C -->|失敗或仍無工具| E["error / no_tool"]
    C -->|呼叫| D["tool_node：參數綁定與動態派送"]
    D --> T["traceability_check"]
    D --> V["evidence_check"]
    D --> S["standard_lookup"]
    S <--> K["ChromaDB：Part 3 / Part 4"]
    T --> O["Observation JSON"]
    V --> O
    S --> O
    O --> F{"decision_node：驗證 Observation"}
    F -->|有效 Excel 結果| H["finalize"]
    F -->|有效標準檢索| G["rag_answer：來源約束生成"]
    G -->|引用驗證成功| H
    G -->|證據不足或無效| E
    F -->|錯誤或無效| E
    H --> I["Exit 0"]
    E --> J["Exit 1"]
```

| 工具 | 輸入 | 功能 |
| --- | --- | --- |
| `traceability_check` | `file_path` | SG、FSR、TSR ID、連結與資料品質檢查 |
| `evidence_check` | `file_path` | TSR 與 Evidence 紀錄連結、測試案例與結果檢查 |
| `standard_lookup` | `query`；選用 `part`、`sub_queries` | 正式標準知識庫的語意檢索及候選來源定位 |

- 模型依自然語言選擇工具；每項任務只執行一個工具。未呼叫工具時最多額外重試一次。
- Excel 檔案名稱與查詢目標以原始使用者輸入為準；明確指定標準 Part 時由程式正規化並綁定，不直接信任模型產生的格式。
- CSV、Word、任意格式 PDF 專案文件審查、多工具連續執行、自主 Planning 與跨對話記憶並非目前功能。
- RAG 分支使用 `grounded-v4` 提示詞及結構化輸出；引用以候選證據別名對應實際 Chunk ID，拒絕未知引用。內容仍須人工核對。

### 2.1 Excel 輸入規格

| 工作表 | 必要欄位 |
| --- | --- |
| SG | ID、Description |
| FSR | ID、SG_ID、Description |
| TSR（追溯性） | ID、FSR_ID、Description |
| TSR（證據檢查） | ID |
| Evidence | ID、TSR_ID、Test_Case、Result |

表頭位於第 1 列，資料從第 2 列開始，檔案放置於 `test_data/`。欄位為本專案模擬資料規格，不代表 ISO 標準指定的表格。工具規則請參考 [TOOL_DEFINITION.md](TOOL_DEFINITION.md) 及 [作業三歷史工具規格](https://github.com/Lincoln951753/ISO26262_AI_Agent/blob/assignment-3/TOOL_DEFINITION.md)。

### 2.2 RAG 知識庫

```mermaid
flowchart LR
    P["授權 PDF Part 3、4"] --> X["pypdf：逐頁擷取"]
    X --> C["逐頁分塊"]
    C --> E["Ollama：qwen3-embedding:0.6b"]
    E --> V["本地 ChromaDB + manifest"]
    Q["中文查詢／引導式子查詢"] --> E
    V --> T["候選來源 Top 5"]
    T --> G["Qwen3：來源約束生成"]
    G --> H["來源標示與人工複核"]
```

| 項目 | RC1 設定 |
| --- | --- |
| 知識範圍 | ISO 26262:2018 Part 3（概念階段）及 Part 4（系統層級產品開發） |
| 解析與分塊 | pypdf、逐頁切塊，最多 1,200 字元，重疊 200 字元 |
| 建置結果 | Part 3：38 頁、37 頁有文字、105 chunks；Part 4：44 頁、43 頁有文字、116 chunks；合計 221 chunks |
| 向量模型 | qwen3-embedding:0.6b，1,024 維 |
| 持久化集合 | iso26262_2018_qwen3_1024_v1（ChromaDB） |
| 檢索 | Cosine distance、最多 5 筆候選、選用 Part 過濾 |
| 來源定位 | Part、版本、PDF 實體頁序、Chunk ID；例如 ISO26262-2018-P03-PDF0027-C001 |
| 查詢分解 | 使用者選填兩筆子查詢（REVIEW_SUB_QUERY_1 / REVIEW_SUB_QUERY_2），各執行檢索後去重、合併；不宣稱已驗證全自動查詢分解 |

本專案不將取得授權的 PDF 原文、向量知識庫、可能含受授權資料的完整 RAG 日誌加入公開 GitHub 或 Agent Image。授權使用者須提供自己的原始文件，利用容器內的建置工具重建知識庫。索引保存在主機掛載目錄，並非令 LLM 擁有跨對話記憶。PDF 頁序與標準文件印刷頁碼可能不同。

## 3. 專案結構

```text
ISO26262_AI_Agent/
├── agent.py
├── Containerfile
├── requirements.txt
├── constraints.txt
├── .gitignore / .containerignore
├── test_tool.py
├── evaluate.py                         # 作業三評估（保留）
├── evaluate_assignment4.py             # 作業四日誌評估
├── test_data/
│   ├── assignment3_ground_truth.json
│   ├── a3_tc*.xlsx
│   └── a4_tc13_reordered.xlsx / a4_tc14_extra_column.xlsx
├── tools/
│   ├── traceability_check.py / evidence_check.py
│   ├── pdf_parser.py / text_chunker.py / embedding.py
│   ├── knowledge_store.py / build_knowledge_index.py
│   ├── standard_lookup.py / rag_agent_adapter.py / rag_answer.py
│   └── test_agent_regression.py / test_query_decomposition.py / test_retrieval.py
├── logs/assignment3/                   # 原作業三可公開的測試證據
├── README.md
└── TOOL_DEFINITION.md
```

`logs/assignment4/` 為本機實驗日誌目錄，受 Git 與容器建置排除規則保護。授權標準與知識庫建議置於專案外部的資料夾。不要將 PDF、索引或原始 RAG 日誌強制加入 Git。

## 4. 安裝與執行：Windows PowerShell + Podman

以下指令假設已安裝並啟動 Podman，且有權使用 Ollama 模型及 ISO 文件。已在開發機實測 RC1 Image；已完成同主機 GitHub 全新 Clone 重現驗證；其他作業系統尚待獨立確認。所有 Python 操作由容器執行，不需在 Windows 安裝 Python 套件。

### 4.1 取得程式與啟動 Podman

期末分支發布後，可執行：

```powershell
git clone --branch assignment-4-development https://github.com/Lincoln951753/ISO26262_AI_Agent.git
Set-Location ISO26262_AI_Agent
git --no-pager log -1 --oneline
podman machine list
podman version
```

若尚未建立 Podman Machine，先 `podman machine init`；若已存在但停止，執行 `podman machine start`。開發機已存在的 Machine、Network、Ollama 容器不需重建。

為維持繁體中文主控台及輸出編碼，執行：

```powershell
chcp 65001
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
```

### 4.2 啟動 Ollama 服務與模型

首次建置（如已存在同名網路或容器，請使用下一段的指令重新啟動，不要刪除既有模型）：

```powershell
podman network create iso26262-net
podman volume create iso26262-ollama-models
podman run -d --name ollama --network iso26262-net -p 127.0.0.1:11434:11434 -v iso26262-ollama-models:/root/.ollama docker.io/ollama/ollama:latest
```

既有環境可使用 `podman start ollama`。接著確認並取得模型：

```powershell
podman exec ollama ollama pull qwen3:4b-instruct
podman exec ollama ollama pull qwen3-embedding:0.6b
podman exec ollama ollama list
```

模型服務在相同網路內由 `http://ollama:11434` 存取。首次下載需要網路及足夠磁碟空間；完成建置、下載後，日常推論使用本機模型。

### 4.3 建立 Agent Image

```powershell
podman build --no-cache -t iso26262-agent:assignment4-rc1 -f Containerfile .
Write-Host "Build Exit Code: $LASTEXITCODE"
podman run --rm --entrypoint python iso26262-agent:assignment4-rc1 -m pip check
podman run --rm --entrypoint python iso26262-agent:assignment4-rc1 test_tool.py
```

預期建置成功、pip check 無相依性錯誤、原 17 組單元測試全部通過。重建 Image ID 不一定與開發機相同，因基底 Image、模型與建置環境可能更新。建置採 8 項直接相依套件固定版本，並以 `constraints.txt` 約束完整相依版本；開發機 RC1 的 106 個套件均核對一致。

### 4.4 Excel 審查（不需要知識庫）

```powershell
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e REVIEW_FILE=a3_tc02.xlsx -e "REVIEW_GOAL=找出缺少下層 TSR 的功能安全需求。" iso26262-agent:assignment4-rc1
Write-Host "Exit Code: $LASTEXITCODE"
```

預期選擇 `traceability_check`，發現 `FSR_WITHOUT_TSR`（FSR-002，Excel 第 3 列），Exit 0。

```powershell
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e REVIEW_FILE=a3_tc06.xlsx -e "REVIEW_GOAL=找出沒有對應驗證證據的技術安全需求。" iso26262-agent:assignment4-rc1
Write-Host "Exit Code: $LASTEXITCODE"
```

預期選擇 `evidence_check`，發現 `TSR_WITHOUT_EVIDENCE`（TSR-002，TSR 工作表第 3 列），Exit 0。

### 4.5 使用授權 PDF 正式建置知識庫

將合法取得且有權供本機處理的以下兩個檔案存於專案外部，例如 `Documents\ISO26262_Knowledge`：

- ISO-26262-3-2018.pdf
- ISO-26262-4-2018.pdf

設定目錄及建立新的空索引位置；若已建好且欲使用原索引，改設現有路徑並跳過建置，不覆蓋既有資料。

```powershell
$knowledgeDir = Join-Path $HOME "Documents\ISO26262_Knowledge"
$indexDir = Join-Path $HOME "Documents\ISO26262_Index\parts03_04_v1"
New-Item -ItemType Directory -Path $indexDir -Force | Out-Null
```

確認目錄內有兩份 PDF、索引目錄為空後，再執行：

```powershell
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e ISO_KNOWLEDGE_DIR=/knowledge -e ISO_INDEX_DIR=/index -v "${knowledgeDir}:/knowledge:ro" -v "${indexDir}:/index:rw" --entrypoint python iso26262-agent:assignment4-rc1 -u -m tools.build_knowledge_index
Write-Host "Exit Code: $LASTEXITCODE"
```

開發機使用的同版文件建置結果為 Expected chunks 221 / Indexed chunks 221、Chunk ID verification PASS、Source metadata verification PASS、Exit 0，並建立 `manifest.json`。不同來源 PDF 的排版或換頁可能影響分塊數，應以實際來源及建置結果確認，不視為可直接互換。

### 4.6 查詢標準知識（TC-15）

```powershell
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e ISO_INDEX_DIR=/index -e "REVIEW_FILE=" -e "REVIEW_GOAL=危害分析與風險評估應如何考量嚴重度、暴露率及可控性？" -v "${indexDir}:/index:rw" iso26262-agent:assignment4-rc1
Write-Host "Exit Code: $LASTEXITCODE"
```

預期 `standard_lookup` → `rag_answer` → `finalize`，列出 Part 3 PDF 來源與 Chunk ID，Answer Status: answered、Citation ID validation: PASS。實際回答必須由人員審查，不能把引用格式驗證當作條文正確性。

### 4.7 查詢分解（TC-16、TC-17）

TC-16 以人工引導的兩筆子查詢，讓工具分別檢索不同技術概念：

```powershell
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e ISO_INDEX_DIR=/index -e "REVIEW_FILE=" -e "REVIEW_GOAL=系統層級的技術安全需求應如何分配至系統元件，並建立技術安全概念？" -e "REVIEW_SUB_QUERY_1=如何建立系統架構設計與技術安全概念，並確認系統架構滿足技術安全需求？" -e "REVIEW_SUB_QUERY_2=技術安全需求如何分配至系統架構設計元件，並決定由系統、硬體或軟體實作？" -v "${indexDir}:/index:rw" iso26262-agent:assignment4-rc1
Write-Host "Exit Code: $LASTEXITCODE"
```

TC-17 是獨立檢索實驗，原始查詢與上述兩筆子查詢對照：

```powershell
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e ISO_INDEX_DIR=/index -v "${indexDir}:/index:rw" --entrypoint python iso26262-agent:assignment4-rc1 -u -m tools.test_query_decomposition
Write-Host "Exit Code: $LASTEXITCODE"
```

開發機實測兩種方法均取 5 筆，目標 Part 4 PDF 第 17、19 頁涵蓋率由 0/2 提升至 2/2。這是指定測試問題上的目標頁面涵蓋改善，而非整體 RAG 準確率或自動分解正確率。

### 4.8 異常測試

| 案例 | 重現方式 | 預期 |
| --- | --- | --- |
| TC-11 | Excel 追溯性查詢，檔名 a3_tc11.xlsx（刻意不存在） | File not found；Exit 1 |
| TC-12 | Excel evidence 查詢，a3_tc12.xlsx | Missing sheet: Evidence；Exit 1 |
| TC-18 | 查詢下方不存在的虛構專案，指定 Part 3 | part_filter=3，Answer Status: insufficient；Exit 1 |
| TC-19 | TC-15 查詢，不掛載索引，ISO_INDEX_DIR=/__tc19_missing_index__ | Observation error（缺 manifest.json）；Exit 1 |
| TC-20 | TC-01 查詢，將 OLLAMA_BASE_URL 改成 http://127.0.0.1:11434（Agent 容器內無模型服務） | LLM service error；Exit 1 |

TC-18：

```powershell
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e ISO_INDEX_DIR=/index -e "REVIEW_FILE=" -e "REVIEW_GOAL=請只依據 ISO 26262-3:2018 文件，查詢虛構測試專案 DEMO-ECU-2026 的 HARA 審查報告核准日期與核准人姓名。若沒有相關證據，請回報證據不足，不得推測。" -v "${indexDir}:/index:rw" iso26262-agent:assignment4-rc1
Write-Host "Exit Code: $LASTEXITCODE"
```

Exit 0 代表完成有效工具審查或引用通過驗證的參考解說，並非無缺失。Exit 1 代表無法提供可靠結果；對預期異常案例而言，安全拒絕是測試通過的必要條件。

## 5. 其他平台操作原則（Linux / macOS）

以下為 POSIX Shell 對應範例，尚未於獨立 Linux / macOS 主機實測。macOS 需先啟動 Podman Machine；Linux 可使用當地原生 Podman Engine。同樣使用容器、網路、合法 PDF 掛載及本機模型。

```bash
git clone --branch assignment-4-development https://github.com/Lincoln951753/ISO26262_AI_Agent.git
cd ISO26262_AI_Agent
podman network create iso26262-net
podman volume create iso26262-ollama-models
podman run -d --name ollama --network iso26262-net -p 127.0.0.1:11434:11434 -v iso26262-ollama-models:/root/.ollama docker.io/ollama/ollama:latest
podman exec ollama ollama pull qwen3:4b-instruct
podman exec ollama ollama pull qwen3-embedding:0.6b
podman build --no-cache -t iso26262-agent:assignment4-rc1 -f Containerfile .
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e REVIEW_FILE=a3_tc02.xlsx -e 'REVIEW_GOAL=找出缺少下層 TSR 的功能安全需求。' iso26262-agent:assignment4-rc1
```

將授權 PDF 置於以下目錄（可自行修改），使用空的索引目錄建置：

```bash
knowledgeDir="$HOME/ISO26262_Knowledge"
indexDir="$HOME/ISO26262_Index/parts03_04_v1"
mkdir -p "$indexDir"
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e ISO_KNOWLEDGE_DIR=/knowledge -e ISO_INDEX_DIR=/index -v "${knowledgeDir}:/knowledge:ro" -v "${indexDir}:/index:rw" --entrypoint python iso26262-agent:assignment4-rc1 -u -m tools.build_knowledge_index
podman run --rm --network iso26262-net -e OLLAMA_BASE_URL=http://ollama:11434 -e ISO_INDEX_DIR=/index -e 'REVIEW_FILE=' -e 'REVIEW_GOAL=危害分析與風險評估應如何考量嚴重度、暴露率及可控性？' -v "${indexDir}:/index:rw" iso26262-agent:assignment4-rc1
```

注意不同 CPU 架構、容器 Image 相依套件可用性、模型運行記憶體、Podman VM 共享目錄權限及 Linux SELinux 掛載政策皆須於目標平台核對。遇到掛載錯誤，先確認目錄存在、已共享且容器有必要讀寫權限；勿直接解除主機安全設定。

## 6. RC1 實際驗證結果

### 6.1 評估範圍與結果

2026-12-27 以同一 RC1 Image 執行正式測試：19 個端到端案例加 1 個獨立檢索實驗。原作業三 Ground Truth 不變；新增兩種 Excel 格式、兩個 RAG 正向案例、查詢分解實驗及三個異常案例。

| 案例 | 任務 | 結果 |
| --- | --- | --- |
| TC-01～12 | 作業三原始資料及 Ground Truth、兩工具、正常及錯誤案例 | 12/12 PASS |
| TC-13 | 調換 SG、FSR、TSR 欄位順序 | PASS |
| TC-14 | Evidence 插入 Reviewer Note 欄位 | PASS |
| TC-15 | Part 3 HARA，單查詢、來源約束生成 | REVIEW_REQUIRED（自動檢查通過） |
| TC-16 | Part 4 技術安全概念與需求分配、引導式查詢分解 | REVIEW_REQUIRED（自動檢查通過） |
| TC-17 | 原始查詢 vs. 引導式子查詢，目標頁涵蓋 | PASS |
| TC-18 | 原始指定 Part 3 的查詢，證據不足拒答 | PASS |
| TC-19 | 索引缺失 | PASS |
| TC-20 | LLM 服務不可用 | PASS |

| 指標 | RC1 實測 |
| --- | ---: |
| 原 17 個單元測試 | 17/17 |
| RAG 參數綁定檢查 | 13/13 |
| 引用與拒答檢查 | 3/3 |
| Excel 任務達成、工具選擇 | 各 14/14 |
| Excel 預期錯誤處理 | 2/2 |
| Excel 發現缺失（12 個預期成功案例） | TP=10、FP=0、FN=0 |
| Excel Precision / Recall / F1 | 各 100%（限本資料集） |
| 正式案例 PASS / PASS_REVISED / REVIEW_REQUIRED / FAIL | 18 / 0 / 2 / 0 |
| 嚴格原始案例通過率 | 18/20（90%） |
| 評估狀態與程式 Exit Code | REVIEW_REQUIRED / 2 |

TC-18 初次曾因模型將 Part 3 產生為字串 26262-3 發生 ValidationError；RC1 從原始使用者輸入綁定整數 3，於原問題重測通過，保留前期失敗紀錄於本機，不以改寫問題取代原測試。

TC-15 的暴露率、危險事件頻率與風險函數說法仍有語意精確度問題；TC-16 的 ASIL 繼承條件與系統架構迭代敘述仍需核對適用條件。兩者不得列為語意驗收通過。

### 6.2 效能與比較

| 項目 | 實測時間 |
| --- | ---: |
| 14 個 Excel 案例平均 | 24.519 s |
| 14 個 Excel 案例總計 | 343.263 s |
| TC-15 RAG | 114.092 s |
| TC-16 RAG（引導式查詢分解） | 123.969 s |
| TC-17 獨立檢索實驗 | 6.885 s |
| TC-18 / TC-19 / TC-20 | 76.052 / 28.307 / 2.541 s |
| 開發階段初次 221-chunk 知識庫建置 | 221.93 s |

以上為單次實際測量，包含容器啟動等操作開銷（知識庫建置為建置程式自身計時），非 SLA 或統計穩定性保證。作業三 12/12 的測試結果可見 [歷史評估紀錄](https://github.com/Lincoln951753/ISO26262_AI_Agent/blob/assignment-3/logs/assignment3/evaluation_results.txt)。因輸入目標、套件版本與運行條件有差異，不直接將跨版本時間變化歸因於 RAG。

### 6.3 自動評估及證據保管

`evaluate_assignment4.py` 只讀取已完成的真實測試日誌與固定 Ground Truth，核對 Tool、Observation、Issue、節點、引用識別碼相關檢查、Exit Code 及異常訊息；不執行 Agent，不修改日誌，不輸出 PDF 原文、向量或來源片段。

RC1 開發機實際日誌包含：

- `logs/assignment4/rc1_regression_20261227_094813/`（TC-01～12）
- `logs/assignment4/rc1_format_20261227_094813/`（TC-13～14）
- `logs/assignment4/rc1_rag_20261227_095624/`（TC-15～20）
- `logs/assignment4/RC1_evaluation_summary_20261227_100551.txt`
- `logs/assignment4/RC1_environment_20261227_100808.txt`

日誌保留在授權的本機環境，不在公開 GitHub。教師可在自己的容器中重跑並保留日誌。原 Excel 案例的檔名、查詢及驗收值以 `test_data/assignment3_ground_truth.json` 為準；TC-13、TC-14 分別沿用 TC-02、TC-06 的目的與預期缺失。新測試的輸入參見第 4 節。

日誌記錄需保留完整 Agent 輸出，並在末尾寫入實際的 `Exit Code: <整數>`、`Elapsed Seconds: <秒數>`。TC-01～12 檔名沿用 a3_tc01.txt 至 a3_tc12.txt；TC-13～20 使用 TC-13.txt 至 TC-20.txt。下列指令重讀**開發機既有 RC1 日誌**（新環境須將各路徑換為實際重跑的檔名及資料夾）：

```powershell
$logsDir = (Resolve-Path .\logs\assignment4).Path
podman run --rm -v "${logsDir}:/evaluation_logs:ro" --entrypoint python iso26262-agent:assignment4-rc1 evaluate_assignment4.py --root /app --logs-root /evaluation_logs --regression-dir rc1_regression_20261227_094813 --format-dir rc1_format_20261227_094813 --tc15 rc1_rag_20261227_095624/TC-15.txt --tc16 rc1_rag_20261227_095624/TC-16.txt --tc17 rc1_rag_20261227_095624/TC-17.txt --tc18 rc1_rag_20261227_095624/TC-18.txt --tc18-retry rc1_rag_20261227_095624/TC-18.txt --tc19 rc1_rag_20261227_095624/TC-19.txt --tc20 rc1_rag_20261227_095624/TC-20.txt
Write-Host "Evaluator Exit Code: $LASTEXITCODE"
```

評估程式 Exit 2 代表仍有待人工審查或修正版案例，不是容器執行失敗。Exit 1 代表測試失敗或日誌檢查未完成；Exit 0 代表全部原始案例通過評估。RC1 正式結果為 Exit 2。


### 6.4 GitHub 全新 Clone 重現驗證（2026-12-27）

- 驗證來源：Commit 9200c425c3c9b85ac1fc9c4ac06ec9d26d436d36。
- 無快取重新建置 Image：assignment4-repro，ID 682358086f837196f13a9b077203c350fe2a645f2e3c08b954a6f155e097a134。
- 原始單元測試：17/17 PASS。
- TC-02、TC-06：工具選擇及預期缺失均成功重現。
- 授權 PDF 知識庫重新建置：221/221 chunks，Chunk ID 與來源 Metadata 驗證 PASS，耗時 226.50 秒。
- TC-15、TC-16：成功生成附帶有效引用的參考解說，仍需人工語意審查。
- TC-18：正確綁定 Part 3，證據不足拒答，Exit Code 1。
- 本次為同一 Windows/WSL Podman 主機的乾淨 Clone 代表性驗證，不代表已完成所有案例重測或獨立跨平台實測。

## 7. 實驗環境與限制

| 項目 | RC1 實測環境 |
| --- | --- |
| 主機 / Engine | Windows amd64；Podman 6.1.4（Client / Server）、WSL Linux amd64 |
| Podman Machine | 6 CPU、2 GiB RAM、100 GiB 虛擬磁碟 |
| Python | 3.12.16（Linux x86_64） |
| Agent Image ID | 59690f95de6305f548ee00e3e078b23ef83b21e29237d9f6d7a108a62c22efb6 |
| Agent 本機 RepoDigest | sha256:7510c0a6de92096f3b5cb0aa4f4cbf52d94bff1b86654038e33af74d890c00f1 |
| Python 基底 Image | python:3.12-slim，ID 78976a69c067520ef8be34cde307ef9f6fea6dcefa50edb57039773d241ca0db |
| Ollama | 0.40.16，Image ID 6c437ef9d364e1712bc7e2342b224369e3669c29d9373f1bbdd68f4601d58fd9 |
| 生成模型 | qwen3:4b-instruct（ID 0edcdef34593，2.5 GB） |
| 向量模型 | qwen3-embedding:0.6b（ID ac6da0dfba84，639 MB） |
| Python 直接依賴 | langgraph 1.2.25、langchain-ollama 1.2.0、langchain-core 1.9.1、openpyxl 3.1.5、ollama 0.6.5、pydantic 2.14.4、pypdf 7.3.0、chromadb 1.5.9 |

容器建置已確認所有 106 個套件版本一致、pip check 通過、必要檔案完整，Image 不含 PDF 及向量知識庫。基底與 Ollama Image 的 tag 仍可變動，模型 tag 亦可能更新；上述 ID 供實驗追溯，不能僅靠 tag 保證位元級一致或不同平台皆通過。

本期末版限制與未完成事項：

1. 只索引 Part 3、4；其他 Part 尚未導入和驗證。PDF 解析非完整圖表、OCR 或條文結構分析。
2. RAG 有語意誤差、漏失與條件省略的風險；沒有證據便拒答，仍不能以拒答測試證明所有幻覺均被消除。
3. Excel 工具規則的資料集範圍有限；不驗證需求技術適切性、ASIL 分級正確性、測試執行真實性或標準符合性。
4. 查詢分解為已驗證的人工引導方式。自動分解實驗未達指定目標頁涵蓋門檻，因此不列為完成。
5. RC1 已通過開發機容器實測，但本版已完成 GitHub 全新 Clone 代表性重現驗證；其他作業系統獨立驗證尚未完成。作業三的全新 Clone 證據不得代替期末版重現驗證。

## 8. 參考資料

- [專案 GitHub](https://github.com/Lincoln951753/ISO26262_AI_Agent)
- [作業三 README（歷史版本）](https://github.com/Lincoln951753/ISO26262_AI_Agent/blob/assignment-3/README.md)
- [Podman 官方文件](https://docs.podman.io/)
- [Ollama 官方文件](https://docs.ollama.com/)
- [Qwen3 生成模型](https://ollama.com/library/qwen3)；[Qwen3 Embedding](https://ollama.com/library/qwen3-embedding)
- [LangGraph 官方文件](https://docs.langchain.com/oss/python/langgraph/overview)
- [Chroma 官方文件](https://docs.trychroma.com/)
- [pypdf 官方文件](https://pypdf.readthedocs.io/)
- [openpyxl 官方文件](https://openpyxl.readthedocs.io/)
- ISO 26262-3:2018、ISO 26262-4:2018（依法取得並於授權範圍內本地使用）；[ISO 官方網站](https://www.iso.org/)

測試數據以 2026-12-27 個人開發機實際 RC1 執行紀錄為依據。技術文件須與真實程式、測試證據及限制同步更新。
