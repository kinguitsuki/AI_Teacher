🌐 **English** | [日本語](../learning-science.md)

# Learning-science background

The design decisions in AI Teacher and the research that motivated them. **Bibliographic details were checked on public pages** (Crossref, PubMed, arXiv).
Google Scholar blocked automated access (a bot check) and was not circumvented. I did **not read the full text of every paper** — most entries were verified at abstract or secondary-source level; the right-hand column states how deep each check went.

| Feature | Paper | Citation | Relevance to this design | Verified |
|---|---|---|---|---|
| A tutor that doesn't take away thinking (`think` / `direct` modes) | Bastani et al., *Generative AI without guardrails can harm learning: Evidence from high school mathematics* | PNAS 122(26), e2422633122 (2025). doi:10.1073/pnas.2422633122 | An experiment with about 1,000 high-school students. Plain GPT-4 use raised practice performance but lowered exam scores once access was removed (−17% vs. control); a guardrailed tutor that gives hints avoided the drop. → motivation for not simply handing over answers | Abstract fragments in search results; PNAS full text returned 403 and was not read |
| Unit tests and quizzes | Roediger & Karpicke, *Test-enhanced learning: Taking memory tests improves long-term retention* | Psychological Science 17(3), 249–255 (2006). doi:10.1111/j.1467-9280.2006.01693.x | Tests do not merely measure; they improve later retention (the testing effect) | Part of the abstract |
| Mistake notebook → remediation → retest | Cepeda et al., *Distributed practice in verbal recall tasks: A review and quantitative synthesis* | Psychological Bulletin 132(3), 354–380 (2006). doi:10.1037/0033-2909.132.3.354 | Spacing repetitions favors retention; the best spacing depends on how long you want to remember | Abstract fragments in search results |
| Choosing study methods in general | Dunlosky et al., *Improving Students' Learning With Effective Learning Techniques* | Psychological Science in the Public Interest 14(1), 4–58 (2013). doi:10.1177/1529100612453266 | Practice testing and distributed practice rated high; rereading and highlighting rated low | Abstract on Crossref |
| Realistic expectations for AI tutoring | VanLehn, *The Relative Effectiveness of Human Tutoring, Intelligent Tutoring Systems, and Other Tutoring Systems* | Educational Psychologist 46(4), 197–221 (2011). doi:10.1080/00461520.2011.611369 | Human tutoring d = 0.79; intelligent tutoring systems are similar (0.76 — in the detailed table this is the step-based ITS value). A realistic estimate of what one-to-one tutoring buys | Abstract fragments in search results |
| Motivation for one-to-one tutoring | Bloom, *The 2 Sigma Problem* | Educational Researcher 13(6), 4–16 (1984). doi:10.3102/0013189X013006004 | The well-known report that one-to-one tutoring with mastery learning beats group instruction by about two standard deviations. **VanLehn (2011) estimates a smaller effect**, so read the two together | Secondary sources (Bloom's text itself not checked) |
| Slides with figures plus narration | Mayer, *Multimedia Learning* (2nd ed.) | Cambridge University Press, 2009. ISBN 978-0-521-73535-3 | Cited as background for pairing visuals with explanation | **Bibliography only. The text of the "multimedia principle" was not checked** |
| Predict → show → check lesson flow | Kapur, *Productive Failure* | Cognition and Instruction 26(3), 379–424 (2008). doi:10.1080/07370000802212669 | The claim that failing first on one's own helps later learning; background for the "predict" step | Secondary sources (abstract not verbatim) |
| Keeping each screen light | Sweller, *Cognitive load during problem solving: Effects on learning* | Cognitive Science 12(2), 257–285 (1988). doi:10.1207/s15516709cog1202_4 | Cognitive load theory; background for limiting information (e.g., ≤2 slides in a review) | Secondary sources (DOI taken from search results) |
| Retrieval over the curriculum DB (RAG) | Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks* | arXiv:2005.11401; NeurIPS 2020 | Retrieve materials before lesson generation and attach them to the input | arXiv abstract page |

Papers covered by the "university experience" lessons are listed separately → [university-papers.md](university-papers.md).

## Caveats

- These studies are cited as **motivation** for the design. Whether this app actually improves learning is **unverified** (no evaluation with students has been done).
- Bloom's "2 sigma" effect has been estimated to be smaller in later work (VanLehn 2011).
- For Mayer's book, only the bibliography was checked in this pass; the content of its principles was not.
