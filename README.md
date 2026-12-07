# paper-reading — 神經科學論文閱讀與 3D 機制解說

本儲存庫為固定論文閱讀與 3D 機制解說 GitHub Pages 站台（`https://a7662888.github.io/paper-reading/`）。

## 目錄結構
- `index.html`：論文總覽首頁（繁體中文、響應式卡片）
- `<YYYY>-<journal>-<slug>/`：各篇論文獨立互動解說夾（如 `2026-brain-awag158/`），內含 `index.html`、`subtitles.json`、`narration.mp3`、`vendor/`

## 新增論文步驟
1. 於本機專案產出互動網頁套件後，複製至 `D:\secondbrain\paper-reading\<YYYY>-<journal>-<slug>\`（大型 `.mp4` 留在本機 `D:\secondbrain\Video\`，不進 git）。
2. 在 `D:\secondbrain\paper-reading\index.html` 補上一張論文卡片並 commit & push 至 `main`。
