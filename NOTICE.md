# 第三方來源與致謝

## dseditor/h3-colab-skill（MIT）
https://github.com/dseditor/h3-colab-skill — Copyright (c) 2026 dseditor (DSLab)

- 圖片、影片、配音的生成全部由它的 `h3-multimodal-colab/scripts/h3run.py` 完成。本專案**不附帶**它的檔案：
  `python h3q.py setup` 會從它的 GitHub 下載到 `vendor/`（不進本專案的 git）。
- `qcommon.py` 裡的 `colab()`、`token_ok()`、`usage()`、`sessions()`、`remote_exec()` 改寫自它的 `h3run.py`，
  依 MIT 授權保留以下聲明：

```
MIT License

Copyright (c) 2026 dseditor (DSLab)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## dseditor/minimax-h3-colab
https://github.com/dseditor/minimax-h3-colab — 手動在 Colab 開的筆記本。這個 repo 沒有標授權，
所以本專案不複製它的任何內容，只在 `python h3q.py setup --notebooks` 時從它的 GitHub 下載到 `vendor/` 給你參考。

## 模型
生成時在 Colab 上下載的模型各自依其來源授權（見 h3-colab-skill 的 README「授權與來源」）。

## 參考
排隊重試的間隔（15、25、45、75、90 秒，之後每 90 秒）參考自 https://github.com/deancyl/colab-minimax-h3-studio 。
