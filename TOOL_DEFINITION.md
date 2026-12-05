# Tool Definition — ISO 26262 Functional Safety Document Review AI Agent

**指定作業三：Multi-Tool Selection + State-based Decision**  
**核心工具：** `traceability_check`（保留）、`evidence_check`（新增）  
**對應版本：** 作業三開發版本；[作業二規格基準](https://github.com/Lincoln951753/ISO26262_AI_Agent/tree/assignment-2)

> 專案自訂模擬 Excel 結構檢查，不判定 ISO 26262 符合性，不驗證實際測試是否執行。`status=success` 僅表示完成工具檢查。

## 1. 作業三變更摘要與共用契約

| 項目 | Before | After |
| --- | --- | --- |
| 工具註冊 | `traceability_check` | `traceability_check` + `evidence_check` |
| 使用者輸入 | `REVIEW_FILE` | `REVIEW_FILE` + `REVIEW_GOAL`（未指定時預設追溯檢查） |
| Agent wrapper | `check_excel` | `check_excel`、`check_evidence`；共用 `_run_excel` |
| Tool dispatch | 單工具 | `TOOLS[name].invoke(...)` |
| 結果驗證 | 固定摘要 | `selected_tool` + `SUMMARY_KEYS` + `_valid_success()` |

Agent 只接受單次 Tool Call，工具名稱須已註冊，`file_path` 必須是與 `REVIEW_FILE` 完全相同的字串檔名；不依檔名或 TC 編號選擇工具。模型依任務目標與工具描述選擇，Python 實際執行 Excel 檢查。

兩工具均以 LangChain `@tool` 包裝，輸入 `{"file_path":"a3_tc06.xlsx"}`，回傳 JSON 字串；底層 Python 函式回傳 dict。Agent wrapper 限制 `.xlsx` 檔名（不可含路徑分隔符等非法輸入），底層共用 `traceability_check._resolve_input` 限制資料路徑在 `test_data/`。標題位於 Excel 第 1 列，資料從第 2 列起；空白列略過，保留實際列號。

## 2. Tool A — `traceability_check`（既有工具，未修改）

- 實作：`tools/traceability_check.py` / `traceability_check(file_path)`。
- Agent binding：`@tool("traceability_check")` / `check_excel(file_path: str)`。
- 用途：SG → FSR → TSR 結構化 ID 追溯與資料品質，不負責 Evidence。

### 2.1 專案自訂 Excel Schema

| 工作表 | 必要欄位 | 用途 |
| --- | --- | --- |
| `SG` | `ID`, `Description` | 安全目標 ID 與描述 |
| `FSR` | `ID`, `SG_ID`, `Description` | 功能安全需求 ID、所引用的 SG ID 與描述 |
| `TSR` | `ID`, `FSR_ID`, `Description` | 技術安全需求 ID、所引用的 FSR ID 與描述 |

- 欄位標題位於 **Excel 第 1 列**，需求資料自第 2 列起；輸出 `row` 為實際 Excel 列號。
- 每筆 FSR 僅有一個 `SG_ID` 欄位，每筆 TSR 僅有一個 `FSR_ID` 欄位；**尚未支援多對多需求追溯**。
- 上述欄位名稱與資料格式由本專案自行定義，**不是 ISO 26262 規定的固定 Excel 格式**。

### 2.2 Processing Logic

工具依序執行：

1. **驗證輸入**：限制副檔名及可存取路徑，確認 Excel 檔案存在。
2. **驗證 Workbook 結構**：檢查 `SG`、`FSR`、`TSR` 工作表、標題列及必要欄位；必要欄位名稱重複也會回報錯誤。
3. **讀取資料**：依照工作表讀取每列，保留實際 Excel 列號；完全空白的資料列會略過。三個工作表完全沒有需求資料時回報錯誤。
4. **檢查資料品質**：偵測需求 ID 重複、需求 ID 空白，以及 `Description` 空白。
5. **檢查引用有效性**：驗證 FSR → SG 與 TSR → FSR 的引用是否存在；若上層 ID 重複，則回報引用歧義。
6. **檢查追溯缺漏**：確認唯一可識別的 SG 是否被 FSR 引用、FSR 是否被 TSR 引用。為避免重複 ID 造成誤判，**「有沒有子需求引用」與「子需求 ID 本身是否有效」分開判斷**。
7. **回傳 Observation**：產生結構化 JSON 結果，由 Agent 進行下一階段狀態決策。

### 2.3 Issue 類型

| Issue Type | 意義 |
| --- | --- |
| `INVALID_SG_REFERENCE` | FSR 沒有填入有效的 SG 引用，或所引用的 SG 不存在 |
| `INVALID_FSR_REFERENCE` | TSR 沒有填入有效的 FSR 引用，或所引用的 FSR 不存在 |
| `AMBIGUOUS_SG_REFERENCE` | FSR 引用了具有重複 ID 的 SG，無法唯一識別上層需求 |
| `AMBIGUOUS_FSR_REFERENCE` | TSR 引用了具有重複 ID 的 FSR，無法唯一識別上層需求 |
| `SG_WITHOUT_FSR` | 唯一可識別的 SG 未被任何 FSR 引用 |
| `FSR_WITHOUT_TSR` | 唯一可識別的 FSR 未被任何 TSR 引用 |
| `DUPLICATE_SG_ID` | SG ID 重複 |
| `DUPLICATE_FSR_ID` | FSR ID 重複 |
| `DUPLICATE_TSR_ID` | TSR ID 重複 |
| `MISSING_ID` | 需求資料列的 `ID` 空白 |
| `MISSING_DESCRIPTION` | 需求資料列的 `Description` 空白 |

> **注意：** 以上 Issue 屬於模擬資料的結構與追溯問題，不是「違反 ISO 26262 條款」的判定。完全空白列會被略過，不視為 `MISSING_ID`。

### 2.4 Output Definition

#### 成功： 成功執行（可能仍包含 Issue）

以 `test_data/safety_requirements.xlsx` 的作業二 TC-01 為例：

```json
{
  "status": "success",
  "summary": {
    "SG_count": 2,
    "FSR_count": 2,
    "TSR_count": 1,
    "issue_count": 1
  },
  "issues": [
    {
      "type": "FSR_WITHOUT_TSR",
      "requirement": "FSR-002",
      "row": 3,
      "message": "FSR FSR-002 has no TSR"
    }
  ]
}
```

`summary` 為各工作表的有效資料列筆數與 Issue 數量；`issues` 包含 `type`、`requirement`、`row`、`message`。`issue_count = 0` 表示**沒有發現本工具規則所涵蓋的結構問題**，並不表示符合 ISO 26262。

#### 失敗： 工具執行失敗

例如 FSR 工作表缺少 `SG_ID` 必要欄位：

```json
{
  "status": "error",
  "message": "FSR missing columns: ['SG_ID']"
}
```

`status=error` 表示**本次工具檢查無法完成**，不可依此產生追溯性完整或不完整的審查結論。

## 3. Tool B — `evidence_check`（作業三新增）

| 欄位 | 規格 |
| --- | --- |
| Tool Name | `evidence_check` |
| Purpose | 檢查 TSR 驗證證據紀錄的連結、測試案例與測試結果 |
| Implementation | `tools/evidence_check.py` / `evidence_check(file_path)` |
| Agent Binding | `@tool("evidence_check")` / `check_evidence(file_path: str)` |
| Input | `file_path: string`（單一 `.xlsx` 檔名） |
| Success summary | `TSR_count`, `Evidence_count`, `issue_count` |
| Issue fields | `type`, `sheet`, `requirement`, `row`, `message` |
| Error | `{"status":"error","message":"..."}` |

### 3.1 Excel Schema

| Sheet | 必要欄位 | 意義 |
| --- | --- | --- |
| `TSR` | `ID` | 技術安全需求 ID；此工具不檢查 FSR_ID 或 Description |
| `Evidence` | `ID`, `TSR_ID`, `Test_Case`, `Result` | 證據紀錄 ID、需求引用、測試案例 ID、記錄結果 |

`Result` 去除前後空白後轉大寫，接受 PASS 或 FAIL；FAIL 是一項審查缺失，不是工具執行錯誤。空的 Evidence 資料列集合（仍具備合法表頭）可用來檢查 TSR 無連結紀錄；若無 TSR 資料則回報錯誤。

### 3.2 Processing Logic

1. 使用共用路徑限制，檢查檔案存在，以 `openpyxl.load_workbook(..., read_only=True, data_only=True)` 載入。
2. 驗證 TSR 與 Evidence 工作表、必要表頭及重複表頭；略過完全空白列，保留 `_row`。
3. 計算 TSR ID 出現次數，識別空白與重複 TSR ID。
4. 逐筆 Evidence 檢查 ID、TSR_ID 引用、Test_Case 和 Result；只有唯一有效 TSR 引用才列入 `referenced`。
5. 對唯一可識別且不在 `referenced` 的 TSR 回報 `TSR_WITHOUT_EVIDENCE`。
6. 回傳 summary 及 issues，關閉 workbook；捕捉解析錯誤並回傳 error。

「具有連結紀錄」不等於「紀錄內容完整且測試通過」：有效 TSR 引用即計為連結，Test_Case 空白或 Result FAIL 另列缺失，避免混淆兩種問題。

### 3.3 Issue 類型與驗證狀態

| Issue Type | 意義 | 本次指定案例 |
| --- | --- | --- |
| `TSR_WITHOUT_EVIDENCE` | 唯一 TSR 無有效連結紀錄 | TC-06 |
| `INVALID_TSR_REFERENCE` | Evidence 的 TSR_ID 空白或不存在 | TC-07（無效引用） |
| `MISSING_TEST_CASE` | Test_Case 空白 | TC-08 |
| `MISSING_TEST_RESULT` | Result 空白 | TC-09 |
| `FAILED_TEST_RESULT` | Result 記錄 FAIL | TC-10 |
| `MISSING_TSR_ID` | TSR ID 空白 | 已實作，未獨立驗證 |
| `DUPLICATE_TSR_ID` | TSR ID 重複 | 已實作，未獨立驗證 |
| `MISSING_EVIDENCE_ID` | Evidence ID 空白 | 已實作，未獨立驗證 |
| `DUPLICATE_EVIDENCE_ID` | Evidence ID 重複 | 已實作，未獨立驗證 |
| `AMBIGUOUS_TSR_REFERENCE` | 引用重複 TSR ID | 已實作，未獨立驗證 |
| `INVALID_TEST_RESULT` | 非空白、非 PASS/FAIL | 已實作，未獨立驗證 |

另有 TC-05 正常案例與 TC-12 缺工作表案例。`requirement` 在 Evidence 工作表問題中實際為 Evidence ID；缺 ID 時使用含列號的替代文字，不是虛構需求 ID。

### 3.4 實際 Observation：TC-06

```json
{"status":"success","summary":{"TSR_count":2,"Evidence_count":1,"issue_count":1},"issues":[{"type":"TSR_WITHOUT_EVIDENCE","sheet":"TSR","requirement":"TSR-002","row":3,"message":"TSR has no linked evidence record"}]}
```

TC-12 實際錯誤：

```json
{"status":"error","message":"Missing sheet: Evidence"}
```

## 4. Error Handling 與 Agent Workflow

| 防護層 | 處置 |
| --- | --- |
| 檔案與 workbook | 非允許位置、副檔名、缺檔、缺工作表、缺欄位、重複必要表頭、無必要資料、解析錯誤：回傳 error |
| Tool Call | 非單一呼叫、未知工具、file_path 非字串或不同於指定檔名：拒絕並回傳 Tool Error |
| Observation | 必須是單一成功 Observation；summary/ issues 型態正確，issue_count 一致，必要計數為非負整數，Issue type 非空、requirement 為字串、row 為至少 2 的整數；Evidence sheet 須為 TSR 或 Evidence |
| LLM 未呼叫 | 最多額外重試一次，仍無呼叫則 no_tool |
| LLM 服務失敗 | 捕捉例外並走 error |

```text
REVIEW_FILE + REVIEW_GOAL
  → agent_node (Qwen3 選一工具)
  → tool_node (驗證參數與動態派送)
  → Observation (JSON)
  → decision_node (依 selected_tool 驗證)
  → finalize / error
```

成功分支由 `finalize_node()` 依驗證結果組成文字；錯誤分支明確回報無法完成。Exit 0 表示成功檢查（可有 Issue）；Exit 1 表示檢查未完成。無法取得可靠結果不得宣稱合規。

## 5. Testing & Evidence

| 類型 | 結果 | 證據 |
| --- | --- | --- |
| Before / After 共同追溯任務 | 各 5/5 PASS | `logs/assignment3/before/`、`after/` |
| 新增 Evidence 工具直接測試 | 7/7 符合預期（含缺工作表） | 本機直接呼叫測試；本次正式保留的 Agent 日誌另見下列 |
| After 多工具端到端測試 | 12/12 PASS，工具選擇 12/12 | [after](logs/assignment3/after/) |
| 原工具單元測試 | 17/17 PASS | [regression_test.txt](logs/assignment3/regression_test.txt) |
| 自動化評估 | Before 5/12、After 12/12 | [evaluation_results.txt](logs/assignment3/evaluation_results.txt) |

上述結果依實際本機測試；新增工具其餘規則及 Agent 特殊邊界分支未逐一測試。評估程式比對 type、requirement、row 而非 sheet；工作表與最終文字由人工核對。原作業二測試及歷史規格可由 `assignment-2` 查閱。

## 6. Limitations & Future Work

- 目前為單一目標、單次工具選擇，不支援多工具串接、自主 Planning 或完整 ReAct。
- Evidence 只表示表格紀錄，不代表測試真實性、有效性或覆蓋充分性；不提供合規認證。
- 不含正式 ISO 26262 條文、RAG、PDF、ASIL、需求語義與多對多追溯分析。
- 已完成 GitHub 全新 Clone 重現驗證（8/8 PASS），跨平台及更完整的 Agent 邊界測試仍待驗證。

參考：[README.md](README.md)、[agent.py](agent.py)、[traceability_check.py](tools/traceability_check.py)、[evidence_check.py](tools/evidence_check.py)、[Ground Truth](test_data/assignment3_ground_truth.json)、[evaluate.py](evaluate.py)。
