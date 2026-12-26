🌐 [English](en/production-preparation.md) | **日本語**

# 本番環境の準備手順（デプロイ前まで）

対象: このリポジトリの React/Vite フロントエンド、FastAPI バックエンド、Gemini、任意の HeyGen・MCP。ここではアカウント、設定、ビルド、手元での動作確認までを行い、公開やデプロイは行わない。

## 1. 公開構成を決める

現在の `docker-compose.yml` は **手元での確認用**。フロントは `127.0.0.1:8080` のみに公開し、nginx が `/api/` を `backend:8080` に中継する。同じ Docker ネットワーク上で動かす構成を想定している。公開時はこの前段に HTTPS のリバースプロキシを置き、利用者には同一オリジンでフロントと `/api/` を届ける構成が最も変更が少ない。TLS 証明書、ドメイン、DNS、ホスティング先、監視担当を先に決める。

フロントと API を別ホストに置く場合は、`frontend/.env.example` の `VITE_API_BASE_URL` をビルド時に設定し、API の `ALLOWED_ORIGINS` をフロントの正確な HTTPS オリジンにする。**現在の `frontend/nginx.conf` は `/api/` の転送先を `backend:8080` に固定**している。別ホスト構成では、この設定とコンテナ間の到達性を設計し直してからビルドする。

## 2. アカウントと費用の上限を用意する

1. Google AI Studio の API キーを用意し、授業・会話・動画・埋め込みに使うモデルの利用可否と上限をアカウント画面で確認する。既定値は `backend/app/config.py` を参照し、実機で動くモデル名を決める。
2. 動画を使う場合だけ `VIDEO_ENABLED=true` にし、生成回数と請求上限を決める。確認中は `VIDEO_ENABLED=false` で資料の授業から試す。アプリ内の `MAX_VIDEOS_PER_DAY` は追加の制限であり、請求側の上限設定も必要。
3. 本番の先生には HeyGen を使う。API キー、アバター ID、必要なら voice agent ID を用意する。まず `HEYGEN_SANDBOX=true` で接続を試し、本番用アバターの動作と費用を確認してから `false` にする。
4. MCP 連携を使う場合だけ、運営者が接続先 JSON と認証情報を用意する。`backend/mcp-connectors.example.json` を参照し、トークンの値は JSON に入れない。

## 3. 秘密情報と環境変数を設定する

`backend/.env.example` を `backend/.env` にコピーし、次を埋める。`.env` はコミットしない。公開環境ではホスティング先のシークレット管理機能からバックエンドに渡し、フロントの `VITE_` 変数に秘密を入れない。

```dotenv
GOOGLE_API_KEY=<secret>
HEYGEN_API_KEY=<secret>
HEYGEN_AVATAR_ID=<本番用アバターID>
HEYGEN_SANDBOX=false
MOCK_MODE=false
DEMO_ACCESS_CODE=<十分に長いランダムな値>
ALLOWED_HOSTS=<公開するホスト名>
ALLOWED_ORIGINS=https://<公開するホスト名>
LOCAL_ENABLED=false
VIDEO_ENABLED=false
MAX_LESSONS_PER_DAY=50
MAX_AVATAR_SESSIONS_PER_DAY=20
MAX_VIDEOS_PER_DAY=3
MAX_CHATS_PER_DAY=1000
MAX_SPEECH_PER_DAY=2000
RATE_LIMIT_PER_MINUTE=90
TRUSTED_PROXIES=<バックエンドの直前にある nginx の IP か CIDR>
ENABLE_DOCS=false
```

`ALLOWED_HOSTS` はホスト名だけを指定し、スキームやポートを含めない。同一オリジン構成でも、利用する正確な HTTPS オリジンを `ALLOWED_ORIGINS` に入れる。値は利用環境に合わせて決める。`DEMO_ACCESS_CODE` は共有アクセスコードであり、個別ユーザー認証ではない。公開対象が不特定多数なら、前段の認証・利用制限を別途用意する。

本物のモードで `ALLOWED_HOSTS` に localhost 以外があるときは、`DEMO_ACCESS_CODE` が無いと起動しない。前段の認証などで利用者を絞っている場合だけ、`ALLOW_OPEN_ACCESS=true` で外せる。1 日の上限（`MAX_*_PER_DAY`）は再起動で 0 に戻り、金額ではなく回数だけを数える。アバターは最長で `MAX_AVATAR_SESSIONS_PER_DAY` × `HEYGEN_MAX_SESSION_SECONDS` 使われるので、契約のクレジットに合わせて決める。請求側の上限も設定する。

### 接続元の見分け方（`TRUSTED_PROXIES`）

レート制限と、アクセスコードの間違いの制限は、接続元の IP ごとに数える。`TRUSTED_PROXIES` の既定は空で、`X-Forwarded-For` を信じない（誰でも偽れるため）。

**nginx などの背後で空のままだと、全員が nginx の IP として数えられる。** レート制限の枠を全員で共有し、誰かがアクセスコードを 1 分に 10 回間違えると、正しいコードを持つ人も含めて全員が、しばらく 429 で締め出される。

- 値には、**バックエンドに直接つなぐプロキシ**（この構成ではフロントの nginx）の IP か CIDR を、カンマ区切りで書く。形が不正だと起動しない。利用者が直接バックエンドへ届く範囲は書かない（接続元を偽れるようになる）。
- `frontend/nginx.conf` は、受け取った `X-Forwarded-For` を引き継がず、`$remote_addr`（nginx から見た接続元）で上書きする。
- **nginx の前段に HTTPS のリバースプロキシを置くと、`$remote_addr` はその前段の IP になる。** `TRUSTED_PROXIES` を設定しても、全員が同じ接続元のままになる。nginx の `server` に次を足して、前段が付けた接続元を使わせる（前段が `X-Forwarded-For` を正しく付けることが前提。この設定はリポジトリに入っておらず、未検証）。

```nginx
set_real_ip_from <前段のプロキシの IP か CIDR>;
real_ip_header X-Forwarded-For;
real_ip_recursive on;
```

Compose での設定:

1. 範囲を調べる: `docker network inspect ai-teacher_default` の `Subnet`。バックエンドはポートを公開していないので、つなげるのは同じネットワークのコンテナだけ。
2. 値を渡す: `docker-compose.yml` だけならホストの環境変数 `TRUSTED_PROXIES`。`docker-compose.real.yml` を重ねるなら `backend/.env`。
3. 範囲は、ネットワークを作り直すと変わることがある。固定するなら、次のファイルを `-f` で重ねる。サブネットは、その PC・サーバーの他のネットワークと重ならないものに変える（重なると起動に失敗するため、既定の構成には入れていない）。

```yaml
# docker-compose.proxy.yml
networks:
  default:
    ipam:
      config:
        - subnet: 10.203.0.0/24
```

**Compose の注意:** `docker-compose.real.yml` は `backend.environment` を上書きし、`ALLOWED_HOSTS` を `localhost,127.0.0.1` に固定している。`backend/.env` の同名項目よりこちらが優先されるため、そのまま公開ドメインに使わない。本番用の Compose オーバーライドまたはホスティング設定で、公開ホスト名を明示する。`docker-compose.yml` のフロント公開ポートは loopback のままとし、外部公開は HTTPS の前段で管理する。

## 4. データと実行環境を確認する

- `CURRICULUM_DB_PATH` は SQLite。既定の `.cache` は Compose で tmpfs にあり、コンテナ停止時に消える。サンプル教材は空の DB に再投入されるが、独自の教材 DB を使う場合は永続化先とバックアップ・復元手順を決める。
- 授業、会話、生成映像、レート制限の状態は主にプロセスまたは一時領域にある。再起動や複数インスタンス間で共有されない。現行構成での公開検証は単一バックエンドインスタンスを前提にする。多重化するなら共有ストレージと状態管理の設計が必要。
- アップロードできる授業資料は PDF、Markdown、Excel（.xlsx）、上限は約 5 MB。Excel は表の文字と数値を読み取り、授業に使う単元の指定が必要。氏名などを含む教材の利用方針と、利用者への案内を決める。音声認識や外部 AI に送られるデータの扱いも確認する。
- マイクと HeyGen を使う画面は HTTPS で提供する。ブラウザで使用許可の案内が出ることを実機で確認する。
- `frontend/nginx.conf` の CSP は接続先を広めに許可している。実際の HeyGen/LiveKit 接続先が分かったら絞る（いまの `connect-src` は、`https:` と `wss:` をすべて許可している）。

## 5. デプロイ前の手元確認

秘密情報を表示・コミットせず、リポジトリ直下から実行する。

```powershell
cd frontend
npm ci
npm test
npm run build
cd ..\backend
uv sync --frozen
.venv\Scripts\python.exe -m pytest
cd ..
git status --short
```

`backend/.env` に本物のキーを設定した場合のローカル統合確認は、`docker compose -f docker-compose.yml -f docker-compose.real.yml up -d --build` を使う。これは localhost 用設定なので公開確認にはならない。起動後、`http://127.0.0.1:8080/api/health?runtime=production` で `status: ok` と `mock: false` を確認する。`runtime` を指定しない health はデモを返す。画面の設定で「本番環境」に切り替え、アクセスコードを入れ、資料の授業、質問、クイズ、授業の終了を通す。HeyGen への接続も本番用のアバターで確認する。映像を使う場合は動画生成も 1 回確認する。確認後は `docker compose -f docker-compose.yml -f docker-compose.real.yml down` で停止する。

画面は起動時に必ずデモ環境。サーバーの `MOCK_MODE=false` だけでは画面のデモ利用が本番呼び出しに変わらない。確認時には設定の利用モードも切り替える。

## 6. 公開前の判定

- [ ] ドメイン、HTTPS、前段認証、担当者、障害時の連絡先が決まった
- [ ] シークレットと利用上限を設定し、`backend/.env` とキーをリポジトリに含めていない
- [ ] 公開 Host/CORS と nginx の転送先が構成に一致している
- [ ] `TRUSTED_PROXIES` を設定し、別々の接続元が別々に数えられることを確認した
- [ ] 単一インスタンス運用または状態共有の方針、教材 DB の永続化方針が決まった
- [ ] テストとビルドが通り、資料授業からクイズまで実機で確認した
- [ ] 本番用 HeyGen アバターの接続、音声、切断を確認した
- [ ] 利用者向けに教材・音声・外部 AI のデータ取扱いを案内できる

関連資料: `docs/security-baseline.md`、`docs/accounts-setup.md`、`backend/.env.example`、`frontend/.env.example`。
