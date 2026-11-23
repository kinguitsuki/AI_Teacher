/** 教科のアイコン。外部の画像や依存を使わず、線画の SVG を直接描く（色は文字色に従う）。 */
const PATHS: Record<string, React.ReactNode> = {
  // 開いた本
  国語: (
    <>
      <path d="M12 6c-2-1.5-5-2-8-2v14c3 0 6 .5 8 2 2-1.5 5-2 8-2V4c-3 0-6 .5-8 2z" />
      <path d="M12 6v14" />
    </>
  ),
  // 足す・ひく・等しい
  数学: (
    <>
      <path d="M6 4v8M2 8h8" />
      <path d="M14 8h8" />
      <path d="M3 17h7M3 21h7" />
      <path d="M15 16l6 6M21 16l-6 6" />
    </>
  ),
  // フラスコ
  理科: (
    <>
      <path d="M9 3h6" />
      <path d="M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3" />
      <path d="M7.5 15h9" />
    </>
  ),
  // 地球
  社会: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3c3.5 3.5 3.5 14.5 0 18-3.5-3.5-3.5-14.5 0-18z" />
    </>
  ),
  // 学位帽: 大学で読む論文を読み解く授業
  大学体験: (
    <>
      <path d="M2 9l10-5 10 5-10 5z" />
      <path d="M6 11.5V16c0 1.5 2.7 3 6 3s6-1.5 6-3v-4.5" />
      <path d="M22 9v6" />
    </>
  ),
  // 書類（上向きの矢印つき）: 授業シナリオのファイル
  オリジナル: (
    <>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5" />
      <path d="M12 18v-6M9.5 14.5 12 12l2.5 2.5" />
    </>
  ),
  // つながったノード: 外部の学習サービスとの連携（MCP）
  'MCP連携': (
    <>
      <circle cx="12" cy="12" r="2.5" />
      <circle cx="5" cy="6" r="2" />
      <circle cx="19" cy="6" r="2" />
      <circle cx="12" cy="20" r="2" />
      <path d="M10 10.5 6.5 7.5M14 10.5l3.5-3M12 14.5V18" />
    </>
  ),
  // 吹き出しと A
  英語: (
    <>
      <path d="M4 5h16v11H10l-4 4v-4H4z" />
      <path d="M9 13l3-6 3 6M10 11.5h4" />
    </>
  ),
}

export function SubjectIcon({ subject }: { subject: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {PATHS[subject] ?? <circle cx="12" cy="12" r="9" />}
    </svg>
  )
}
