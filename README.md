# h3-colab-queue

**松音 [h3-colab-skill](https://github.com/dseditor/h3-colab-skill) 的外掛**：替它加上「排隊等 GPU」、
「機器自己關機的保護」和「看進度的網頁」。生成圖片、影片、配音的還是松音的程式，本專案只管它的前後。

> 本專案不是松音的官方專案。用法和 manifest 寫法請先看 h3-colab-skill 的說明。

| 你遇到的問題 | 這個外掛做的事 |
|---|---|
| L4 常常 `503`，沒有空位 | 自動排隊：15、25、45、75、90 秒後再試，之後每 90 秒一次，最多 6 小時；**等待時不扣點** |
| 電腦睡著、斷網、終端機被關，Colab 機器卻一直開著扣點 | Colab 機器上跑一個保護程式：這台電腦 20 分鐘沒聯絡、或超過時間上限，**機器自己關機** |
| 生成卡住，不知道有沒有在動 | 每 3 分鐘看一次下載量、ComfyUI 步數和紀錄；25 分鐘完全沒變化就停下來關機 |
| 不知道現在跑到哪 | 本機狀態網頁：排隊狀態、7 個步驟、每支進度、影片播放、關機按鈕、點數預估 |
| 跑到一半停了，要補做 | 同一份 manifest 再跑：已經做好的自動跳過；`--redo` 指名重做（舊檔改名保留） |

![狀態網頁：點數與預估、批次紀錄、7 個步驟、每支進度、影片播放、執行紀錄](docs/dashboard.jpg)

*狀態網頁（`python dashboard.py`）：一支 5 秒 480P 的實測，L4 排隊約 5 分鐘、生成 3.3 分鐘、用掉 0.28 點，做完自動關機。*

## 最簡單的用法：把網址丟給你的 AI
在 Claude Code、Codex、Antigravity 這類會執行指令的 AI 裡貼上：

> 用 https://github.com/greenQQQ/h3-colab-queue 幫我在 Colab 上做 H3 影片

AI 會照 `AGENTS.md` 帶你走完：
1. 問你要放在哪個資料夾，下載本專案和松音的程式。
2. 缺少工具時，告訴你要裝什麼。
3. 給你一個 Google 登入連結。你用 AI Pro 帳號登入，把代碼貼回對話。
4. 問你要做什麼、素材在哪、規格和預算。
5. 寫好設定、給你確認後才開機。

你只需要給它**素材的檔案路徑**和**登入代碼**。登入檔 `token.json` 是程式自己產生、自己讀的，不用交給 AI。

下面是自己動手的做法。

## 需要
- Google AI Pro（含 Colab 運算單元）
- Windows、macOS 或 Linux，有 [git](https://git-scm.com/downloads)、[uv](https://docs.astral.sh/uv/getting-started/installation/)、Python 3.10 以上
- 本專案只用 Python 標準函式庫，不用 `pip install`

## 安裝
```
git clone https://github.com/greenQQQ/h3-colab-queue.git
cd h3-colab-queue
python h3q.py setup
```
`setup` 會做兩件事：
1. 沒有 colab-cli 的話，用 `uv tool install google-colab-cli` 裝好。
2. 從 GitHub 下載松音的 h3-colab-skill 到 `vendor/`（之後再跑一次就是更新）。要固定版本：`python h3q.py setup --ref <commit>`。
   想順便拿松音手動用的 Colab 筆記本（[minimax-h3-colab](https://github.com/dseditor/minimax-h3-colab)）：加 `--notebooks`。

### 登入（只要一次）
```
python vendor/h3-colab-skill/h3-multimodal-colab/scripts/colab_login.py url
```
照它給的連結用 **AI Pro 的帳號**登入、按允許，再把 Google 給的代碼貼回：
```
python vendor/h3-colab-skill/h3-multimodal-colab/scripts/colab_login.py code <代碼>
python h3q.py check
```
登入檔在 `~/.config/colab-cli/token.json`，等於帳號鑰匙：不要給別人、不要放進 git。

## 用法
manifest 的寫法和松音的完全一樣（見 h3-colab-skill 的 `references/manifest.md`）。範例：`examples/text_5s/manifest.json`。

```
python h3q.py run examples/text_5s/manifest.json --wait-fast
```
成品在 manifest 旁邊的 `out/`。看進度：雙擊 `dashboard.bat`，或 `python dashboard.py`（http://127.0.0.1:8766/，只有這台電腦看得到）。

| 參數 | 預設 | 說明 |
|---|---|---|
| `--gpu` | manifest 的 `gpu` 或 L4 | `L4`、`G4`、`A100`、`H100` |
| `--wait-fast` | 關 | 沒空位就排隊（15、25、45、75、90 秒，之後每 90 秒，最多 6 小時） |
| `--wait-gpu 小時` | 0 | 改成每 `--wait-every` 分鐘（預設 10）試一次，最多等幾小時 |
| `--max-minutes` | 150 | 整批時間上限；機器上的保護再多給 10 分鐘。大批次要設夠 |
| `--heartbeat-minutes` | 20 | 這台電腦幾分鐘沒聯絡，機器就自己關 |
| `--stall-minutes` | 25 | 幾分鐘完全沒進度就判定卡住 |
| `--dry-run` | 關 | 只檢查 manifest、列出這次要做的，不開機 |
| `--redo a,b` | | 這幾個一定重做；舊檔改名成 `a_舊_<月日-時分>.mp4` 留著 |
| `--only a,b` | | 只做這幾個（它們用 `@id` 用到的前面成品會一起帶上，已經做好的照樣跳過） |
| `--force` | | 全部重做（舊檔改名保留） |
| `--confirmed` | | 兩支以上影片：使用者確認過規格才能送（跟松音的規則一樣） |
| `--with-pictures` | | 傳給 h3run.py：這次也下載生圖模型 |

其他指令：
```
python h3q.py check                   登入、運算單元、開著的機器
python h3q.py sessions                帳號上開著的機器
python h3q.py stop --session <名字>    關掉一台
python h3q.py stop --all              關掉全部（h3skill- 開頭的）
```

## 運作方式
1. 開機前先用松音 `h3run.py` 自己的規則檢查 manifest：寫錯就停，不花點數。
2. 排隊開一台 GPU（名字 `h3skill-q-…`，松音的工具也看得到、關得掉）。
3. 上傳 `h3q_guard.py` 到機器上，在背景跑：超過時間上限、或這台電腦太久沒聯絡，它會呼叫 Colab 的
   `unassign` 讓機器自己關掉（跟 `google.colab.runtime.unassign()` 是同一個呼叫）。
4. 把這台機器交給松音的 `h3run.py run … --session <名字> --stop-after`：安裝、下載模型、生成、下載回電腦都是它做的。
5. 本工具每 3 分鐘看一次機器上的進度（這同時就是給保護程式的「我還在」）；卡住、或你在網頁按停止，就停下並關機。
6. 不管怎麼結束，最後都再確認一次機器已經關了。

## 狀態網頁
- 帳號：剩餘運算單元、扣點速度、開著的機器（可以直接關機）。
- 點數預估：網頁開著時每分鐘記一次點數，用最近 14 天的實際用量估「哪天用完」。
  在 `~/.config/h3-colab-queue/plan.json` 寫上每月發點數的日期，還會算下次發點數時剩多少、各批大約哪天到期：
  `{"billing_day": 2, "first_grant": "2026-12-02", "expire_days": 90}`（到期日是照 Colab 一般 90 天的規則推算）。
- 批次：排隊倒數（可以按「立即再試」）、7 個步驟、機器保護倒數、每支的狀態和耗時、做好的影片、執行紀錄。

## 關於 Colab 的使用規則
- 排隊重試是同一個帳號、間隔 15 秒以上地要一台機器，跟手動一直按「連線」一樣。**請只用自己的一個帳號**，不要輪流換帳號。
- 機器一開就照時間扣點；這個外掛的保護都是為了「做完或出事就關機」。

## 測試
```
python selftest.py
```
用假的 colab-cli 和假的 h3run.py（`tests/`）把排隊、保護、卡住、停止、跳過、重做、網頁跑一遍，不連 Colab、不扣點。

## English (short)
A companion for [dseditor/h3-colab-skill](https://github.com/dseditor/h3-colab-skill): it queues for a Colab GPU
(retries on 503, waiting is free), starts a guard on the VM that releases the runtime if your computer goes silent
or the batch runs over time, stops stalled batches, skips finished jobs, and shows a local status page.
The generation itself is done by h3-colab-skill's `h3run.py`, which `python h3q.py setup` downloads from its GitHub.
Easiest start: give this repo's URL to an AI coding agent (Claude Code, Codex, Antigravity…). `AGENTS.md` tells it to
install everything, walk you through the Google sign-in (you paste back a one-time code), ask what to make, and get
your OK before any GPU is opened.
Not affiliated with dseditor. See NOTICE.md for credits and licenses. MIT License.
