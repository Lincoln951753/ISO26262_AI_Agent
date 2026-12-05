# ISO 26262 功能安全文件審查 AI Agent

**AI Agent 課程｜指定作業三：Agent 技術改善與實驗比較**  
**改善主題：Multi-Tool Selection（多工具選擇）**  
**核心技術：** Python、LangGraph、LangChain、Qwen3、Ollama、openpyxl、Podman  
**專案版本：** [GitHub Repository](https://github.com/Lincoln951753/ISO26262_AI_Agent) ｜ [作業二 Baseline](https://github.com/Lincoln951753/ISO26262_AI_Agent/tree/assignment-2)（`565fa66`）  

## 0. 作業三做了哪些改變？

作業二只能執行 SG → FSR → TSR 需求追溯性檢查。本次我選擇改善 **LLM 依自然語言任務選擇工具的能力**，保留既有追溯工具，新增 TSR 驗證證據紀錄檢查工具，讓同一個 Agent 可以處理兩類審查任務。規則化資料檢查仍由 Python 負責，不交由 LLM 猜測。

| 改善項目 | Before（作業二） | After（作業三） | 修改位置 |
| --- | --- | --- | --- |
| 使用者輸入 | `REVIEW_FILE`；固定追溯性目標 | 新增 `REVIEW_GOAL` 自然語言目標；未指定時維持追溯性預設 | `agent.py` / `main()` |
| Tool Calling | 單一工具 | Qwen3 綁定兩個工具，依目標選擇其一 | `agent.py` / `SYSTEM_PROMPT`、`TOOLS`、`bind_tools` |
| 工具執行 | 固定追溯檢查 | 驗證工具名稱與檔名後依 Tool Call 動態派送 | `tool_node()` |
| 審查能力 | SG、FSR、TSR 追溯 | 保留原能力；增加 TSR 與 Evidence 的連結、測試案例及結果檢查 | 新增 `tools/evidence_check.py` |
| Observation 驗證 | 單一工具結果格式 | `selected_tool`、`SUMMARY_KEYS`、工具專屬格式驗證 | `_valid_success()`、`decision_node()` |
| 最終回覆 | 追溯性摘要 | 依實際工具輸出不同摘要；Evidence 加入工作表名稱 | `finalize_node()` |
| 實驗與評估 | 原有正常／異常案例與 17 組單元測試 | 12 組 Before/After 案例、Ground Truth、自動化評估與回歸測試 | `test_data/`、`evaluate.py`、`logs/assignment3/` |
| 既有工具 | `traceability_check.py` | **不修改**；原有 17 組測試仍通過 | `tools/traceability_check.py`、`test_tool.py` |

### 實測成果一覽

| 指標 | Before | After |
| --- | ---: | ---: |
| 任務達成率（擴充後任務集） | 5/12（41.67%） | **12/12（100%）** |
| 原有追溯任務（含異常） | 5/5 | 5/5 |
| 新增 Evidence 任務（含異常） | 0/7（不支援） | **7/7** |
| 多工具選擇正確率 | N/A | **12/12（100%）** |
| Recall / F1-score | 37.50% / 54.55% | 100% / 100% |
| 平均執行時間 | 5.447 s | 6.405 s |

**主要驗收入口：** [完整自動化評估](logs/assignment3/evaluation_results.txt) ｜ [代表案例 TC-06](logs/assignment3/after/a3_tc06.txt) ｜ [17 組回歸測試](logs/assignment3/regression_test.txt) ｜ [工具規格](TOOL_DEFINITION.md)

> 本專案只檢查自訂模擬 Excel 紀錄，不代表實際測試已執行、功能安全已達成或符合 ISO 26262。尚無正式標準條文 RAG、PDF 解析、ASIL 或需求語義判斷。

## 1. 改善動機與技術選擇

我希望將作業二的單一追溯性 MVP 推進為可依任務選擇工具的文件審查 Agent。功能安全需求除上下層連結外，也需要管理需求與驗證紀錄的關係；因此以 Evidence 作為第二種可明確定義規則的審查任務。

選擇 Multi-Tool Selection 而非直接增加 RAG 或完整自主 Planning，是因為目前已有穩定的 Excel 工具與 LangGraph 流程，可以在保留基準的前提下驗證 LLM 的工具選擇能力，並以相同資料集比較功能覆蓋。Evidence Check 是用來承載此技術改善的第二個工具，不是另行宣稱完成正式安全驗證。

## 2. Agent 架構與程式邏輯

```mermaid
flowchart TD
    A[REVIEW_FILE + REVIEW_GOAL] --> B[agent_node: Qwen3]
    B --> C{route_after_agent}
    C -->|Tool Call| D[tool_node: 驗證名稱與檔名]
    C -->|無呼叫且可重試| R[retry_node]
    R --> B
    C -->|仍無呼叫| N[no_tool_node]
    C -->|模型錯誤| E[error_node]
    D --> T[traceability_check]
    D --> V[evidence_check]
    T --> O[Observation JSON]
    V --> O
    O --> F[decision_node: 依 selected_tool 驗證]
    F -->|有效 success| G[finalize_node]
    F -->|error 或無效結果| E
    G --> H[Final Answer / Exit 0]
    E --> I[Error Answer / Exit 1]
    N --> I
```

| 程式位置 | 責任與設計原因 |
| --- | --- |
| `SYSTEM_PROMPT`、`model.bind_tools(list(TOOLS.values()))` | 向模型提供兩工具的用途與單次呼叫約束；不依檔名或案例編號選工具 |
| `agent_node()`、`route_after_agent()`、`retry_node()` | 取得模型 Tool Call；無呼叫時有限重試，最多兩次模型呼叫 |
| `tool_node()` | 只接受一個已註冊工具、字串檔名且與使用者指定一致；以 `TOOLS[name].invoke(...)` 真正執行 |
| `tools/` | Python/openpyxl 檢查實際 Excel；不是 LLM 產生的資料 |
| `selected_tool`、`SUMMARY_KEYS`、`_valid_success()` | 依工具驗證摘要計數、Issue 數量、資料型態及列號；Evidence 另驗證工作表名稱 |
| `decision_node()` | 僅有效 success Observation 進入 finalize；錯誤或不一致結果進入 error |
| `finalize_node()` | 依驗證後的 Observation 組成文字，不另讓 LLM 推測缺失 |

Python Agent 與 Ollama 分別執行在 Podman 容器，透過 `iso26262-net`、`http://ollama:11434` 連線；模型為 `qwen3:4b-instruct`，temperature=0。此架構為**單次任務的多工具選擇 + State-based Decision**，不支援多工具串接、完整 ReAct 或自主 Planning。

## 3. 兩個工具及資料規格

| 工具 | 必要工作表及欄位 | 用途 |
| --- | --- | --- |
| `traceability_check` | SG: `ID`, `Description`；FSR: `ID`, `SG_ID`, `Description`；TSR: `ID`, `FSR_ID`, `Description` | 上下層 ID、引用、缺漏及資料品質 |
| `evidence_check` | TSR: `ID`；Evidence: `ID`, `TSR_ID`, `Test_Case`, `Result` | 驗證紀錄連結、測試案例與 PASS/FAIL 紀錄 |

兩工具均接受 `file_path` 字串（Agent 層只接受 `test_data/` 內的 `.xlsx` 檔名），成功回傳 `status`、`summary`、`issues`；錯誤回傳 `status=error` 與 `message`。詳細規則與所有 Issue 類型見 [TOOL_DEFINITION.md](TOOL_DEFINITION.md)。標題位於第 1 列，資料從第 2 列起。欄位為專案自訂，不是標準指定格式。

`status=success` 與 Exit Code 0 表示完成檢查，即使找到缺失也一樣；`status=error` 與 Exit Code 1 表示未完成，不應產生可靠審查結論。預期錯誤案例正確回報 Exit 1 才是測試 PASS。

## 4. 實驗設計與結果

### 4.1 控制條件與測試資料

- Baseline：Git commit `565fa6649792e95182d79948bcc1d773ce5e2a25`，tag `assignment-2`，實測 Image `iso26262-agent:final`（`7d57096d662e`）。
- After：`assignment-3-development`，無快取建置 `iso26262-agent:assignment3`（`bf0915559382`）。
- 同一 Windows 11 + WSL2 + Podman 主機、同一 Ollama 模型、同一批資料，唯輸入介面不同：Before 固定追溯性任務，After 提供自然語言目標。
- 12 個案例含 11 份 Excel，TC-11 刻意不建立檔案；[Ground Truth](test_data/assignment3_ground_truth.json) 記錄預期工具、缺失與錯誤。兩組正常、八組有缺失、兩組異常。
- 每個正式案例各執行一次；時間包含容器啟動與模型推論，並非單純 Python 工具耗時。正式 Before 使用 UTF-8 重跑紀錄，不混入首次亂碼日誌。

| 案例 | 預期結果（缺失 ID／列） | Before | After | Before s | After s |
| --- | --- | --- | --- | ---: | ---: |
| TC-01 | 追溯正常 | PASS | PASS | 4.856 | 6.780 |
| TC-02 | FSR_WITHOUT_TSR / FSR-002 / 3 | PASS | PASS | 5.575 | 7.920 |
| TC-03 | INVALID_SG_REFERENCE / FSR-002 / 3 | PASS | PASS | 5.666 | 7.142 |
| TC-04 | DUPLICATE_TSR_ID / TSR-001 / 3 | PASS | PASS | 5.411 | 6.237 |
| TC-05 | Evidence 正常 | UNSUPPORTED | PASS | 5.265 | 6.099 |
| TC-06 | TSR_WITHOUT_EVIDENCE / TSR-002 / 3 | UNSUPPORTED | PASS | 5.575 | 6.017 |
| TC-07 | INVALID_TSR_REFERENCE / EV-002 / 3 | UNSUPPORTED | PASS | 5.544 | 6.258 |
| TC-08 | MISSING_TEST_CASE / EV-001 / 2 | UNSUPPORTED | PASS | 5.681 | 5.966 |
| TC-09 | MISSING_TEST_RESULT / EV-001 / 2 | UNSUPPORTED | PASS | 5.587 | 6.195 |
| TC-10 | FAILED_TEST_RESULT / EV-001 / 2 | UNSUPPORTED | PASS | 5.600 | 6.039 |
| TC-11 | File not found | PASS | PASS | 5.309 | 5.946 |
| TC-12 | Missing sheet: Evidence | UNSUPPORTED | PASS | 5.297 | 6.260 |

TC-01～04、11 預期選擇追溯工具；其餘預期選擇 Evidence 工具。After 兩類工具均正確選擇；TC-11、12 為 Exit 1，其餘為 Exit 0。

### 4.2 自動化評估方法與指標

`evaluate.py` 讀取 Ground Truth 和正式日誌，核對工具、檔名、Observation 狀態、缺失集合（type、requirement、row）、issue_count、下一節點及 Exit Code；異常案例另核對錯誤訊息。工作表與 Final Answer 的文字則人工核對，不宣稱評估程式逐字驗證這些欄位。評估程式正常執行 Exit 0 不等同所有案例 PASS，仍須讀取輸出的各案例結果。

| 指標 | 定義 | Before | After |
| --- | --- | ---: | ---: |
| 任務達成率 | 符合預期案例數 / 12 | 41.67% | 100% |
| 工具選擇正確率 | 正確工具數 / 12（After） | N/A | 100% |
| 預期異常處理 | 正確異常案例數 / 2 | 1/2 | 2/2 |
| TP / FP / FN | 正確／多報／漏報目標缺失 | 3 / 0 / 5 | 8 / 0 / 0 |
| Precision | TP / (TP + FP) | 100% | 100% |
| Recall | TP / (TP + FN) | 37.50% | 100% |
| F1-score | 2TP / (2TP + FP + FN) | 54.55% | 100% |
| 總時間 | 12 組時間加總 | 65.366 s | 76.859 s |
| 平均時間 | 總時間 / 12 | 5.447 s | 6.405 s |

缺失指標排除兩組異常案例，將 Before 不支援任務中的五筆目標缺失計入 FN，屬於擴充任務範圍的功能覆蓋比較。Before 的多工具選擇不適用，不是 0% 或 41.67% 的路由準確率。

**自然語言審查目標說明：**

`assignment3_ground_truth.json` 中各案例的 `goal` 為個別測試情境的設計描述。正式 After 批次實驗採用以下兩類統一的自然語言審查目標：

- 追溯性審查（TC-01～04、TC-11）：請檢查 SG、FSR、TSR 之間的需求追溯關係與完整性。
- 驗證證據審查（TC-05～10、TC-12）：請檢查技術安全需求的驗證證據完整性、測試案例與測試結果。

實驗未直接指定工具名稱，而是由 LLM 根據審查目標選擇適當工具。本次 100% 工具選擇正確率僅代表上述兩類審查目標與 12 組測試案例的實測結果，尚不代表對所有自然語言措辭均能正確選擇工具。

### 4.3 結果解讀

- 任務達成率增加 58.33 個百分點，原有五個任務皆保持通過；新增七個任務全部達成。
- 原有工具回歸測試 17/17 PASS（0.142 s）；新增工具直接執行測試 7/7 PASS；After Agent 端到端 12/12 PASS。三類測試不可直接相加為端到端案例數。
- 平均時間增加 0.958 s（17.58%）。這是觀察到的成本差異，不能在單次量測下將增幅完全歸因於多工具選擇。
- 本實驗證明在此資料集上的功能覆蓋擴充與兩類任務的正確路由；並非相同輸入介面的因果對照，也不是原追溯演算法精度改善或對未知任務的普遍保證。

## 5. 建置、執行與重現

### 5.1 實測環境

| 項目 | 配置 |
| --- | --- |
| 主機 | Windows 11 x64 + WSL2 |
| 終端機 | VS Code PowerShell |
| Podman | 6.1.4，透過 Podman Machine（WSL）執行 |
| Python Base Image | `python:3.12-slim` |
| LLM 服務 | Ollama Container |
| 模型 | `qwen3:4b-instruct` |
| Python 套件 | LangGraph、LangChain Core、LangChain Ollama、openpyxl |
| 容器網路 | `iso26262-net` |

**重現性說明：** 測試證據來自上述 Windows + WSL2 + Podman 環境。其他作業系統尚未完成獨立重現測試；部分相依套件使用版本範圍，Ollama 映像使用 `latest`，因此不同時間安裝的精確版本可能不同。

---

### 5.2 Podman 安裝後的環境準備

以下命令以 **Windows PowerShell** 為例；操作前需安裝 Git 與 Podman，並啟用可執行容器的 Podman Machine。首次模型下載需要網路及足夠的磁碟空間。

#### 下載專案

```powershell
git clone -b assignment-3-development https://github.com/Lincoln951753/ISO26262_AI_Agent.git
cd ISO26262_AI_Agent
```

#### 檢查 Podman

```powershell
podman --version
podman machine list
podman machine start
podman ps -a
```

若 Machine 已經執行中，`podman machine start` 可略過。Linux 原生 Podman 通常不需要 Podman Machine，直接檢查 `podman ps` 即可。

#### 建立 Ollama 服務及模型

**第一次建立環境時執行：**

```powershell
podman network create iso26262-net
podman run -d --name ollama --network iso26262-net -p 127.0.0.1:11434:11434 -v ollama:/root/.ollama docker.io/ollama/ollama:latest
podman exec ollama ollama pull qwen3:4b-instruct
```

確認服務及模型：

```powershell
podman exec ollama ollama list
Invoke-RestMethod -Uri http://127.0.0.1:11434/api/version
```

若已有同名 `ollama` 容器，不要重複建立；停止時可使用 `podman start ollama`。如已啟動的 Ollama 不在 `iso26262-net`，需先確認網路狀態並正確連接。若本機 11434 Port 已被占用，需調整已執行的服務，避免重複綁定。

### 5.3 建置兩個版本（保留獨立 Image）

在作業三版本根目錄執行。使用 Git worktree 取出作業二，避免切換目前工作目錄或覆蓋新版檔案。以下為重建方式；重新建置的 Image ID 可能不同。

```powershell
podman build --no-cache -t iso26262-agent:assignment3 -f Containerfile .
git fetch --tags
git worktree add --detach ../ISO26262_assignment2 assignment-2
podman build --no-cache -t iso26262-agent:assignment2-repro -f ../ISO26262_assignment2/Containerfile ../ISO26262_assignment2
```

若已有實驗用的 `iso26262-agent:final`，可直接使用，不需覆蓋。重新建置版本的重現結果不應冒充原始實驗日誌。若 worktree 已存在，可略過建立步驟並確認其 commit。

### 5.4 單一案例測試（自然語言輸入）

```powershell
podman run --rm --network iso26262-net -v "$($PWD.Path)/test_data:/app/test_data:ro" -e OLLAMA_BASE_URL=http://ollama:11434 -e REVIEW_FILE=a3_tc06.xlsx -e "REVIEW_GOAL=請檢查技術安全需求是否缺少對應的驗證證據，並列出缺失與Excel列號。" iso26262-agent:assignment3
Write-Host "Exit Code: $LASTEXITCODE"
```

預期：`evidence_check`、`TSR_WITHOUT_EVIDENCE`、TSR-002、TSR 工作表第 3 列、Exit 0。若省略 `REVIEW_GOAL`，新版預設為 SG／FSR／TSR 追溯性目標。使用 TC-11 或 TC-12 可測試異常處理（目標應與第 4 節一致）。

### 5.5 重跑 12 組 Before / After（PowerShell）

為避免覆蓋正式日誌，以下寫到 `logs/assignment3_rerun/`；正式評估仍讀取原始 `logs/assignment3/`。若要評估重跑資料，請在另一份專案副本中將 rerun 資料夾放到評估程式指定的路徑。以下重現指令依原實測批次整理，尚未在另一台主機獨立驗證。

```powershell
$beforeImage = 'iso26262-agent:assignment2-repro' # 或既有 iso26262-agent:final
foreach ($phase in @('before','after')) {
    New-Item -ItemType Directory -Force "logs/assignment3_rerun/$phase" | Out-Null
    1..12 | ForEach-Object {
        $i = $_
        $id = 'a3_tc{0:D2}' -f $i
        $file = "$id.xlsx"
        $log = "logs\assignment3_rerun\$phase\$id.txt"
        $image = $beforeImage
        $goalArg = ''
        if ($phase -eq 'after') {
            $image = 'iso26262-agent:assignment3'
            if ($i -le 4 -or $i -eq 11) {
                $goal = '請檢查SG、FSR、TSR之間的需求追溯關係與完整性。'
            } else {
                $goal = '請檢查技術安全需求的驗證證據完整性、測試案例與測試結果。'
            }
            $goalArg = '-e "REVIEW_GOAL=' + $goal + '"'
        }
        $timer = [System.Diagnostics.Stopwatch]::StartNew()
        $command = "podman run --rm --network iso26262-net -v `"%CD%/test_data:/app/test_data:ro`" -e PYTHONIOENCODING=utf-8 -e OLLAMA_BASE_URL=http://ollama:11434 -e REVIEW_FILE=$file $goalArg $image > $log 2>&1"
        cmd /c $command
        $exitCode = $LASTEXITCODE
        $timer.Stop()
        $seconds = [math]::Round($timer.Elapsed.TotalSeconds, 3)
        [System.IO.File]::AppendAllText((Join-Path $PWD.Path $log), "`r`nExit Code: $exitCode`r`nElapsed Seconds: $seconds`r`n", [System.Text.UTF8Encoding]::new($false))
    }
}
```

### 5.6 自動化評估與回歸測試（已實測）

```powershell
podman run --rm -v "$($PWD.Path)/evaluate.py:/app/evaluate.py:ro" -v "$($PWD.Path)/test_data:/app/test_data:ro" -v "$($PWD.Path)/logs:/app/logs:ro" --entrypoint python iso26262-agent:assignment3 /app/evaluate.py
podman run --rm --entrypoint python iso26262-agent:assignment3 test_tool.py
Write-Host "Unit Test Exit Code: $LASTEXITCODE"
```

評估不需要重新呼叫 LLM；回歸測試只驗證原 Python 工具，兩者均不需要 Ollama 網路。

## 6. 完整 Agent Trace 與驗收證據

### TC-06：實際多工具選擇紀錄

```text
=== User Input ===
檔案：a3_tc06.xlsx。審查目標：請檢查技術安全需求的驗證證據完整性、測試案例與測試結果。 請列出問題與 Excel 列號；若無法完成請回報錯誤。

=== Agent Decision (before Tool Call) ===
Decision: call the tool(s) listed below

=== Tool Call ===
Tool: evidence_check
Arguments: {'file_path': 'a3_tc06.xlsx'}

=== Observation ===
{"status": "success", "summary": {"TSR_count": 2, "Evidence_count": 1, "issue_count": 1}, "issues": [{"type": "TSR_WITHOUT_EVIDENCE", "sheet": "TSR", "requirement": "TSR-002", "row": 3, "message": "TSR has no linked evidence record"}]}

=== Agent Decision (after Observation) ===
Observation Status: success
Next Node: finalize
Reason: Valid Tool Observation; produce an evidence-based final result.

=== Final Answer ===
TSR 驗證證據紀錄檢查已完成（工具執行成功）。
TSR：2 筆；Evidence：1 筆。
發現 1 項問題：
- TSR_WITHOUT_EVIDENCE：TSR-002（TSR 工作表，Excel 第 3 列）。
注意：僅檢查模擬 Excel 紀錄，不證明測試實際執行，也不判定 ISO 26262 符合性。

Exit Code: 0
Elapsed Seconds: 6.017
```

這個案例只提供自然語言目標，不直接指定工具名稱；LLM 選擇 `evidence_check`，Python 讀取 Excel 後找出 TSR-002 未連結 Evidence，Agent 驗證 JSON 再輸出第 3 列。第二次 Decision 是程式規則，不是第二次 LLM 自由推論。

### 異常與其他證據

| 案例 | 實測結果 | 日誌 |
| --- | --- | --- |
| TC-11 | File not found；error；Exit 1 | [查看](logs/assignment3/after/a3_tc11.txt) |
| TC-12 | Missing sheet: Evidence；error；Exit 1 | [查看](logs/assignment3/after/a3_tc12.txt) |
| 全部 Before | 5 PASS、7 UNSUPPORTED | [資料夾](logs/assignment3/before/) |
| 全部 After | 12 PASS | [資料夾](logs/assignment3/after/) |
| 自動化評估 | Exit 0，完整指標 | [查看](logs/assignment3/evaluation_results.txt) |
| 原工具回歸 | 17/17 PASS，Exit 0 | [查看](logs/assignment3/regression_test.txt) |

作業二的缺欄位與 Ollama 連線失敗等歷史證據仍保留在原 `logs/`，不視為本次新版重新執行的測試。新版無 Tool Call、未知工具、多個 Tool Call、錯誤檔名及不合法 Observation 等防護已寫入程式，但未完成逐一獨立端到端測試。

## 7. AI 輔助開發、本人實作與技術理解

### 7.1 開發分工與使用原則

依老師上課口頭說明，允許生成式 AI 輔助架構規劃、程式撰寫、除錯、理解技術與整理文件，但學生必須理解專案、實際參與、能自行操作與驗證，並對成果負責。本次實際使用 ChatGPT 作為開發及學習輔助。

我採取的方式是先與 AI 討論改善方向、確認需求與驗收標準，再請 AI 依照確認的規格草擬或修改程式。我在自己的 Windows 主機中放置檔案、執行指令、建置容器、取得實際日誌，再與 AI 核對結果及分析問題。**程式碼有 AI 協助產生，並非全部由本人從零手寫；但技術取捨、操作、測試與成果確認是我參與的工作。** 我不將 AI 預測的結果當作實測，也不以生成文件取代理解程式。

### 7.2 我如何與 AI 溝通（按開發過程整理，非逐字對話）

| 階段 | 我的需求、確認與限制 | AI 協助內容 | 本人實際操作與驗證 |
| --- | --- | --- | --- |
| 規劃與取捨 | 確認以作業二為基礎，選 Multi-Tool Selection + Evidence Check；以穩定繳交與期末延伸為優先 | 比較技術方向、提出實作及驗收流程 | 確認方案與實作範圍，不任意擴增功能 |
| 保存基準 | 同一 Repository、保留作業二版本，不讓新版覆蓋基準 | 提供 Git tag、分支與容器操作指令 | 在 PowerShell 核對 commit、推送 `assignment-2`、建立開發分支 |
| 定義新工具 | 先約定兩類任務與可驗證的缺失類型；一次只選一工具，依自然語言而非案例檔名 | 產生 Evidence 工具及新版 Agent 程式草稿 | 放置 `evidence_check.py`；先在原 Image 直接驗證 7 組 Evidence 案例，再替換 `agent.py` |
| 整合與觀察 | 保留追溯工具、錯誤處理及可追蹤的 Observation；避免 LLM 自行編造結果 | 建議工具註冊、動態派送及工具專屬結果驗證 | 無快取建置新版 Image，執行 TC-06，核對 Tool Call、JSON、下一節點及 Exit Code |
| 實驗與除錯 | 要求使用相同資料集與真實執行紀錄比較，逐步確認結果 | 協助產生模擬資料與 Ground Truth、批次指令，分析日誌編碼問題 | 實際執行兩輪各 12 組案例；發現 PowerShell 重導向中文亂碼後，採用 UTF-8 設定與 cmd 重導向重新保存 Before |
| 結果驗證 | 必須保留既有功能，不能只看 Exit Code 判定成功 | 草擬 `evaluate.py`、協助核對缺失及量化指標 | 執行 17 組原工具單元測試、執行自動化評估、取得完整 PASS 與統計輸出 |

我的協作方式是逐步確認，而不是一次要求 AI 產生整個專案後直接提交。遇到不清楚的結果，先提供終端機實際輸出，再確認下一步，不把尚未執行的測試寫成 PASS。

### 7.3 技術理解與口頭說明重點

以下是本次開發所涉及、我需要能自行解釋的技術原理與驗證方法：

| 問題 | 我的技術說明 |
| --- | --- |
| 為什麼不直接讓 LLM 讀表並回答？ | ID 比對、空欄位與列號是可確定的規則，交給 Python 可重現、可測試；LLM 適合理解目標及選擇工具。 |
| 如何確認不是硬編碼選工具？ | 測試批次只設定審查目標與檔名；Agent 將兩工具綁定給模型，`tool_node` 依模型回傳的名稱派送，而非以 TC 編號決定工具。批次腳本依案例安排目標只是實驗設計。 |
| Tool Call 和 Observation 有何不同？ | Tool Call 是模型提出的工具名稱與參數，Observation 是實際 Python 執行後的 JSON；前者不能直接當作檢查結果。 |
| 為何需要 `selected_tool`？ | 兩工具摘要欄位不同，必須依本次實際選擇的工具驗證結果格式並產生正確摘要。 |
| 為何有缺失仍是 Exit 0？ | Exit Code 表示程序是否完成檢查，不是資料是否合格；缺檔、缺工作表等無法完成才是 Exit 1。 |
| 如何證明沒有破壞舊功能？ | 原工具檔未修改，五組共同任務皆通過，且新版 Image 執行既有 17 組單元測試全部通過。 |
| 為何 Before 的 Evidence 是 UNSUPPORTED？ | 作業二沒有該工具，輸入也是固定追溯性目標；不能把它當成同一演算法的錯判。 |
| 如果模型服務或工具出錯怎麼處理？ | 先查 `podman ps`、`ollama list`、網路與服務 URL，再查看 Trace 的錯誤階段；無有效 Observation 不應輸出成功結論。 |

### 7.4 本次實際除錯與反思

- **UTF-8 日誌：** 第一次 Before 批次使用 PowerShell 重導向時出現中文亂碼，但 JSON 仍可讀。改用 `PYTHONIOENCODING=utf-8` 與 cmd 重導向後重新執行，保留正式 UTF-8 日誌，避免混用兩次量測。
- **容器服務：** 啟動 Ollama 後首次查詢模型清單未成功；再次查詢確認 `qwen3:4b-instruct` 已可使用才繼續實驗。這提醒我容器啟動與服務就緒不一定同步。
- **實驗判定：** Exit Code 正確不代表工具選對或缺失找對，因此再檢查 Observation 與 Ground Truth，並以自動化評估保存結果。
- **開發學習：** 我需要能從 User Input 一路解釋到 Tool Call、Observation、LangGraph 分流與最終回覆，並理解模型選擇與確定性程式規則的分工。

## 8. Repository 結構與限制

```text
ISO26262_AI_Agent/
├── README.md
├── TOOL_DEFINITION.md
├── agent.py                     # 修改：多工具選擇
├── evaluate.py                  # 新增：自動化評估
├── Containerfile
├── requirements.txt
├── test_tool.py                 # 保留：原工具 17 組單元測試
├── tools/
│   ├── traceability_check.py    # 保留
│   └── evidence_check.py        # 新增
├── test_data/
│   ├── safety_requirements.xlsx
│   ├── fc02_missing_column.xlsx
│   ├── a3_tc01.xlsx ... a3_tc12.xlsx  # 無 TC-11
│   └── assignment3_ground_truth.json
└── logs/
    ├── 作業二原始測試日誌
    └── assignment3/
        ├── before/
        ├── after/
        ├── regression_test.txt
        └── evaluation_results.txt
```
## 9. GitHub 全新 Clone 重現驗證

從 GitHub `assignment-3-development` 分支（Commit `dfe1514`）全新 Clone 至獨立資料夾，在 Windows 11 + WSL2 + Podman 環境完成以下驗收：

| 驗收項目 | 實際結果 |
| --- | --- |
| GitHub 全新 Clone | PASS |
| 分支與 Commit 一致性 | PASS |
| Podman `--no-cache` 建置 | PASS |
| 原有追溯性功能（TC-02） | PASS |
| 新增 Evidence 功能（TC-06） | PASS |
| 異常處理（TC-11、TC-12） | 2/2 PASS |
| 原有工具回歸測試 | 17/17 PASS，Exit Code 0 |
| 自動化評估程式 | 與正式實驗數據一致，Exit Code 0 |

以上八項重現驗收均已通過。其中四組 Agent 代表案例直接使用新建置 Image 內的程式與測試資料，不使用 Volume Mount；自動化評估則使用全新 Clone 取得的程式、Ground Truth 與正式日誌重新計算統計結果。

本次驗證證明指定 GitHub 版本可在同一台 Windows 主機重新建置及執行，但尚未驗證其他作業系統，也未重新執行全部 24 次正式 LLM 比較實驗。


### 限制與期末方向

目前只支援自訂 Excel 結構及單一審查目標／工具呼叫，沒有正式 ISO 26262 條文、實際測試證據驗真、PDF、ASIL 分析、語義一致性或多對多需求矩陣。12 組資料及兩種批次目標較簡單，未進行大規模或多次隨機重跑。模型與部分相依套件未完全鎖版，尚未完成跨作業系統的獨立重現驗證。

期末依時間、合法資料來源及驗收需求，評估 PDF 解析、可引用的 RAG、審查報告輸出與更多 Agent 邊界測試。這些是規劃而非本次已實作功能。

**結論：** 本次作業完成由單一工具到多工具選擇的改善，在本次測試集達成 12/12 任務驗收，原有工具回歸測試通過。新增能力以可追溯的工具結果及可重現日誌呈現，而非宣稱正式功能安全合規。
