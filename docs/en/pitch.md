🌐 **English** | [日本語](../pitch.md)

# Presentation Outline and Demo Procedure

Audience: the judges of the Google AI Challenge. This is an outline for a 3-minute slot. Numbers and claims come with their sources and limits (we do not state what we cannot state with certainty).

## 1. The social problem

**More and more children ask AI only for the answer and do not think for themselves.** At the same time, an AI that refuses to give answers is not enough as a tutor.

| Evidence | Content | Caveats when using it |
|---|---|---|
| [Bastani et al., PNAS 2025](https://papers.ssrn.com/abstract=4895486) | An experiment with nearly 1,000 high-school students in math. With unrestricted GPT, scores went up during practice, but on an exam without AI the group did **17% worse** than the group that never used it. The version designed not to hand over answers scored about the same on the exam as the group that never used AI. | **The main pillar.** Its conclusion is not "AI is bad" but "good design can prevent the harm", which matches this app's claim. |
| [MIT Media Lab, 2025](https://www.media.mit.edu/publications/your-brain-on-chatgpt/) | EEG during essay writing. The ChatGPT group had the weakest brain connectivity and had more difficulty recalling their own writing. | **54 participants; a non-peer-reviewed preprint.** Present it as "suggestive". The claim about long-term effects is the authors' interpretation. |
| [Microsoft and CMU, 2025](https://www.theregister.com/2025/02/11/microsoft_study_ai_critical_thinking/) | A survey of 319 knowledge workers. The more people trusted AI, the less they tended to think critically. | A self-reported survey. The subjects are working adults. |
| Gerlich, 2025 (*Societies*) | 666 people in the UK. Cognitive offloading is said to be involved in the link between AI use and lower critical thinking. | Open the original paper and check it before citing (we have seen it only in a summary of search results). |

- **We could not confirm the term "the 2026 problem" by search.** Do not use it as a coined term; say "studies are beginning to report concerns about declining thinking and cognitive engagement due to AI." If a source for the term turns up, add it here.
- Figures that appeared in blog posts, such as "correlation −0.75" and "18% lower", are secondary information and have not been confirmed in the original papers. Do not use them.

## 2. The approach

We do not ban AI; we **design how AI is used**. We want it to be both a tutor that teaches accurately and one that does not take away the ability to think.

> "An AI that withholds answers" is not enough as a tutor, and "an AI that gives answers" takes away the ability to think. This app first makes the student think, and then **always teaches accurately**.

| Aspect | How this app does it |
|---|---|
| Accuracy | Answers are backed by a search of the lesson-material DB (RAG) and by Google Search. For anything the lesson content does not cover, it honestly says "I don't know." |
| Thinking | A lesson follows "predict → show → check → quiz". By default, questions are handled as "think for yourself first" (it gives one hint and asks the student back). The student can ask "tell me the answer" at any time to get an accurate answer. |
| Self-study | A per-unit test (8 questions). Mistakes accumulate in a mistake notebook, and are fixed through a reinforcement lesson → retest. Students can learn even during the 24 hours when the teacher is absent. |

## 3. Differentiation

| | Learning services such as Udemy | General-purpose AI such as ChatGPT | **AI Teacher** |
|---|---|---|---|
| Strength | Quantity and quality of material | Answers anything | Dialogue designed around the thinking process |
| Weakness | One-way; hard to check understanding | Tends to hand over answers and take away thinking | Does not create the learning material itself |
| Position | The side that creates material | The side that gives answers | **A teacher layer that sits on top of any material** |

- There is already plenty of material. What is missing is a layer where a child who has viewed the material **thinks for themselves and checks whether they understood**. AI Teacher takes that layer and **combines** with existing services (partners, not competitors).
- Ways to combine: MCP (an open standard) and import of PDF, Markdown, and Excel. Lessons and tests can be created from a school's lesson plan (an original made by the teacher).
- Range of material: five subjects (elementary through high school, each with more difficult lessons for high-school students), and "University Experience", where high-school students have an experience of **reading papers** (7 units on AI, DNA, behavioral economics, learning science, information theory, and game theory; with sources. `docs/university-papers.md`).
- **What not to say:** "We can integrate with Udemy." As of 2026-10-29, we have not been able to confirm an official MCP for any real learning service. The accurate statement is: "It is designed to connect, and there is a demo that runs on the same code."
- There is a security-minded design. Only the operator can configure the connection targets, and the model does not choose the tools. Text that comes back is treated as "data, not instructions" (`docs/security-baseline.md`).

## 4. The 3-minute flow (draft)

| Time | Content |
|---|---|
| 0:00 | The problem. More children ask AI only for answers. The Bastani experiment (17% worse, but the designed version does not get worse). |
| 0:40 | The approach. Do not ban AI; design it. Combining "think first" with "always teach accurately". |
| 1:00 | Demo (procedure below). |
| 2:15 | Differentiation. A "teacher layer" on top of material. MCP, and lesson plans made by teachers. |
| 2:45 | Limits and next steps. State the unverified parts honestly and show what we do next (`docs/remaining-work.md`). |

## 5. Demo procedure (about 1 minute 15 seconds)

The overall flow can be shown even with the keyless mock (the mock teacher's replies are canned text; the "think first" counter-question text does appear). With real keys, the lessons and replies are real. Run through it beforehand and **decide on 2–3 units to show**.

1. Choose a subject and a unit, and press "Start the lesson". Show the preparation animation and the teacher's introduction (which asks the student to make a prediction).
2. The slide lesson. Show that the slides can be moved with the ←→ keys.
3. **Ask a question while the teacher is speaking** (interruption). The teacher stops and answers.
4. When the answer style is "think for yourself first", the teacher **asks back**. Give your own thoughts → an accurate explanation. Also show "tell me the answer" once.
5. Press "Take the unit test". An 8-question test → a score ring → the mistakes go into the mistake notebook.
6. On the home screen's "Learning record", show that the units taken and the notebook problems have increased.
7. (If time permits) Create a reinforcement lesson from the mistake notebook.
8. From "University Experience", open the lesson on the testing effect (Roediger & Karpicke, 2006). Show that **the paper's source is given by voice and on the last slide**, and the flow of thinking about "what can and cannot be said". This paper is also the basis for the app's quizzes and unit tests (it can be mentioned as self-reference).

## 6. Anticipated questions

| Question | Answer |
|---|---|
| If it doesn't give answers, won't it fail as a tutor? | It is not an AI that withholds answers. It first makes the student think, and it never leaves them stuck. On "tell me the answer" or "I don't know", it immediately gives an accurate answer grounded in the lesson. |
| Are the answers to the problems possibly wrong? | The design grounds answers in the material DB and Google Search. However, the quality of output from a real model is at the stage of being checked by running several units on a real machine (`docs/remaining-work.md`). |
| Does it connect to Udemy now? | No. We have not confirmed an official MCP. It is designed to connect, and there is a demo that runs on the same code. Importing PDFs and similar files can be used right now. |
| What about children's personal information? | Scores and the mistake notebook are stored only in this browser (not saved on the server). Selected problems are sent only when a reinforcement lesson is created. On the free tier of Gemini, submitted content may be used to improve the model, so production will use the paid tier. The design avoids copying names and the like from answer sheets (stated explicitly in the prompt). |
