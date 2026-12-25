🌐 [English](en/security-baseline.md) | **日本語**

# セキュリティ基準（依存関係・脆弱性調査）

調査日: 2026-10-28
対象構成: フロント Vite + React（SPA） / バック Python + FastAPI + Google ADK / HeyGen LiveAvatar / Gemini API（Gemini・Veo）

依存を追加・更新するときは、この基準を満たしているか確認すること。

---

## 1. 採用バージョン（下限）

| 区分 | パッケージ | 最低バージョン | 調査時の最新 | 根拠 |
|---|---|---|---|---|
| 実行環境 | Python | **3.14.9**（または 3.13.17 / 3.15.1） | 3.15.1 | CVE-2026-19445、eMudhra 対応の pip 同梱 |
| 実行環境 | Node.js | **24.22.1**（または 22.23.4 / 26.12.1） | — | 2026年10月のセキュリティリリース（Brotli RCE CVE-2026-111497 ほか10件） |
| Python | pip | **26.2.2** | 26.2.2 | eMudhra 中間CA鍵の漏えい |
| Python | certifi | **2026.10.19** | 2026.10.23 | 同上 |
| Python | uv | **0.13.5** | — | 同上（0.13.4 で対応、0.13.5 で中間鍵を含むチェーンを拒否） |
| Python | google-adk | **2.7.0**（2.6.1〜2.6.3 は未修正の可能性あり） | 2.13.0 | CVE-2026-79696（CVSS 10, `adk web` で認証なしRCE）、CVE-2026-4810 |
| Python | starlette | **1.3.1** | 1.10.0 | CVE-2026-48710 BadHost、CVE-2026-54283、CVE-2026-48818（Windows UNC SSRF）、CVE-2026-48817 |
| Python | python-multipart | **0.0.31** | — | CVE-2026-53539 ほか（DoS・パラメータ密輸） |
| Python | fastapi | starlette 1.3.1 以上を許容する版 | 0.162.0 | 本体の既知アドバイザリはなし |
| Python | google-genai / pydantic / uvicorn | 最新を固定 | 2.33.0 / 2.14.1 / 0.54.0 | 既知アドバイザリなし |
| npm | vite | **8.3.7** | 8.3.8 | GHSA-p4f5-76q4-ffq7（CVE-2026-140097。CRITICAL。8.3.0〜8.3.6 が対象。2026-12-25 に下限を引き上げ）、CVE-2026-112942〜112947（10月）、CVE-2026-53571、CVE-2026-39363/39364/39365 |
| npm | react / react-dom | 19.3.x | 19.3.1 | RSC系の脆弱性は SPA 構成では対象外（下記） |
| npm | rollup（vite 経由） | **4.59.0** | — | CVE-2026-27606（任意ファイル書き込み） |
| npm | esbuild（vite 経由） | **0.28.1** | — | Windows 上の dev server で任意ファイル読み取り |
| npm | @heygen/liveavatar-web-sdk | 最新を固定 | 0.0.19 | 既知アドバイザリなし。ただし 1.0 未満で API 変更リスクあり |
| npm | livekit-client | 最新を固定 | 2.23.0 | 既知アドバイザリなし |

> `@heygen/streaming-avatar` は**非推奨（deprecated）**。`@heygen/liveavatar-web-sdk` を使うこと。

---

## 2. 脆弱性ごとの要点と、この構成での対策

### 2.1 eMudhra（emSign）中間CA鍵の漏えい【開発環境に影響あり・最優先】
- eMudhra の中間CA証明書8件で、公開証明書から秘密鍵を復元できることが判明（2026-10-20〜21公表）。偽のHTTPS証明書を作れる。
- **pip は OS とは別に独自の証明書バンドルを持つ**ため、Windows Update では直らない。venv ごと、コンテナイメージごとに更新が必要。
- Python の ssl モジュールでの拒否リスト対応（CVE-2026-115557）は main ブランチにマージ済み。各系列のリリースへの反映は公式情報で要確認。
- 対策: Python・pip・certifi・uv を上記の最低版以上にする。venv は新しい Python で作り直す。証明書エラーが出ても**検証を無効化しない**。

### 2.2 Google ADK — CVE-2026-79696（CVSS 10）
- `adk web` が稼働し、かつ pytest が入っているホストで、認証なしにコード実行ができる。原因は YAML のエージェント設定のコード参照を拒否リストで防いでいたこと。
- 2.7.0 で標準ライブラリ全体をブロックする方式に変更。ただしサードパーティパッケージは依然として読み込まれる（メンテナーも「攻撃面を狭めるだけ」と明言）。
- 対策:
  - `adk web` は**ローカル開発専用**。`127.0.0.1` 以外で公開しない。本番（Cloud Run）では起動しない。
  - 本番イメージに pytest などのテスト依存を入れない。
  - **ユーザーや外部から受け取った YAML や設定をエージェント定義として読み込まない**。エージェントはコードで定義する。

### 2.3 Starlette / FastAPI — BadHost（CVE-2026-48710）ほか
- `Host` ヘッダーから `request.url` を組み立てるため、パスベースで認可する自作ミドルウェアを回避できる。
- 対策:
  - 認可は**ミドルウェアのパス判定ではなく `Depends()` / `Security()` で行う**。
  - どうしてもミドルウェアでパスを見る場合は `request.url.path` ではなく `scope["path"]` を使う。
  - Cloud Run の前段で Host を正規化する（独自ドメインの場合はロードバランサー側で許可ホストを制限する）。
- Windows 上で `StaticFiles` を使うと UNC パス経由の SSRF / NTLM 窃取（CVE-2026-48818）がある。フロントの配信は FastAPI の StaticFiles ではなく静的ホスティングで行う。

### 2.4 Vite — dev server 系の脆弱性が多発【Windows 開発機に直接関係】
- 2026年だけで `server.fs.deny` 回避、WebSocket 経由の任意ファイル読み取り、`launch-editor` のコマンド実行（Windows）などが繰り返し出ている。
- CVE-2026-39364 は、公開された dev server から `.env` を盗む**大規模スキャンが観測**されている（F5 Labs ほか）。
- **Windows 固有**のもの（CVE-2026-53571、CVE-2026-112942/112943、CVE-2026-53632）が多く、本プロジェクトの開発環境に該当する。
- 対策:
  - vite 8.3.7 以上（採用は 8.3.8）。以前の下限 8.3.3 と採用版 8.3.4 は、GHSA-p4f5-76q4-ffq7（ネットワークに公開した dev server でのリモートコード実行。8.3.0〜8.3.6 が対象）に該当するため、引き上げた。
  - **`--host` や `server.host` で dev server をネットワークに公開しない**（同じ Wi-Fi のスマホで確認したい場合も、ビルドして `vite preview` か、トンネルを一時的に使う）。
  - 本番は `vite build` の静的成果物のみを配信する。dev server を本番に使わない。
  - `.env` にはフロント用の公開可能な値（`VITE_` 接頭辞）だけを置く。**APIキーはフロントのリポジトリディレクトリに置かない**。

### 2.5 Next.js / React Server Components（参考：不採用の根拠）
- 2026-10-14 の公表: SVG 画像最適化の RCE（CVE-2026-96889, 9.5）、`use cache` の RCE（9.5）、Server Actions の DoS（8.2）。修正版は 16.4.1 / 15.5.28。
- React 側でも RSC 関連（`react-server-dom-*`）の脆弱性が続いている（CVE-2025-55182 RCE 10.0、CVE-2026-23864、CVE-2026-23870 DoS）。
- 本構成は SPA のため対象外。**`react-server-dom-*` をインストールしない**ことを CI で確認する。

### 2.6 Node.js 2026年10月セキュリティリリース
- 10件修正（High 4件）。最重要は Brotli デコーダーの境界外書き込み（CVE-2026-111497）。
- Node.js 20 以前は EOL で修正なし。ローカルは v24.22.1 で修正済み。
- フロントのビルドにしか Node を使わない構成なので、本番の攻撃面にはならない。

### 2.7 npm / PyPI のサプライチェーン攻撃
- 2026年は Shai-Hulud 系のワームが繰り返し発生（5月、6月 Miasma、8月 ChainDrop で keyv 系 400+ パッケージ）。メンテナーの認証情報を盗み、自己増殖する。
- 6月の攻撃は preinstall/postinstall ではなく `binding.gyp` 経由でインストール時にコードを実行した。
- 対策:
  - lockfile（`package-lock.json` / `uv.lock`）を必ずコミットし、CI では `npm ci` / `uv sync --frozen` を使う。
  - 依存の追加は最小限にする。追加時は公開直後（数日以内）のバージョンを避ける。
  - 依存の更新は一括ではなく、差分を確認しながら行う。
  - `npm audit` と `pip-audit` を CI で実行する。

---

## 3. APIキーとアプリ設計のルール

| 対象 | ルール |
|---|---|
| Gemini API キー（Gemini / Veo） | **バックエンドのみ**で保持する。フロントから Gemini API を直接呼ばない。Cloud Run では Secret Manager を使う |
| HeyGen API キー | バックエンドのみ。フロントにはバックエンドが発行した**短命のセッショントークン**だけを渡す |
| プロンプトインジェクション | 生徒の入力（テキスト・音声）はそのまま Veo や外部ツールに渡さない。Gemini で教育目的の範囲か判定してから使う |
| 生成コスト | Veo / HeyGen は従量課金。レート制限と1セッションあたりの生成上限を設ける（DoS が金銭被害に直結する） |
| 生成コンテンツ | 実在人物の映像化は避ける。歴史の場面は群衆・街並み・再現イメージとして生成する |

---

## 4. ローカル開発環境の現状（2026-10-28 対応済み）

| 項目 | 現状 | 判定 | 備考 |
|---|---|---|---|
| Node.js | v24.22.1 | OK | — |
| npm | 11.19.1 | OK | — |
| Python | **3.14.9**（python.org 公式インストーラー） | OK | SHA-256 と PSF の Authenticode 署名を検証済み。`py -3.14` で起動。OpenSSL 3.5.9 |
| pip（3.14） | 26.2.2（内蔵 certifi 2026.10.19） | OK | — |
| uv | **0.13.5**（`%USERPROFILE%\.local\bin`） | OK | GitHub リリースの SHA-256 を検証済み。0.13.6 は公開直後（10/27）のため見送り |
| npm | **12.2.1**（旧 11.19.1） | OK | 10/15 公開。Node 24.22.1 の要件を満たす |
| Git | 2.55.0 | 見送り | 最新 2.56.0 は 10/26 公開で、公開直後のため様子を見る |
| Python 3.11.9（python.org 版） | **アンインストール済み** | OK | パッケージ一覧は `%USERPROFILE%\python311-backup\` に退避（global 88件、Educational_Bot 134件、tf-cifar10-practice 54件） |
| Python 3.11.9（Microsoft Store 版） | **アンインストール済み** | OK | 先に `ClinicBI_suzuki_res` / `ClinicBI_ver2` / `LLM_Practice` の venv を 3.14.9 で作り直し、テストとインポートで動作確認済み |
| 3.11 を参照して壊れていた venv | `Educational_Bot` / `Kaggle\CASNU2026-Molecule\test01` / `tf-cifar10-practice` | 削除済み | 使うときに作り直す（パッケージ一覧は `%USERPROFILE%\python311-backup\` に退避済み） |

**注意: uv が配布する Python は使えない。** uv の `uv python install` で入る python-build-standalone は署名がないため、Windows 11 のスマート アプリ コントロールでブロックされる（os error 4551）。そのためプロジェクトの uv 設定では `python-downloads = "never"` とし、python.org 版の 3.14 を使う。

---

## 5. 雛形で実際に採用した版と、強制の仕組み（2026-10-28）

### 5.1 ロックされた主な版

| 区分 | パッケージ | 版 | 備考 |
|---|---|---|---|
| Python | google-adk | 2.12.0 | CVE-2026-79696 修正済み。`SequentialAgent` は非推奨のため `Workflow` を使用 |
| Python | google-genai | 2.30.1 | `client.interactions`（Omni 動画生成）あり |
| Python | fastapi / starlette | 0.141.1 / 1.8.0 | ADK の依存範囲（opentelemetry）と衝突するため fastapi は直接固定せず、`uv.lock` で固定 |
| Python | python-multipart / certifi | 0.0.32 / 2026.10.23 | 基準を満たす |
| Python | **authlib** | **1.9.1** | ADK の間接依存。1.8.0 には **Critical 1 件・High 2 件**（JWS/JWT の署名検証回避）。修正版が 10/14 公開で日付制限に阻まれていたため、例外として上げた |
| npm | vite / react / typescript / vitest | 8.3.8 / 19.3.0 / 7.0.2 / 5.0.4 | `npm audit` 0 件（2026-10-28、vite 8.3.4 の時点）。vite は 2026-12-25 に 8.3.8（2026-11-11 公開）へ更新し、OSV の照合で既知の脆弱性なし |
| npm | @heygen/liveavatar-web-sdk | **0.0.19（完全固定）** | 範囲指定すると、2025-10 の空パッケージ `1.0.x` を拾う（依存なし・公開者記録なし）。実際の SDK は `0.0.x` |

### 5.2 機械的な強制

- `backend/pyproject.toml`: `exclude-newer = "2026-10-14T00:00:00Z"`（公開から 14 日未満の版を解決しない）。
  例外は `exclude-newer-package` で明示（certifi・authlib。どちらもセキュリティ修正のため）。
- `backend/pyproject.toml`: `constraint-dependencies` で starlette / python-multipart / certifi / authlib の最低版を間接依存にも強制。
- `backend/uv.lock`・`frontend/package-lock.json`: ハッシュ付きで固定。Docker では `uv sync --frozen --no-dev`。
- `frontend/.npmrc`: `save-exact`・`ignore-scripts`（インストール時スクリプトを実行しない）・`min-release-age=14`・`engine-strict`。

### 5.3 OSV による全依存の照合（PyPI 54 件 + npm 104 件）

- 結果: 既知の脆弱性は **1 件のみ**（上記の authlib 修正後）。`npm audit` は 0 件。
- **受け入れたリスク**: `opentelemetry-api 1.42.1` の MODERATE（GHSA-xcq7-p3pf-p88h、`tracestate` の無制限パース）。
  - ADK 2.12.0 / 2.13.0 とも上限が 1.42.1 / 1.44 で、修正版 1.45.1 へ上げられない。
  - このアプリでは到達しない: ADK にも自作コードにも、受信ヘッダーから trace context を取り出す処理（`extract` / propagator）がなく、
    HTTP を計装するパッケージ（`opentelemetry-instrumentation-*`）も入っていない。
  - 再確認のタイミング: ADK を更新するとき。OpenTelemetry の HTTP 計装を有効にする場合は、先に修正版へ上げること。

### 5.4 この開発機の注意: TLS 検査

- この PC では **Norton の「Web/Mail Shield」が HTTPS 通信を復号して検査している**（発行元 `Norton Web/Mail Shield Root`、
  Windows のユーザー／マシン両方のストアに登録済み）。PyPI・npm・GitHub への通信も、この証明書で見える。
- 影響: ホストの pip / npm / uv は Windows のストアを信頼するため動くが、コンテナは信頼しないため `UnknownIssuer` で失敗する。
- 対処: 証明書の検証は**無効にしない**。Docker ビルドでは `--secret id=extra_ca,src=<ルート証明書>` でビルド時だけ信頼させる
  （最終イメージには含まれないことを確認済み）。
- 注意: ロックファイルのハッシュは、初回の解決時にこの経路で取得した。以降の `npm ci` / `uv sync --frozen` はハッシュで改ざんを検出できる。

## 6. 出典
- Next.js: 技術メディア「Into the Program」2026-10-17 の記事（元は Next.js 公式アドバイザリと 16.4.1 リリースノート）
- Vite: GitHub Advisory Database <https://github.com/advisories?query=ecosystem%3Anpm+vite>、<https://github.com/advisories/GHSA-v2wj-q39q-566r>、<https://advisories.gitlab.com/npm/vite/CVE-2026-53571/>、<https://www.f5.com/labs/articles/cloud-takeover-mass-scanning-for-exposed-vite-endpoints-cve-2026-39364>
- Python: <https://www.python.org/downloads/release/python-3148/>、<https://rocket-boys.co.jp/security-measures-lab/python_emsign_emudhra_emergency_releases_cve_2026_115557_20261025/>
- eMudhra: <https://gihyo.jp/article/2026/10/emudhra-ca-key-compromise-dev-tools-fixes>
- Google ADK: <https://forsmile.jp/en/articles/google-adk-python-cve-2026-79696-code-injection-20260909>、<https://advisories.gitlab.com/pypi/google-adk/CVE-2026-4810/>
- Starlette: <https://badhost.org/>、GitHub Advisory Database（starlette / python-multipart）
- React: <https://www.netlify.com/changelog/2026-05-08-react-nextjs-security-vulnerabilities/>、<https://vercel.com/changelog/summary-of-cve-2026-23864>
- Node.js: <https://nodejs.org/en/blog/vulnerability/october-2026-security-releases>
- npm サプライチェーン: <https://www.elastic.co/security-labs/shai-hulud-chaindrop-npm-supply-chain>、<https://snyk.io/blog/node-gyp-supply-chain-compromise-self-propagating-npm-worm-binding-gyp/>
- 最新版: PyPI / npm レジストリ（2026-10-28 取得）

## 7. アップロード（授業シナリオ）の設計判断（2026-10-29）

「オリジナルの授業」で、学校・教育機関の授業シナリオ（PDF・テキスト）を受け付けるにあたり、調べて決めたこと。

### PDF 解析ライブラリは入れない
- 候補の **pypdf** は、OSV で、細工された PDF による「長時間の処理」「メモリ枯渇」「無限ループ」の脆弱性が、
  2026 年に入ってほぼ毎月公開されている（MODERATE が大半。HIGH も 6.14.1 / 6.18.0 / 6.21.2 で修正）。
- 最新の HIGH（GHSA-6c7f-9265-g8fw、長時間処理）の修正は **6.21.2（2026-10-21 公開）**。本プロジェクトの
  「公開から 14 日以上」の基準を満たす版には、この HIGH が残る。基準を破って最新版を入れても、同じ種類の脆弱性が
  次々に出る見込みが高い。
- アップロードを受ける入口で、信頼できない PDF を解析すること自体が DoS の面になる。
- → **サーバーでは PDF を解析しない。** 先頭の数バイトと大きさだけを確かめ、Gemini のネイティブの PDF 読み取りへ添付で渡す
  （依存が増えず、「Google AI を中心に使う」方針にも合う）。Markdown（.md）は自前で読む。
- 受け付けるのは **PDF と .md だけ**（2026-10-29 に、画像・.txt をやめて絞った）。入口が減り、画像を扱う面（形式ごとの見分け・Gemini への添付）も減る。紙の指導案・答案は PDF にして渡す。拡張子と中身が食い違うもの（`.md` で中身が PDF など）は断る。

### 受け取りの守り
- 種類は中身で判定する（ファイル名・Content-Type は信用しない）。上限は 5MB / 2 万字。
- multipart の解析（一時ファイルへの書き出し）はルートの処理より先に進むため、`BodyLimitMiddleware`（すべてのルートが対象）で、
  宣言された大きさ（Content-Length）と、実際に受け取った大きさの両方を見て、途中で打ち切る。
  上限は、アップロードのルートが 5MB + multipart の枠、それ以外のルート（JSON）が 512KB。nginx は 6MB。
- シナリオは「データ」。`<scenario>` で囲み、安全のルール・出力形式を変えられないと明示する。出力は従来どおり検証する。
- 保存しない。授業を作り終えたら、メモリと ADK のセッションから捨てる（`forget=True`）。
- 公開デモでは、アクセスコード（`DEMO_ACCESS_CODE`）を必ず設定する（アップロードは、Gemini の費用に直結する）。
  本物のモードで `ALLOWED_HOSTS` に localhost 以外があるときは、未設定だと起動しない（例外は `ALLOW_OPEN_ACCESS=true`）。
- アクセスコード・管理トークンの間違いは、接続元ごとに 1 分 10 回まで（`ACCESS_CODE_FAILURES_PER_MINUTE`）。達すると、正しい値でも 429 を返す。

### 未対応（作る場合の課題）
- 学校・機関ごとのアカウント、シナリオの保管・共有・バージョン管理。
- PDF に含まれる個人情報の扱い（利用者への注意書きは画面に出している）。

## 8. MCP 連携の設計判断（2026-10-29）

「MCP連携」で、外部の学習サービス（MCP サーバー）の教材を授業の材料にするにあたり、調べて決めたこと。

### SDK（`mcp`）
- 採用: **`mcp==2.3.0`**（2026-10-02 公開。推移的依存の最新は `truststore` 0.10.5 = 2026-10-12 で、いずれも公開から 14 日以上）。
- 2026-10 に、Python SDK の脆弱性が複数公開された（修正版は 1.30.0 / **2.2.0**）。本件に直接関わるのは次の 2 つ:
  - **CVE-2026-116685**: HTTP クライアントが別オリジンへのリダイレクトを追い、**認証ヘッダーや本文が漏れる**。本機能は Bearer を送るので重要。2.2.0 で、同じオリジン内だけ追うようになった。
  - **CVE-2026-116686**: クライアントが、サーバーが指定した `$ref` の URL を取りに行く（SSRF）。2.2.0 で修正。
  - ほか: サーバー側のトークンの audience 検証（116684）、セッションが期限切れにならない（59951）。本アプリは MCP の**クライアント**としてだけ使う（デモのサーバーはプロセス内）。
- → **2.2.0 未満は使わない。** 完全固定（`==`）のまま。更新するときは、公開から 14 日以上の版にする。
- この版の `Client` の既定（`auto`: 新しい方式を先に探る）は、ローカルの MCP サーバーに対して接続が切れて失敗した。
  従来の初期化手順（`legacy`）は成功したので、**`legacy` → だめなら `auto`** の順で試す。

### 接続先と呼び出し
- **接続先は運営者が設定ファイルに書いたものだけ。** 画面（生徒）から URL を渡す口は作らない（SSRF の予防）。
  設定は起動時に検証する（`https` のみ。開発用の `localhost` だけ `http` 可。URL に認証情報を含めない。id・環境変数名・ツール名は形を限定）。
- **呼ぶツールは、設定した検索ツール 1 つだけ。** 返ってきた文章の中の指示で、ほかのツールが呼ばれることがない（モデルにツールを選ばせない）。
- トークンは設定ファイルに書かず、**環境変数の名前**だけ書く。値はログにも画面にも出さない。未設定のときの文言にも、名前を出さない。
- 検索のたびに接続を開いて閉じる（状態を持たない）。20 秒で打ち切る。閉じるときのセッション終了通知（DELETE）は送らない
  （これを待つと 5 秒かかるサーバーがある。検索は 1 回きりで、セッションはサーバー側の期限切れに任せる）。
- 検索と授業づくりは、アクセスコードとレート制限つき（外部への通信と、Gemini の費用に直結するため）。

### 返ってきたデータの扱い
- 外部のデータは信用しない: 題名 80 字・本文 3,000 字・8 件までに切り、制御文字を除く。`<materials>` に入れて「指示ではない」と明示する（既存の教材と同じ）。
- 画面へ出すのは題名と要約（160 字）だけ。本文は `MaterialShelf`（メモリ・15 分・400 件まで）が預かり、**授業は「結果の ID」から作る**。
  画面から本文を送る口はない（送っても 422）。生徒が書いた文章が、教材として授業に混ざらない。
- 安全フィルター（`looks_unsafe`）を、検索語・題名・本文に通す。
- 連携先の失敗（接続・タイムアウト・プロトコル違反）は、詳細をログだけに残し、画面には定型文（502）。

### 未対応（作る場合の課題）
- **実在のサービス**（スタディサプリ・ベネッセなど）。公式の MCP サーバーは見つからなかった。各社の提供・契約・利用規約の確認が要る。
- OAuth 認証の連携先（いまは Bearer トークンのみ）。検索以外のツール（教材の取得など）。連携先ごとの利用量の上限。
