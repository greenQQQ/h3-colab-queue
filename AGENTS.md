# 給 AI 代理（Claude、Codex、Gemini／Antigravity…）

先讀 `README.md`。生成的規則、manifest 寫法、提示詞寫法全部照 h3-colab-skill：
`vendor/h3-colab-skill/h3-multimodal-colab/SKILL.md` 和 `references/`（沒有 `vendor/` 就先 `python h3q.py setup`）。

## 送出前
- 先 `python h3q.py check`：已登入、運算單元夠、沒有忘記關的機器。
- 兩支以上的影片，先跟使用者確認規格（解析度、直式或橫式、秒數），確認後才加 `--confirmed`。
- 大批次把 `--max-minutes` 設夠（例如 15 秒 720P 一支抓 18 分鐘），並告訴使用者大約多久、大約多少點。
- 想排隊等 GPU 就加 `--wait-fast`。不要自己寫迴圈一直重開。

## 跑的時候
- `h3q.py run` 要一直跑到結束（大批次可能幾小時）：用背景執行，不要中途關掉它的終端機。
- 進度看 `<manifest 資料夾>/out/run.log` 或狀態網頁（`python dashboard.py`）。

## 重跑
- 補做沒完成的：同一份 manifest 直接再跑，做好的會自動跳過。
- 使用者指名重做：`--redo <id,id>`；只做某幾個：`--only <id,id>`。不要為了重做去刪 `out/` 裡的檔案。

## 結束後
- `python h3q.py sessions` 確認 0 台機器，回報：每個成功與否、總分鐘數、點數前後。

## 不要做
- 不要把 `~/.config/colab-cli/token.json` 複製到任何地方、貼到對話或放進 git。
- 不要改 `vendor/` 裡松音的檔案；要改行為就改本專案的程式。
- 不要用多個帳號輪流排隊。
