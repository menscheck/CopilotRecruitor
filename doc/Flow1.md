```mermaid
graph TD
    %% 定義樣式
    classDef hr fill:#e1f5fe,stroke:#01579b,stroke-width:2px,color:#01579b;
    classDef system fill:#f3e5f5,stroke:#4a148c,stroke-width:2px,color:#4a148c;
    classDef ai fill:#fff3e0,stroke:#e65100,stroke-width:2px,stroke-dasharray: 5 5,color:#e65100;
    classDef startend fill:#c8e6c9,stroke:#1b5e20,stroke-width:2px,color:#1b5e20;

    %% 泳道定義：HR
    subgraph HR_User [👤 HR 使用者操作]
        Start((開始)):::startend
        Step1_HR[1. 上傳/貼上職缺 JD 文字檔]:::hr
        Step2_HR[2. 設定 Gmail 篩選規則<br/>例如: 主旨包含應徵軟體工程師]:::hr
        Step3_HR[3. 點擊「開始批量篩選」按鈕]:::hr
        Step6_HR_View[6. 進入儀表板查看結果<br/>點擊查看 AI 解釋報告]:::hr
        Step7_HR_Decide[7. 審核並點擊<br/>「發出面試邀請」]:::hr
        End((結束: 標記為待面試)):::startend
    end

    %% 泳道定義：系統與 AI
    subgraph System_AI [🤖 系統與 AI Agent 協同運作]
        Step1_Sys[系統: 存入資料庫<br/>轉化為語義向量]:::system
        Step2_Sys[系統: 連接 Google Workspace API<br/>儲存篩選條件]:::system

        subgraph Agent_Running [🔥 AI Agent 啟動與自動處理]
            Step3_AI_Start[Agent 啟動: 調用 Gmail API<br/>搜索郵件並提取附件 PDF/DOCX]:::ai

            Step4_AI_Classify[4. AI 自動分類:<br/>分析主旨/內容，調用 LLM<br/>判斷最匹配的 JD ID]:::ai
            Step4_AI_Bind[數據分派:<br/>綁定履歷附件與對應 JD ID]:::system

            Step5_AI_Parse[5. 自動處理:<br/>調用 Document AI 解析為 JSON]:::ai
            Step5_AI_Embed[調用 Embeddings API:<br/>計算語義相似度分數]:::ai
            Step5_AI_LLM_Report[調用 LLM API:<br/>生成分數解釋、優劣勢報告]:::ai
            Step5_Sys_Store[系統: 將分數與結構化報告<br/>存入資料庫]:::system
        end

        Step6_Sys_Display[系統: 顯示依 AI 分數排列的履歷清單<br/>展示可解釋性報告]:::system
        Step7_Sys_Mark[系統: 標記候選人狀態<br/>為「待面試」]:::system
    end

    %% 流程連接
    Start --> Step1_HR
    Step1_HR -->|JD 內容| Step1_Sys
    Step1_Sys --> Step2_HR
    Step2_HR -->|篩選規則| Step2_Sys
    Step2_Sys --> Step3_HR
    Step3_HR -->|觸發信號| Step3_AI_Start

    Step3_AI_Start -->|提取的履歷| Step4_AI_Classify
    Step4_AI_Classify -->|匹配結果| Step4_AI_Bind
    Step4_AI_Bind --> Step5_AI_Parse

    Step5_AI_Parse --> Step5_AI_Embed
    Step5_AI_Embed --> Step5_AI_LLM_Report
    Step5_AI_LLM_Report -->|完整報告數據| Step5_Sys_Store

    Step5_Sys_Store -->|數據準備就緒| Step6_Sys_Display
    Step6_Sys_Display --> Step6_HR_View

    Step6_HR_View --> Step7_HR_Decide
    Step7_HR_Decide --> Step7_Sys_Mark
    Step7_Sys_Mark --> End
```
