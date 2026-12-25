# 本番（Cloud Run 想定）用のイメージ。
#   docker build -t ai-teacher-backend .
#
# 開発機に TLS を検査するソフト（ウイルス対策など）がある場合は、そのルート証明書を「ビルド時だけ」信頼させる:
#   docker build --secret id=extra_ca,src=root.pem -t ai-teacher-backend .
# 証明書はビルド用ステージにしか入らず、最終イメージには含まれない。TLS の検証を無効にする方法は使わないこと。
FROM python:3.14.9-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
# --frozen: uv.lock（ハッシュ付き）どおりにだけ入れる。--no-dev: pytest をイメージに含めない（ADK CVE-2026-79696 対策）
RUN --mount=type=secret,id=extra_ca \
    set -e; \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra_ca.crt && update-ca-certificates; \
    fi; \
    uv sync --frozen --no-dev --no-install-project --system-certs
COPY app ./app

FROM python:3.14.9-slim
WORKDIR /app
# 非 root で動かす。書き込みを許すのは、キャッシュ（.cache）と、授業の保管庫（LIBRARY_DIR の既定の library）だけ
RUN useradd --system --uid 10001 app && mkdir -p /app/.cache /app/library
COPY --from=build /app /app
RUN chown app /app/.cache /app/library
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
# `adk web` は起動しない。Cloud Run は PORT を渡す
# --no-proxy-headers: 転送ヘッダーを信じるかどうかは、アプリの TRUSTED_PROXIES だけで決める（uvicorn 側では書き換えない）
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-proxy-headers"]
