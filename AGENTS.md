# 給 AI 代理（Claude、Codex、Gemini／Antigravity…）

先讀 `README.md`。生成的規則、manifest 寫法、提示詞寫法全部照 h3-colab-skill：
`vendor/h3-colab-skill/h3-multimodal-colab/SKILL.md` 和 `references/`（沒有 `vendor/` 就先 `python h3q.py setup`）。

## 使用者只丟給你這個 GitHub 網址時
使用者可能什麼都還沒裝。照順序帶他做完，每一步做完再進下一步；能自己跑的指令就自己跑，不要叫使用者打指令。

1. **放哪裡**：問使用者要把專案放在哪個資料夾（沒意見就用家目錄下的 `h3-colab-queue`），然後 `git clone`。
2. **工具**：檢查 `git`、`uv`、`python --version`（3.10 以上）。缺什麼就告訴使用者要裝什麼、給官方下載連結，裝好再繼續。
3. **下載松音的程式**：`python h3q.py setup`。它會裝 colab-cli，並把 h3-colab-skill 下載到 `vendor/`。接著讀 `vendor/h3-colab-skill/h3-multimodal-colab/SKILL.md`。
4. **登入 Colab**：先跑 `python h3q.py check`。已經登入（例如用過松音的技能）就跳過這步。沒登入的話：
   - 你跑 `python vendor/h3-colab-skill/h3-multimodal-colab/scripts/colab_login.py url`，把印出的連結給使用者。
   - 請使用者用**有 Google AI Pro 的帳號**登入、按允許，把頁面上的代碼貼回對話。
   - 你跑 `colab_login.py code <代碼>`，再跑一次 `check`。
   - 登入檔 `token.json` 是程式自己產生、自己讀的。**不要向使用者要這個檔案、不要打開它、不要問它放在哪裡**。
5. **問要做什麼**，一次問清楚：
   - 要圖片、影片、對嘴影片，還是配音？
   - 有哪些素材：角色參考圖、首幀圖、音樂或人聲檔。請使用者給**檔案路徑**，你自己去讀。
   - 規格：直式或橫式、幾秒、解析度、幾支。
   - 預算：`check` 會顯示目前剩多少點，告訴使用者這批大概用幾點。
6. **寫 manifest**：照 SKILL.md 和 `references/manifest.md` 寫在使用者的素材資料夾旁邊。先用 `--dry-run` 驗證，再把摘要給使用者看，確認後才送出。
7. **送出和回報**：照下面「送出前」以後的規則。順便告訴使用者可以開狀態網頁（`python dashboard.py`）看進度。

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
