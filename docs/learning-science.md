🌐 [English](en/learning-science.md) | **日本語**

# 学習科学の根拠 / Learning-science background

AI 先生の設計判断と、対応する研究です。**書誌は公開ページ(Crossref・PubMed・arXiv 等)で確認**しました。
Google Scholar は bot 検証で止まったため、迂回せず使っていません。
論文の**本文を全部読んだわけではありません**(要旨・二次情報の範囲)。確認の深さを右端の列に書きました。

Design decisions in this app and the research behind them. Bibliographic details were checked on public pages (Crossref, PubMed, arXiv);
Google Scholar blocked automated access (bot check) and was not circumvented. Most entries were verified at abstract / secondary-source level only.

| 機能 / Feature | 論文 / Paper | 書誌 / Citation | この設計との関係 / Relevance | 確認 / Verified |
|---|---|---|---|---|
| 考える力を奪わない先生(`think` / `direct` モード) | Bastani et al., *Generative AI without guardrails can harm learning: Evidence from high school mathematics* | PNAS 122(26), e2422633122 (2025). doi:10.1073/pnas.2422633122 | 約 1,000 人の高校生の実験。GPT-4 の素の利用は練習中の成績を上げたが、利用を外した試験では対照群より悪化(−17%)。ヒントを出す「ガードレール付き」の家庭教師は悪化を防いだ。→ 答えを直接渡すだけにしない設計の根拠 | 検索結果の要旨断片。PNAS 本体は 403 で未読 |
| 単元テスト・クイズ | Roediger & Karpicke, *Test-enhanced learning: Taking memory tests improves long-term retention* | Psychological Science 17(3), 249–255 (2006). doi:10.1111/j.1467-9280.2006.01693.x | テストは測るだけでなく、その後の保持を高める(テスト効果) | 要旨の一部 |
| 間違いノート → 補強 → 再テスト | Cepeda et al., *Distributed practice in verbal recall tasks: A review and quantitative synthesis* | Psychological Bulletin 132(3), 354–380 (2006). doi:10.1037/0033-2909.132.3.354 | 学習を間隔を空けて繰り返すほど保持に有利。間隔の最適値は「いつまで覚えていたいか」で変わる | 検索結果の要旨断片 |
| 学習法の選び方全般 | Dunlosky et al., *Improving Students' Learning With Effective Learning Techniques* | Psychological Science in the Public Interest 14(1), 4–58 (2013). doi:10.1177/1529100612453266 | 練習テスト・分散学習は高評価、再読・ハイライトは低評価 | Crossref の要旨 |
| AI 家庭教師の期待値 | VanLehn, *The Relative Effectiveness of Human Tutoring, Intelligent Tutoring Systems, and Other Tutoring Systems* | Educational Psychologist 46(4), 197–221 (2011). doi:10.1080/00461520.2011.611369 | 人間の家庭教師 d=0.79、知的チュータリングシステムは同程度(0.76。詳細表では step-based ITS の値)。「個別指導の効果」の現実的な見積り | 検索結果の要旨断片 |
| 個別指導の動機 | Bloom, *The 2 Sigma Problem* | Educational Researcher 13(6), 4–16 (1984). doi:10.3102/0013189X013006004 | 1 対 1 指導+完全習得学習が集団授業を平均 2 標準偏差上回る、という有名な報告。**VanLehn (2011) は効果をより小さく見積もる**ので、並べて読むこと | 二次情報(Bloom 本文は未確認) |
| 図と音声のスライド授業 | Mayer, *Multimedia Learning* (2nd ed.) | Cambridge University Press, 2009. ISBN 978-0-521-73535-3 | 資料(図)+説明の組み合わせの設計の背景として挙げる | **書誌のみ確認。「マルチメディア原則」の記述は未確認** |
| 予想 → 見せる → 確認の授業の流れ | Kapur, *Productive Failure* | Cognition and Instruction 26(3), 379–424 (2008). doi:10.1080/07370000802212669 | 先に自力で試す失敗が、のちの学習に効く、という主張。授業の「予想」ステップの背景 | 二次情報(要旨は逐語で未確認) |
| 1 画面の情報量を絞る | Sweller, *Cognitive load during problem solving: Effects on learning* | Cognitive Science 12(2), 257–285 (1988). doi:10.1207/s15516709cog1202_4 | 認知負荷理論。スライド 2 枚以内の要点見直しなど、情報を絞る設計の背景 | 二次情報(DOI は検索結果) |
| 教材 DB の検索(RAG) | Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks* | arXiv:2005.11401; NeurIPS 2020 | 授業づくりの前に教材を検索して入力に添える構造 | arXiv 要旨ページ |

「大学体験」の授業で扱う論文は別表 → [university-papers.md](university-papers.md)。

## 注意 / Caveats

- 上の研究は、設計の**動機づけ**として挙げたものです。この AI 先生が実際に学習成果を上げるかは、**未検証**です(生徒での評価はしていません)。
- Bloom の「2 sigma」は、後続研究で効果が小さく見積もられています(VanLehn 2011)。
- Mayer の書籍の「原則」の内容は、今回は書誌しか確認していません。
