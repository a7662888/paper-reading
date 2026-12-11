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
- 推新佇列會觸發 [Shorts workflow](https://github.com/a7662888/paper-reading/actions/workflows/journal-shorts.yml)，也有週二 05:45／06:08／06:19 備援。先渲染 1080 × 1920、32 秒無聲直式圖卡，做內容欄位、字幕邊界、規格及解碼檢查。自動檢查不是臨床同儕審查。Workflow 無法保證 GitHub 排程或 YouTube 處理時間。
- 專案僅可上傳至當前指定的 `@Peihao_Chen` 頻道。**啟用前**請在本 repo 的 Actions secrets 建立 `JOURNAL_YOUTUBE_CLIENT_ID`、`JOURNAL_YOUTUBE_CLIENT_SECRET` 和 `JOURNAL_YOUTUBE_REFRESH_TOKEN`，OAuth 限 `youtube.upload`、`youtube.readonly`（讀取用於核對頻道與處理結果）。需使用允許不公開上傳的 Google API 專案。驗證頻道及授權後，再將 Actions 變數 `JOURNAL_YOUTUBE_AUTOPUBLISH` 設為 `true`。請勿放入 Git 或聊天；本流程不使用其他影片專案的授權。
- 先推送持久上傳保留記錄，再向 YouTube 發送一次；結果不明不自動重傳。只有 `journal-reading/receipts/<key>.json` 的 `status: verified`、匹配 DOI、預定頻道且處理完成的不公開 URL 才可寫入網站；在公開頁連結 unlisted 影片後，任何看見該連結的人都能看。若未授權、影片待處理或驗證失敗，先完成文字與電子郵件，不假稱已上傳。
