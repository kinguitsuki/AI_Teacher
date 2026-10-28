# フロントエンド（静的ファイルを nginx で配信し、/api はバックエンドへ中継する）。
#   docker build -t ai-teacher-frontend .
#
# 開発機に TLS を検査するソフト（ウイルス対策など）がある場合は、そのルート証明書を「ビルド時だけ」信頼させる:
#   docker build --secret id=extra_ca,src=root.pem -t ai-teacher-frontend .
# 証明書はビルド用ステージにしか入らず、最終イメージには含まれない。TLS の検証を無効にする方法は使わないこと。
FROM node:24.22.1-slim AS build
WORKDIR /app
# .npmrc も必ずコピーする（ignore-scripts / min-release-age / save-exact が効く）。npm ci は package-lock.json どおりにだけ入れる
COPY package.json package-lock.json .npmrc ./
RUN --mount=type=secret,id=extra_ca \
    set -e; \
    if [ -s /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; \
    npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
RUN npm run build

# 非 root で動く nginx。タグは公開から 14 日以上経過した版に固定している
FROM nginxinc/nginx-unprivileged:1.31.6-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
