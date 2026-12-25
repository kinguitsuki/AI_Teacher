🌐 [English](en/local-avatar.md) | **日本語**

# ローカル環境の先生（サンプル男性 × 口の同期）

本番モード内のローカル環境では、HeyGen には接続せず、次の先生が授業をする。デモ環境では `TEACHER_PHOTO_PATH` に指定した写真を表示し、ブラウザの音声で話す。本番モードのサーバーAIでは HeyGen を使う。

| 状態 | 先生の見え方 | 声 |
|---|---|---|
| ふだん（その場で作った授業） | サンプルの女性の顔画像（フェルメールの絵画）（話している間は、光の輪が広がる） | ブラウザの音声 |
| 動画を事前に作った台詞 | 口が音声に合わせて動く動画（lipsink_talk） | 動画の音声（Windows の音声合成） |

デモとローカルでは「アバターに接続 / 切断」「マイクのミュート」を出さず、HeyGen の案内も出ない。

## なぜ「事前に作る」のか

口の同期は、音声の約 **37 倍**の時間がかかる（軽い設定でも、10.6 秒の台詞で 6 分 34 秒。RTX 4060 Laptop・VRAM 8GB）。
その場で先生が話す用途には使えない。そこで、授業の台詞を事前に動画にしておき、授業では「できている台詞だけ」動画で話す。

## 使い方

1. **顔画像と接続先**（backend/.env。設定済み）
   ```
   LIPSYNC_FACE_PATH=C:\project\practice\parts\lipsink_talk\third_party\LivePortrait\assets\examples\source\s10.jpg
   LIPSYNC_URL=http://127.0.0.1:8100
   ```
2. **lipsink_talk のサーバーを起動**（別のターミナル。作っている間、GPU を使い切る。Ollama のモデルは、スクリプトが先に降ろす）
   ```powershell
   cd C:\project\practice\parts\lipsink_talk
   $env:IMAGE_UPSCALE_SIDE="0"; $env:FACE_RESTORE_WEIGHT="0"; $env:LATENTSYNC_STEPS="20"; $env:LATENTSYNC_GUIDANCE="2.0"
   .venv\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 8100
   ```
3. **台詞を動画にする**（backend フォルダーで）
   ```powershell
   .venv\Scripts\python.exe -m scripts.prerender_clips math-pythagoras --dry-run   # 件数と時間の目安だけ
   .venv\Scripts\python.exe -m scripts.prerender_clips math-pythagoras --limit 1   # 1 件だけ試す
   .venv\Scripts\python.exe -m scripts.prerender_clips math-pythagoras             # 全部
   ```
4. 画面でローカル環境を選び、同じ単元を始める。できている台詞は動画で話す。

- ローカルの授業は保管される（`.cache/local-lessons`）。同じ単元・同じモデル・同じ指示なら、同じ台詞になるので、作った動画がそのまま使われる。
  保管するのは通常の授業だけ。単元テスト、弱点の補強・対策テスト、アップロードした資料から作った授業は保管しない。
  プロンプトを変えると授業が作り直されるので、動画も作り直す。
- 動画の名前は、顔画像・声・台詞のハッシュ。どれかを変えると、古い動画は使われない。
- 生徒への返事・クイズの講評は、その場で作る文章なので、動画にならない（ブラウザの音声）。

## 制約と注意

- **動画が無音で再生される可能性がある（コードを読んだだけで、実機では未確認）。** 画面は動画を `muted` で再生し、動画のある台詞では音声合成を呼ばない。使う前に、実機で声が出るか確かめる。
- **声のクローン（GPT-SoVITS）は使えない。** この PC では、Windows のアプリケーション制御ポリシー（スマート アプリ コントロール）が、
  GPT-SoVITS の torch の DLL をブロックする（WinError 4551）。OS の設定は変えていない。代わりに、Windows の音声合成（SAPI）を使う。
- **声は女性（Haruka）だけ。** 日本語の男性の声が、この PC に入っていない。サンプルは男性の顔なので、顔と声の性別が合わない。
  合わせるなら、顔画像を女性のキャラクターにするか（`LIPSYNC_FACE_PATH`）、男性の日本語の声を入れて `LIPSYNC_VOICE` に名前を書く。
- 顔画像は、LivePortrait に同梱のサンプル（`s10.jpg`。3D アニメ調の男性）。出どころ・利用条件は未確認なので、動画の審査に出す前に、
  使ってよい画像（自作・ライセンスが明確なもの）に差し替える。**実在の人物の写真は使わない。**
  lipsink_talk の `data/faces/` にある 2 枚は、実在の人物の写真に見えるので、組み込まなかった。
- 顔は動かさず、口だけを合わせる（顔を動かす設定は、さらに時間がかかる）。
