🌐 [English](en/university-papers.md) | **日本語**

# 「大学体験」の論文と根拠

教科「大学体験」は、高校生が、大学で読む**論文を読み解く体験**をする授業。授業の教材は `backend/app/assets/curriculum.json` の `univ-*` の単元で、最初の断片に必ず**出典**（著者・年・雑誌・巻号ページ・DOI や arXiv）を書いてある。授業を作る指示（`backend/app/agents/prompts.py`）は、出典を授業で伝えること、教材にない数字や結果を足さないこと、「言えること」と「言えないこと」を考えさせることを求めている。

## 確認の方法と限界（先に読む）

- 確認は **Web 検索の結果（要約）での照合**。論文の本文は、すべて開いて読んだわけではない。
- 下の「確認状況」が「検索で確認」のものは、書誌（巻・ページ・DOI）と、授業で使った中心的な主張を、複数の出所で照合できた。
- 「知識にもとづく」のものは、検索結果では直接確認できなかった（広く知られた事実だが、**提出前に原論文で確認してほしい**）。
- 授業を実機のモデルで作ったあとの出力は、まだ見ていない。モデルが教材にない数字を足していないか、確認が必要（`docs/remaining-work.md`）。

## 論文の一覧

| 授業（単元 ID） | 出典 | 授業で使った主な内容 | 確認状況 |
|---|---|---|---|
| 論文の読み方入門（`univ-paper-reading`） | Bastani, H. ほか (2025). Generative AI without guardrails can harm learning: Evidence from high school mathematics. *PNAS*, 122, e2422633122. [SSRN](https://papers.ssrn.com/abstract=4895486) / [Wharton](https://knowledge.wharton.upenn.edu/article/without-guardrails-generative-ai-can-harm-education/) | ほぼ1000人の高校生の実験。答えを出す GPT Base は、AI を取り上げた試験で、使わなかった群より約17％低かった。答えを教えず学習を促す GPT Tutor は、使わなかった群と同程度。練習中の成績は両方で上がった。 | 検索で確認 |
| 〃 | Kosmyna ほか (2025). Your Brain on ChatGPT. arXiv:2506.08872. [MIT Media Lab](https://www.media.mit.edu/publications/your-brain-on-chatgpt/) | 小論文の脳波。参加者54人、査読前のプレプリント。ChatGPT 群は、脳の領域間の結びつきが最も弱かった。 | 検索で確認。**第一著者の名前（Kosmyna）は検索結果に出ておらず、知識にもとづく** |
| AI は文のどこに注目するか（`univ-transformer`） | Vaswani, A. ほか (2017). Attention Is All You Need. NeurIPS 2017. arXiv:1706.03762. [Google Research](https://research.google/pubs/attention-is-all-you-need/) / [arXiv](https://arxiv.org/abs/1706.03762) | 再帰を使わず、注意機構だけで処理する Transformer。WMT 2014 英独翻訳で 28.4 BLEU（従来の最良を 2 BLEU 以上上回る）。英仏で単一モデル 41.0 BLEU、8 GPU で 3.5 日の訓練。 | 検索で確認（数字は、英独 28.4 と、英仏 41.0・3.5 日・8 GPU を取り違えないこと） |
| DNA の二重らせん（`univ-dna-double-helix`） | Watson, J. D. & Crick, F. H. C. (1953). Molecular Structure of Nucleic Acids. *Nature*, 171, 737–738. [解説（Nature 記事）](https://media.nature.com/original/magazine-assets/d41586-019-02554-z/d41586-019-02554-z.pdf) | 二重らせん、内側で塩基が対をつくる、この対合が複製の仕組みを示唆する。同じ号に Franklin & Gosling（740–741）などの X 線回折の論文。 | 書誌と「相補的な塩基対」「複製の示唆」「同じ号の Franklin & Gosling」は検索で確認。**A–T、G–C の対、水素結合、Wilkins らの頁（738–740）、1962 年のノーベル賞は、知識にもとづく**。X 線データの扱いをめぐっては、出所によって記述が異なる（授業では「議論がある」にとどめた） |
| 人は損と得をどう感じるか（`univ-prospect-theory`） | Kahneman, D. & Tversky, A. (1979). Prospect Theory: An Analysis of Decision under Risk. *Econometrica*, 47(2), 263–292. [Econometric Society](https://www.econometricsociety.org/publications/econometrica/1979/03/01/prospect-theory-analysis-decision-under-risk) | 確実性効果（確実な結果を過大に重視 → 利益ではリスク回避、損失ではリスク追求）。価値関数（基準点からの変化。損失側が急）。決定の重みは、小さな確率で過大。 | 書誌・確実性効果・価値関数・決定の重みは検索で確認。**ページ範囲は、263–291 とする引用もある（Econometric Society の記録は 263–292）。仮想の選択問題であること、2002 年のノーベル賞、Tversky が 1996 年に亡くなったことは、知識にもとづく**。「損失回避」の語は、論文の要旨ではなく、要約記事の説明 |
| テストは覚えるための最良の方法か（`univ-testing-effect`） | Roediger, H. L. & Karpicke, J. D. (2006). Test-enhanced learning: Taking memory tests improves long-term retention. *Psychological Science*, 17(3), 249–255. doi:10.1111/j.1467-9280.2006.01693.x. [PubMed](https://pubmed.ncbi.nlm.nih.gov/16507066/) | 文章を、再学習するか、思い出すテストを1回または3回受け、5分後・2日後・1週間後に最終テスト。遅れたテストでは、事前にテストを受けた群が、はるかに多く保持した。くり返し読んだ群のほうが、自信は高かった。 | 書誌・方法・結果の傾向は検索で確認。**「1週間後に 61％ と 40％」は、大学の発表資料（[WashU](https://source.washu.edu/2006/03/repeated-testtaking-better-for-retention-than-repeated-studying-research-shows/)）の数字で、論文本文では未確認**（授業でも「発表資料によると」と言う） |
| 情報を数学で測る（`univ-information-theory`） | Shannon, C. E. (1948). A Mathematical Theory of Communication. *Bell System Technical Journal*, 27(3), 379–423; 27(4), 623–656. [原論文の転載（MIT）](https://people.csail.mit.edu/dmoshkov/courses/codes/shannon1948.pdf) | 情報エントロピー、ビット、通信路容量、雑音のある通信路の符号化定理。 | 書誌と内容は検索で確認。**「意味は工学的な問題に関係しない」という Shannon 自身の記述は、知識にもとづく**。エントロピーの式と、公平なコインが 1 ビットであることは、数学として確認できる |
| 互いの手を読み合うと何が起こるか（`univ-nash-equilibrium`） | Nash, J. F. (1950). Equilibrium points in n-person games. *PNAS*, 36(1), 48–49. doi:10.1073/pnas.36.1.48. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC1063129) | 均衡の定義（各人の戦略が、他の人の戦略への最善の対応）。有限個の戦略をもつ n 人ゲームには、混合戦略を認めれば均衡が存在する（角谷の不動点定理）。 | 検索で確認。囚人のジレンマは Flood と Dresher が考案したとされ、この論文には載っていない（Nash の学位論文の例）。**1994 年のノーベル賞は、知識にもとづく** |

## 授業で伝える「限界」

どの授業にも、「批判的に読む点」を入れてある。生徒が結論を鵜呑みにしないための、授業の中心。

- Transformer: 2017 年の翻訳課題での結果で、今の AI 全般の性能ではない。BLEU は自動指標。
- DNA: モデルの提案で、のちの実験で確かめられた。データの扱いと功績をめぐる議論。
- プロスペクト理論: 仮想の選択問題。実際の賭けや、文化の違う集団では別に確かめる。
- テスト効果: 大学生と文章での結果。他の教材や年齢は別の研究。
- 情報理論: 「意味」は扱わない。日常の「役に立つ情報」とは違う。
- ナッシュ均衡: 均衡は望ましいとは限らない。複数ある場合、人が合理的でない場合は予測が難しい。
- 論文の読み方: 人数、比較群、実験か調査か、査読の有無で、研究の信頼度を見分ける。

## 提出前にやること

- [ ] 上の「知識にもとづく」の項目を、原論文（または一次資料）で確認する。
- [ ] 実機のモデルで授業を作り、**教材にない数字が足されていないか**、出典が授業で伝えられているか、最後のスライドに出典が載っているかを確認する。
- [ ] 引用の形式を、提出先の指定に合わせる（雑誌名の斜体など）。
