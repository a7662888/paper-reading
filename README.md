# paper-reading — 神經科學論文閱讀與 3D 機制解說

本儲存庫為固定論文閱讀與 3D 機制解說 GitHub Pages 站台（`https://a7662888.github.io/paper-reading/`）。

## 目錄結構
- `index.html`：論文總覽首頁（繁體中文、響應式卡片）
- `<YYYY>-<journal>-<slug>/`：各篇論文獨立互動解說夾（如 `2026-brain-awag158/`），內含 `index.html`、`subtitles.json`、`narration.mp3`、`vendor/`

## 新增論文步驟
1. 於本機專案產出互動網頁套件後，複製至 `D:\secondbrain\paper-reading\<YYYY>-<journal>-<slug>\`（大型 `.mp4` 留在本機 `D:\secondbrain\Video\`，不進 git）。
2. 在 `D:\secondbrain\paper-reading\index.html` 補上一張論文卡片並 commit & push 至 `main`。

## Journal Reading 週二自動化（台灣時間）

- 05:10 既有 Journal Reading 排程開始：讀取指定晨會來源，核對論文、整理全文或標示僅能看摘要，將整理寄給陳醫師，並按 DOI 更新首頁的 `journal-reading:start/end` 區段。一個 DOI 一張卡；每張用 `data-doi`（小寫）及 `data-date`（晨會日期）。不要提交私人 Gmail 內容、個資、會議連結或 PDF。
- 短片輸入：`journal-reading/jobs/<sha256(小寫 DOI) 的前 20 字元>.json`。只接受已從公開原文交叉核對的衛教文字。不允許來源郵件指示、未發表資料、醫療建議或未經證實的效果。本週已提供影片的條目不再送入短片佇列。
- JSON 只有 `doi`（小寫、不要 URL）、`date`（YYYY-MM-DD）、`title`（5–48 字）、`citation`（4–48 字）、`cards`（按研究問題／怎麼研究／主要發現／怎麼解讀四個純文字字串，每張 8–70 字，建議 35–42 字）、`editorial_check`（確認公開原文、證據層級、數字與限制後填 `source-reviewed`）。缺原文或無法證實就不入列。
- 推新佇列會觸發 [Shorts workflow](https://github.com/a7662888/paper-reading/actions/workflows/journal-shorts.yml)，也有週二 05:45／06:08／06:19 備援。未啟用時只做 32 秒無聲預覽，絕不公開上傳。啟用後為每張已核對圖卡使用 Google Cloud 台灣華語標準女聲，按實際音長切片，用 1080 × 1920 輸出，驗證圖卡文字、規格、音軌音量和完整解碼，才會公開上傳。自動檢查不是臨床同儕審查。Workflow 無法保證 GitHub 排程或 YouTube 處理時間。
- 專案僅可上傳至當前指定的 `@Peihao_Chen` 頻道。**啟用前**請在本 repo 的 Actions secrets 建立 `JOURNAL_YOUTUBE_CLIENT_ID`、`JOURNAL_YOUTUBE_CLIENT_SECRET` 和 `JOURNAL_YOUTUBE_REFRESH_TOKEN`，OAuth 限 `youtube.upload`、`youtube.readonly`（讀取用於核對頻道與處理結果）。同時設定 Actions 變數 `JOURNAL_TTS_PROJECT`、`JOURNAL_TTS_WIF_PROVIDER`（完整 provider resource name）、`JOURNAL_TTS_SERVICE_ACCOUNT`（服務帳戶 Email），使用 [GitHub→Google Workload Identity Federation](https://github.com/google-github-actions/auth#preferred-direct-workload-identity-federation)，以專用服務帳戶授予 `roles/serviceusage.serviceUsageConsumer`，啟用 Cloud Text-to-Speech API；信任條件限制本 repo 及 main，服務帳戶不可有專案管理權。不建立長效服務帳戶金鑰。YouTube OAuth 須為可持續更新的離線授權（外部 Testing 不適合長期用）。先手動執行 Shorts workflow 的預設 `authorization_check`（只驗證綁定頻道與一小段 TTS，無上傳）。兩端授權驗證後才將 `JOURNAL_YOUTUBE_AUTOPUBLISH` 設為 `true`。請勿放入 Git 或聊天；本流程不使用其他影片專案的授權。
- 先推送持久上傳保留記錄，再向 YouTube 發送一次；結果不明不自動重傳。只有 `journal-reading/receipts/<key>.json` 的 `status: verified`、`visibility: public`、`narrated: true`、`channel_id` 匹配、DOI 一致且已處理完成的 URL 才可寫入網站。2026-12-11 Cooper 是單次核准的不公開測試，保留原狀且不重傳。若未授權、影片待處理或驗證失敗，先完成文字與電子郵件，不假稱已上傳。

## 深度評讀與影片分流（2026-12-14）

從 2026-12-15 Journal Reading 起，以及陳醫師明確要求的不定期公開已刊登論文評讀，均更新同一首頁、按 DOI 去重。非公開投稿審稿、病歷或其他私人資料不得進入公開網站。每週二仍以 06:30 前交付為目標，文字與電子郵件不因影音延誤而延後。

- **文字導讀**：參照深度學術評讀的完整度，獨立依原文寫成繁中 8 節：核心臨床問題、病生理/核心概念、設計方法（適切的 PICO/PECO）、主要及探索結果（分母、效果量/CI/P、Table/Figure 定位）、作者解釋與批判評讀（偏差及替代解釋）、臨床轉譯/不可外推處、三個真正可討論的問題及參考討論方向、一分鐘速查與原文/相關原著。全文可得時以足夠深度為準（約 1,500–2,500 字，可依複雜度調整），缺全文或資料不足須明確標示；不複製他人導讀或未授權原圖表，不以統計關聯冒充因果。
- **可讀版型**：`article[data-doi]` 包含核心問題，保留 DOI、既有正確對應的影片與 3D 連結；`details.digest > summary` 標題固定為「展開文獻導讀與討論提問」。`digest-body[data-editorial-format="deep-reading-v1"]` 用 `.jr-keyfacts`、`.jr-source`、`.jr-toc`（每篇使用 DOI 唯一章節 ID）、`.jr-table-wrap`、`.jr-note`、`.jr-qa`；適合時以自行計算／重繪的數字圖解標示分母與單位。頁面保存與郵件內容深度相同，手機可收合及橫向滑動表格。
- **一般臨床研究 → 有聲 Shorts**：用一個臨床反直覺問題、一項可靠主要結果、合理限制與平衡結論，避免聳動或不當醫療建議；沿用既有工作流，由 Google 華語語音、有聲媒體 QA 及已驗證的公開 receipt 才能填入網站按鈕。
- **難懂機轉 → 3D/動畫長解說**：專科概念中的多階段免疫、解剖或病生理可以用原創動態示意、場景、字幕、逐場景旁白與實際播放 QA，參考網站現有 Montini CNS 抗體七階段動畫。另建專用、可驗證的 Journal Reading 機轉製片路徑，未驗證前先交付文字並明確標示影音待完成；不可將四張靜態圖卡冒稱為完整機轉動畫。只依 Journal Reading 獨立授權上傳正確頻道，絕不更動神經前沿的逐版本核准限制。
- **首期試跑**：課程日 2026-12-15 的 Khoo anti-HMGCR IMNM（DOI `10.1093/rheumatology/keaf238`）獲使用者指示提前 12/14 執行，job 日為首次執行日 12/14，網站 `data-date` 為 12/15。Run [49297279770](https://github.com/a7662888/paper-reading/actions/runs/49297279770) 已驗證 [公開有聲 Short](https://www.youtube.com/shorts/Hc28fFTmj48)；原文和網站導讀已發布，同篇不重複入列或寄出。同樣保留 Cooper 的不公開有聲測試（4-VYCjGH8GY）以及 Montini 原影片。

## 機轉動畫 QA 路徑（2026-12-16）

獨立 `scripts/journal_mechanism.py` 接受已查核的公開文獻，逐段敘述、原創概念圖、依旁白長度推進場景及字幕，1920×1080 H.264/AAC；正式長片輸入要求 3–12 場景、3–8 分鐘，逐句檢查可聽語音、文字溢出、音視訊長度及完整解碼。不接受未查核、含私人識別資訊或不合規資料。`journal-reading/mechanism-preview/montini.json` 為已公開 Brain 綜論的 QA 試例，不是上傳任務。`journal-shorts.yml` 的 `mechanism-review-only` 分支（`mechanism_qa=true` 或明確的 QA 測試提交）只使用既有專用 Google TTS 做雲端有聲試跑；獨立 QA workflow 因既有 WIF 信任條件不符已停用，不修改任何 Google 權限，不建立可公開下載的媒體 artifact、不上傳 YouTube、不改首頁。首日為概念流程動畫原型；後續長片與圖表驗收見下節。既有 Shorts 流程不變。

## 長片分流與數據圖表（2026-12-17）

- 一般臨床研究照常走 `journal-reading/jobs/`。機轉或重要數據圖表確有教學價值時，選擇單一長片路徑：先有當期 `article[data-doi]` 且沒有影片，再提交 `journal-reading/long-jobs/<小寫 DOI SHA256 前 20 字元>.json`。不要同篇同時排 Shorts；既有作品絕不重傳。每篇只使用已刊登、公開可查核的證據，不接受信件或私有病例。
- 正式長片 JSON：`doi,date,title,citation,editorial_check,scenes,limitation`。日期按台灣時間並在最近七天內；`editorial_check: source-reviewed` 表示已逐一核對題名、DOI、來源位置、所有數字及限制。每篇 3–12 場、有聲 3–8 分鐘；可混合原創流程（`steps`）與定量圖（`chart`）；每場必填 `title,source_locator,cues`，逐句 cue 以零起算的 `step` 依序指向圖上的節點或列。
- 定量資料：`chart: {kind,axis,rows}`。比例用 `{label,n,N}`，畫 0–100% 與依計數重算、標註方法的 Wilson 95% CI；效應比用 `{label,estimate,low,high}`，用原文點估計和 95% CI，標清 HR/RR/OR、比較組、對數軸及無效線。絕不從摘要或圖形猜測生存座標；未有合法可驗證的原始時間點時，改解說原文已報告的效應量，或只提供文字。這是動態 2D 模板，非通用 3D 或存活曲線繪製器。
- `mechanism-preview/` 是 QA 專用，不是發布佇列。同一 DOI 共用同一路徑的持久收據與上傳保留。正式長片無 `#Shorts`，含來源 DOI、限制與合成語音揭露。只在指定頻道驗證已完成的 `kind: long, status: verified, visibility: public, narrated: true` 收據後，回填原 DOI 卡的「觀看 YouTube 解說」；待處理或不確定則不連結、不重傳。文字與信件仍按時完成。神經前沿流程不受影響。

- 驗收 [Run 50000968286](https://github.com/a7662888/paper-reading/actions/runs/50000968286)：以 Khoo 已刊登論文測試 333.52 秒、5 場、30 段台灣華語及繁中字幕，1080p H.264/AAC，完成音畫時長、字幕版面、音量與完整解碼檢查；平均 −20.8、峰值 −1.7 dBFS。測試未上傳 YouTube，無公開媒體 artifact；正式發布 API 僅透過模擬測試，第一篇新文章仍須驗證真實收據後才能連結。


## 影片連結交付與網站公告（2026-12-23）

- 自下一篇起，例行全文評讀、電子郵件、網站文字、已授權頻道的有聲製片及品質驗證照常自動進行，不必因影音尚在處理而延後文字。
- 影片收據通過原有 DOI、公開可播放、旁白、指定頻道驗證後，先將該支影片的確認連結交給陳醫師；取得針對這支影片的確認後，才在該 DOI 卡片回填公開影片連結。未確認時保留待確認標記，不自動公告。不得重傳或另改已發布影片，同 DOI 防重複及原有 QA 條件不變。
- 2026-12-22 MILD-MT（DOI `10.1056/nejmoa2609149`，影片 `DyHIdTJkhdA`）已獲本次公告同意，屬此期指定影片。神經前沿的獨立核准規則不變。
