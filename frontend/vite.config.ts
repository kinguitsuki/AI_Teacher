import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  server: {
    // dev サーバーをネットワークへ公開しない（Vite の dev server 系の脆弱性が 2026 年に多発している）。
    // スマホ実機で確認したいときは、公開せずにビルドして preview か、一時的なトンネルを使う。
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  build: { sourcemap: false },
  test: { environment: 'node', include: ['src/**/*.test.{ts,tsx}'] /* 画面のテスト（.tsx）は、ファイルの先頭で jsdom を指定する */ },
})
