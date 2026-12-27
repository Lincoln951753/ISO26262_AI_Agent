# Tool Definition — ISO 26262 功能安全文件審查 AI Agent

**指定作業四暨期末專案｜RC1｜2026-12-27**

文件用途：定義 Agent 對外輸入、工具介面、結構化輸出、資料驗證、異常處理與驗收證據。作業三既有兩項 Excel 工具的規格及程式行為保留；作業四新增 ISO 標準檢索工具及來源約束生成分支。

> 本系統提供結構化資料檢查及標準參考解說，不提供 ISO 26262 合規判定。工具成功、引用有效、審查結論正確，為三個不同層級的判斷。

## 1. 工具清單與共用契約

| 名稱 | 適用任務 | 程式責任 | 版本 |
| --- | --- | --- | --- |
| `traceability_check` | SG、FSR、TSR 需求追溯性 | Python / openpyxl 規則檢查 | 作業二建立，作業三及四保留 |
| `evidence_check` | TSR 驗證證據紀錄 | Python / openpyxl 規則檢查 | 作業三新增，作業四保留 |
| `standard_lookup` | ISO 26262 參考知識查詢 | 本機 RAG 向量檢索，提供候選來源 | 作業四新增 |
| `rag_answer` | 根據候選來源生成解說 | LangGraph 節點；並非第四個註冊工具 | 作業四新增 |

### 1.1 使用者輸入

| 環境變數 | 型態 / 預設 | 契約 |
| --- | --- | --- |
| `REVIEW_FILE` | 字串；預設 safety_requirements.xlsx | Excel 任務指定 test_data/ 內的 .xlsx 檔名；標準查詢請明確設為空字串 |
| `REVIEW_GOAL` | 字串；預設「檢查 SG、FSR、TSR 的追溯關係。」 | 原始自然語言任務目標；RAG 查詢以此內容綁定 |
| `REVIEW_SUB_QUERY_1`、`REVIEW_SUB_QUERY_2` | 選填字串；預設空 | 引導式查詢分解；須同時給出兩筆互異且非空的問題，或同時省略 |
| `OLLAMA_BASE_URL` | 預設 http://ollama:11434 | 同一 Podman 網路中的本地模型服務 |
| `OLLAMA_MODEL` | 預設 qwen3:4b-instruct | Tool Calling 與來源約束生成模型 |
| `ISO_INDEX_DIR` | 索引掛載目錄；部署使用 /index | 僅 RAG 檢索分支需要已建置的知識庫 |
| `ISO_KNOWLEDGE_DIR` | 授權 PDF 掛載目錄；建置預設 /knowledge | 僅知識庫離線建置需要 |

### 1.2 派送及結果語意

Agent 使用 LLM 依目標選擇註冊工具，不依測試編號或檔名硬編碼選擇。每項任務只允許一次有效工具呼叫，多個 Tool Call、未知工具、無效參數或函式例外均不能進入正常審查分支。

Excel 工具以 LangChain `@tool` 包裝，接收 `file_path: str` 並回傳 JSON 字串；底層函式回傳 Python dict。Excel wrapper 限制單一 .xlsx 檔名，底層共用 `traceability_check._resolve_input` 保護 test_data/ 目錄邊界。以使用者指定的 REVIEW_FILE 驗證工具檔名，不得替換成其他檔案。

RAG wrapper 接收查詢及選填 Part / 子查詢，回傳 JSON 字串。Excel 沒有使用知識庫時可獨立執行，無須安裝或啟用任何主機端 Python 環境。

| 結果 | 意義 |
| --- | --- |
| Excel 的 status=success、Exit 0 | 工具檢查完成，可能仍有 Issue；不等於無缺失 |
| RAG 的 status=success | 僅檢索完成，候選來源存在；尚未證明相關性或技術主張 |
| RAG answered、引用驗證 PASS、Exit 0 | 完成來源標示的參考解說，仍待語意審查 |
| RAG insufficient / error，或其他工具 error、Exit 1 | 未完成可靠任務；不產生合規判定 |
| 評估器 Exit 2 | 已通過適用的自動化檢查，但仍有待人工審查或修正版案例 |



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

## 3. Tool B — `evidence_check`（作業三新增，作業四保留）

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

| Issue Type | 意義 | 對應原測試案例 |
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


## 4. Tool C — `standard_lookup`（作業四新增）

### 4.1 介面及技術規格

| 屬性 | 規格 |
| --- | --- |
| 實作 | `tools/standard_lookup.py` / `standard_lookup(...)` |
| Agent Binding | `tools/rag_agent_adapter.py` / `@tool("standard_lookup")` / `lookup_standard(...)` |
| 用途 | 查詢正式 ISO 26262 標準候選段落，而非檢查 Excel 或將段落直接判為合規依據 |
| 輸入 | query（必要）、part（選填）、sub_queries（選填） |
| 向量來源 | 本機授權的 ISO 26262:2018 Part 3、Part 4 PDF；221 chunks |
| 文化與語言 | 使用繁體中文查詢；英文標準文件索引與繁中參考解說 |
| Retrieval | qwen3-embedding:0.6b、1,024 維；ChromaDB、Cosine distance、最多五筆候選 |
| Output | status、summary、sources、message；成功不等於語意充分 |

### 4.2 Input Definition

| 欄位 | 型別 | 必要性 | 說明 |
| --- | --- | --- | --- |
| `query` | string | 必要 | 原始 REVIEW_GOAL 非空字串；與 Agent 模型包裝文字或改寫查詢分開 |
| `part` | integer / null | 選填 | 明確指定 ISO Part 時，限制來源到單一分冊；未指定則不加 Part 過濾 |
| `sub_queries` | array of string / null | 選填 | 用於包含兩項查詢要求的檢索；兩筆聚焦子查詢 |

**單查詢輸入範例：**

```json
{
  "query": "危害分析與風險評估應如何考量嚴重度、暴露率及可控性？"
}
```

**人工引導式查詢分解輸入範例（TC-16）：**

```json
{
  "query": "系統層級的技術安全需求應如何分配至系統元件，並建立技術安全概念？",
  "sub_queries": [
    "如何建立系統架構設計與技術安全概念，並確認系統架構滿足技術安全需求？",
    "技術安全需求如何分配至系統架構設計元件，並決定由系統、硬體或軟體實作？"
  ]
}
```

### 4.3 Agent 參數綁定（Argument Binding）

在 `agent.py` 的 `bind_standard_lookup_arguments()` 與 `tool_node()`執行。此層是程式驗證，不是要求 LLM 自行保證正確。

| 條件 | 實際處置 |
| --- | --- |
| 模型產生的 query 含 Agent 包裝前後文 | 先檢查模型 query 是非空字串，再用原始 REVIEW_GOAL 覆寫實際查詢 |
| 使用者明確指定 ISO 26262-3:2018、Part 3、第3部分或第三部分 | 以 NFKC 正規化與明確編號解析，綁定整數 3；不中途改寫原始問題 |
| 模型將 Part 3 輸出為 "26262-3" | 不採用模型自行推測的 Part 值；由原始問題重新綁定 |
| 使用者沒有明確指定 Part | 不加入 part；不採用模型無依據的篩選條件 |
| 同時明確指定多個不同 Part | 拒絕單一 Part 篩選，要求分開查詢 |
| 明確指定目前不支援或未索引的 Part | 保留原數字，交由檢索層 / manifest 驗證而拒絕不支援來源，不將其重映射為 Part 3 或 4 |
| 使用者提供兩筆子查詢 | 兩筆非空且互異；以使用者輸入優先於模型產生的子查詢 |
| 只有一筆子查詢或內容重複 | 回報輸入錯誤；不暗中替使用者補寫 |
| 模型提出 sub_queries 而使用者未指定 | 允許送至工具的選填參數；未驗證可普遍達成自動查詢分解 |
| 非預期參數、空查詢或工具例外 | 進入 error，不產生可靠審查結論 |

TC-18 原始測試初次失敗的原因是 LLM 將 Part 編號表達為字串 "26262-3"，造成 Pydantic 型態錯誤。RC1 保留原始問題，修正程式綁定後成功以 Part 3 檢索，並拒絕捏造虛構專案的核准資訊。這項修正是提高參數可靠性，不是修改原始驗收題目。

### 4.4 Retrieval 流程

1. 使用外掛資料卷中的持久化索引與 manifest；實際知識範圍為 Part 3、Part 4。
2. 由 Ollama Embedding 模型將查詢向量化；以 Cosine distance 取得候選片段。
3. 若有明確 Part，依來源 metadata 篩選；未指定則在現有資料範圍檢索。
4. 在引導式查詢分解模式，分別檢索兩筆子查詢，去除重複 Chunk ID，合併為最多五筆候選。
5. 回傳候選內容及來源定位，供 Agent 驗證及後續生成。排名及 distance 不等於相關性、正確性或信心水準。

知識庫由 `tools/build_knowledge_index.py` 在 Podman 內建置，PDF **只讀掛載**；解析、分塊、Embedding、持久化均在容器中完成。原始授權 PDF 與索引不屬於公開程式碼。部署與建置命令見 [README](README.md)。

### 4.5 Output Definition

| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| `status` | string | success / error |
| `summary.query` | string | 原始已綁定查詢 |
| `summary.mode` | string | single_query / query_decomposition |
| `summary.query_count` | integer | 單查詢 1；分解查詢 2 |
| `summary.result_count` | integer | 有效成功為 1 至 5，與 sources 長度一致 |
| `summary.part_filter` | integer / null | 明確指定的 Part，或沒有篩選 |
| `sources` | array | 候選片段記錄；失敗可能為空集合 |
| `message` | string | 檢索結果或錯誤說明 |

單一 source record：

| 欄位 | 型別 | 意義 |
| --- | --- | --- |
| `chunk_id` | string | 固定格式：ISO26262-2018-P03-PDF0027-C001 |
| `source` | string | PDF 檔名，如 ISO-26262-3-2018.pdf |
| `part` | integer | 來源分冊 |
| `edition` | 年份值 | 2018；adapter 正規化比對字串 |
| `pdf_page` | integer | PDF 實體頁序，自 1 起算；非必然等於印刷頁碼 |
| `chunk_index` | integer | 頁內 Chunk 序號，自 1 起算 |
| `distance` | number | Cosine distance；非機率 |
| `retrieval_query` | string | 取得該候選的查詢 |
| `text` | string | 容器內使用的授權文字片段；CLI 日誌省略 |

**實際 TC-15 Observation 的 summary 與第一筆來源節錄**（非完整回傳；其餘四筆來源及原文不列出）：

```json
{
  "status": "success",
  "summary": {
    "query": "危害分析與風險評估應如何考量嚴重度、暴露率及可控性？",
    "mode": "single_query",
    "query_count": 1,
    "result_count": 5,
    "part_filter": null
  },
  "sources": [
    {
      "chunk_id": "ISO26262-2018-P03-PDF0027-C001",
      "source": "ISO-26262-3-2018.pdf",
      "part": 3,
      "edition": 2018,
      "pdf_page": 27,
      "chunk_index": 1,
      "distance": 0.27332955598831177,
      "retrieval_query": "危害分析與風險評估應如何考量嚴重度、暴露率及可控性？"
    }
  ],
  "message": "Retrieved candidate passages. Relevance and ISO compliance are not established."
}
```

**實際 TC-19 缺少索引錯誤：**

```json
{
  "status": "error",
  "summary": {},
  "sources": [],
  "message": "FileNotFoundError: [Errno 2] No such file or directory: '/__tc19_missing_index__/manifest.json'"
}
```

### 4.6 檢索 Observation 驗證

`rag_agent_adapter.valid_lookup_success()` 檢查：

- summary / sources 型態、query 非空、來源數量 1 至 5 及 result_count 一致；
- mode 與 query_count 合法且一致；
- Part 篩選為 null 或 adapter 支援格式的 1 至 7 整數，且每筆來源符合已選篩選條件。**此格式驗證不等於知識庫已支援 Part 1 至 7；RC1 實際只索引 Part 3、4。**
- 每筆來源的 part、edition、PDF 檔名、pdf_page、chunk_index、chunk_id 一致，頁序及分塊序號有效，Chunk ID 不重複；
- distance 為有限實數，允許在理論 cosine distance 0 到 2 邊界有微小浮點誤差；
- 每筆內部 text、retrieval_query 非空；單查詢模式 retrieval_query 須等於 query。

只有已驗證的單一 success Observation 才能進到下一個生成節點。無效或缺失的 Observation 進入 error。上述驗證不會重讀 PDF 逐段判斷技術內容，也不能證明候選來源真正與問題相關。

## 5. RAG 生成節點介面 — `rag_answer`

`rag_answer` 是 LangGraph 內部節點，不是可直接任由 LLM 選擇的第四項工具。實作包含 `agent.py/rag_answer_node()` 與 `tools/rag_answer.py`。

### 5.1 模型及資料流

| 屬性 | RC1 設定 |
| --- | --- |
| 生成模型 | qwen3:4b-instruct（預設；與工具選擇共用同一 Ollama 服務） |
| temperature | 0 |
| keep_alive | 0 |
| num_ctx / num_predict | 4096 / 768 |
| Prompt 版本 | grounded-v4 |
| Structured Output | LangChain ChatOllama.with_structured_output；json_schema；Pydantic DraftAnswer |
| 模型輸入 | 原始 question 與候選 evidence 的短代號、授權段落文字 |
| 最大要點 | 5；每點 1 至 500 字元，1 至 3 個來源代號 |

模型只接收本次實際候選證據的短代號 S1 至 S5 及文字，不要求它自行創造完整 Chunk ID 或頁碼。程式用代號查回原始 metadata 再產生顯示內容。

### 5.2 Structured Output Definition

模型輸出 DraftAnswer（以下純為介面示意，不是標準條文或實測回答）：

```json
{
  "answer_status": "answered",
  "points": [
    {
      "statement": "根據證據所生成的參考解說",
      "source_refs": ["S1"]
    }
  ]
}
```

證據不足的輸出契約：

```json
{
  "answer_status": "insufficient",
  "points": []
}
```

程式透過 `resolve_draft()` 將 source_refs 轉為經實際來源清單確認的 Chunk ID（GroundedAnswer 的 `source_ids`），再由 `validate_citations()` 核對。

### 5.3 引用驗證與安全退回

| 檢查 | 要求 |
| --- | --- |
| JSON Schema / Pydantic | 拒絕未知欄位、違反型態及數量限制的結果 |
| answered | 至少一個非空要點，每點具有有效且不重複的來源 ID |
| insufficient | 必須為空的 points，不得同時提供未支持的主張 |
| Source aliases | 拒絕超出本次提供證據的代號 |
| Chunk ID | 必須存在於本次真實候選來源清單 |
| 最終輸出 | 由程式依 sources metadata 顯示 Part、PDF 頁序、Chunk ID；加入人工確認及不可判定合規的聲明 |

模型輸出解析失敗、引用不合法或答案生成錯誤一律走 error，證據不足也不進入 finalize。生成階段的例外訊息只回報型別，不輸出原始 Prompt、模型原始回應或授權段落。

提示詞要求保留條件、例外、適用主體及術語，區分規範性要求與例示。此做法降低無根據生成風險，但不是可證明的語意驗證機制。RC1 TC-15、TC-16 仍為 REVIEW_REQUIRED。

## 6. State-based Decision、Error Handling 與日誌

```mermaid
flowchart TD
    A["agent：LLM 選一註冊工具"] --> B{"是否取得工具呼叫？"}
    B -->|可重試| R["retry"]
    R --> A
    B -->|有效呼叫| T["tools：綁定參數並實際執行"]
    B -->|服務錯誤| E["error"]
    B -->|重試後仍無呼叫| N["no_tool"]
    T --> D["decision：核對 Observation"]
    D -->|合法 Excel success| F["finalize"]
    D -->|合法 standard_lookup success| G["rag_answer"]
    D -->|error 或格式不合法| E
    G -->|answered 且引用通過| F
    G -->|insufficient 或 error| E
    F --> S["Exit 0"]
    E --> X["Exit 1"]
    N --> X
```

| 防護層 | 失敗條件與處理 |
| --- | --- |
| Excel 檔案與 workbook | 非允許位置、副檔名、缺檔、缺工作表、缺欄位、重複必要表頭、無必要資料或解析錯誤：error |
| Tool Call | 多次呼叫、未知工具、非 dict 參數、檔名不一致或 RAG 參數無效：error |
| Excel Observation | 單一 success、必要 summary / issues 結構、非負整數計數、issue_count 一致、有效 type、requirement 字串、row 至少 2；Evidence sheet 為 TSR 或 Evidence |
| RAG Observation | 檢索結果 metadata、來源清單與摘要驗證；不合規格：error |
| RAG 生成 | 不足、解析錯誤、未知來源或模型例外：error；不輸出未驗證的主張 |
| LLM 未呼叫工具 | 最多額外重試一次（最多兩次工具選擇模型呼叫）；仍無呼叫走 no_tool |
| LLM 服務失敗 | 捕捉例外並明確回報 error |

正常 Excel 分支由 Python 程式組成審查摘要；正常 RAG 分支回傳生成節點已驗證引用的參考解說。兩者一律保留系統使用限制。

日誌中可看到 User Input、Agent Decision、Tool Call、Bound Tool Arguments（RAG）、Observation、RAG Generation（RAG）、Final Answer 及外部執行指令記錄的 Exit Code / Elapsed Seconds。`lookup_observation_for_log()` 移除來源 record 的 text 欄位；內部生成仍讀取來源文字。完整 RAG 日誌可能含標準衍生資訊，故仍採本機保管，不公開提交。

## 7. Testing & Evidence

### 7.1 已實測成果（RC1，2026-12-27）

| 驗證項目 | 案例或方法 | 實際結果 |
| --- | --- | --- |
| 原追溯工具單元測試 | test_tool.py | 17/17 PASS |
| RAG 參數綁定檢查 | 13 個項目 | 13/13 PASS |
| 引用與證據不足規則 | 3 個項目 | 3/3 PASS |
| 原作業三 Excel 回歸 | TC-01～12 | 12/12 PASS |
| 欄位順序變動 | TC-13：FSR-002，Excel 第 3 列 | PASS |
| 額外非必要欄位 | TC-14：TSR-002，Excel 第 3 列 | PASS |
| HARA 參考解說 | TC-15 | 引用自動檢查通過；REVIEW_REQUIRED |
| 系統層級安全概念 | TC-16，引導式查詢分解 | 引用自動檢查通過；REVIEW_REQUIRED |
| 查詢分解比較 | TC-17：Part 4 PDF 第 17、19 頁 | PASS；目標頁涵蓋 0/2 → 2/2 |
| 指定 Part 3 且沒有證據 | TC-18，原始問題重跑 | PASS；part_filter=3、insufficient、Exit 1 |
| 知識庫不存在 | TC-19 | PASS；缺 manifest.json，Exit 1 |
| 模型服務不可用 | TC-20 | PASS；Connection refused，Exit 1 |

RC1 Excel 測試 14/14、工具選擇 14/14、預期錯誤 2/2；對 12 個預期成功 Excel 案例核對缺失集合得 TP=10、FP=0、FN=0，Precision、Recall、F1 皆為 100%（限該測試資料集）。

完整正式驗收包含 **19 個端到端案例及 1 個獨立檢索實驗**：18 PASS、0 PASS_REVISED、2 REVIEW_REQUIRED、0 FAIL，原始案例嚴格通過率為 90%。評估器 Exit Code 2 保留人工語意審查狀態。

### 7.2 測試證據與資料範圍

- 原作業三歷史證據：[原評估結果](https://github.com/Lincoln951753/ISO26262_AI_Agent/blob/assignment-3/logs/assignment3/evaluation_results.txt)、[原 Ground Truth](https://github.com/Lincoln951753/ISO26262_AI_Agent/blob/assignment-3/test_data/assignment3_ground_truth.json)。
- 作業四不修改原 Ground Truth 或作業三評估程式；新增 `evaluate_assignment4.py` 讀取記錄的真實結果。
- RC1 評估摘要、本機日誌名稱、Podman 執行命令、實測時間與環境記載於 [README](README.md)。
- Excel 評估集合使用 type、requirement、row；工作表與最終文字不能從 F1 指標推得全部正確。
- RAG 測試核對資料來源、流程、引用有效性和拒答表現，不據此計算語意準確率。案例數有限，亦未逐一測試所有程式邊界與 Issue 類型。
- TC-15 暴露率與危險事件頻率的用詞、TC-16 ASIL 繼承的適用條件及架構迭代敘述尚有語意缺失，未標記人工審查通過。

## 8. Limitations & Future Work

1. 單一目標選擇一工具，不支援 Excel 兩工具或 Excel+RAG 的自主串接、完整 ReAct 或無限循環 Planning。
2. RAG 只索引 Part 3、4。其他 Part、OCR、複雜圖表、條文結構化擷取與完整標準覆蓋尚未完成驗證。
3. 引導式查詢分解已於指定問題驗證；自動化分解仍未達目標頁涵蓋門檻，不列為已完成能力。
4. 來源識別碼及格式驗證不能證明語意蘊涵、證據充分性、工程需求適切性、ASIL 評估或 ISO 26262 符合性。不得以 LLM 回答取代功能安全工程師。
5. Excel 工具只處理專案自訂欄位與單一上層引用，未支援任意資料結構、多對多追溯或證明實際測試執行。
6. RC1 已在開發機 Podman 內實測；作業四已完成同主機乾淨 Clone 代表性重現驗證；獨立 Linux / macOS 驗證尚未完成。作業三的重現結果僅適用歷史版本。
7. 正式標準原文、向量知識庫與完整 RAG 日誌不納入公開 GitHub。使用者具備合法授權及適當使用範圍才可自行重建知識庫。

## 9. 參考資料與版本依據

- [作業二 Git 標籤](https://github.com/Lincoln951753/ISO26262_AI_Agent/tree/assignment-2)
- [作業三正式工具規格](https://github.com/Lincoln951753/ISO26262_AI_Agent/blob/assignment-3/TOOL_DEFINITION.md)
- [本專案 README](README.md)
- [Agent](agent.py)；[Traceability](tools/traceability_check.py)；[Evidence](tools/evidence_check.py)；[Standard Lookup](tools/standard_lookup.py)；[RAG adapter](tools/rag_agent_adapter.py)；[RAG 生成](tools/rag_answer.py)；[作業四評估器](evaluate_assignment4.py)
- [LangGraph 官方文件](https://docs.langchain.com/oss/python/langgraph/overview)、[Pydantic 官方文件](https://docs.pydantic.dev/)、[Chroma 官方文件](https://docs.trychroma.com/)、[Ollama 官方文件](https://docs.ollama.com/)、[openpyxl 官方文件](https://openpyxl.readthedocs.io/)
- ISO 26262-3:2018、ISO 26262-4:2018（本機取得授權的標準文件）：[ISO 官方網站](https://www.iso.org/)。
