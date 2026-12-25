🌐 **English** | [日本語](../pitch-script.md)

# Presentation cue sheet (English script, about 80 seconds)

For the Google AI Challenge presentation. The time slot is about 90 seconds, including the time to run the app (about 25 seconds).
The spoken part is about 205 words (about 80 seconds). It can be cut down to about 60 seconds by dropping the lines marked ✂ and following "Cutting it shorter" below.
For the name in the greeting (⓪), use the way your real name is pronounced.

Note: the Japanese edition of this file shows each English line with a Japanese translation. Here, the spoken English is kept as is, and the Japanese translations are omitted.

---

## ★ Short version for the video (about 130 words, about 52 seconds) ← use this first

The longer version below is for when there is time to spare. The video must be within 90 seconds, so shoot with this one.

**① Opening (about 22 seconds)** 🖥 The subject-selection screen
> Hello, I'm Itsuki, and this is **AI Teacher**.
> I grew up in a remote village in Japan. In Tokyo, I saw how much education depends on where you were born.
> AI Teacher brings video lessons and a teacher you can talk with, anywhere.
> And it never just gives you the answer. **It thinks together with you.**

**② Demo (about 22 seconds)** 🖥 Social studies → high school → "Learning from a TV-drama filming location: the history of Azerbaijan and Sheki" → start the lesson
> This lesson was generated in advance.
> The video is made by **Gemini Omni**, the script by **ADK and Gemini**, and the voice by **Gemini TTS**.
> Teachers can also create original lessons from a PDF.

**③ Closing (about 8 seconds)** 🖥 Stay on the lesson screen
> **A teacher for every learner.**
> I'd love to talk with the Google team about how agents like this can be used. Thank you for listening.

What was cut: the explanation of MCP, the "separate engines, so multilingual" point, Gemini Embeddings, and the second sentence of the greeting.
The technical requirement (video generation with Gemini Omni) is kept. MCP and multilingual support are conveyed in the text of the application form.

---

## Screen flow at a glance (long version)

| Section | Screen to open | Action |
| --- | --- | --- |
| ⓪ Greeting, ① Why | The app's first screen (the **subject-selection** screen) | No action. Just speak |
| ②-B Original lessons | The **"Learn with your own materials (Original)" card** on the same screen | Only point at it (do not click) |
| ②-A Regular lesson | Social studies → high school → **"Learning from a TV-drama filming location: the history of Azerbaijan and Sheki"** → start the lesson | Play the lesson video. Ask by voice, take the quiz |
| ②-C Separate engines | Stay on the ②-A lesson screen | No action |
| ③ Closing | Stay on the ②-A lesson screen (or the quiz screen) | No action. Look at the camera (the audience) while speaking |

## ⓪ Greeting (about 8 seconds)

**🖥 Screen to open:** The first "subject-selection" screen.

> Hello, everyone! I'm Itsuki, and this is **AI Teacher**.
> Let me show you how it can bring a great teacher to anyone, anywhere.

## ① Why I built this (about 30 seconds)

**🖥 Screen to open:** Same as ⓪ (the subject-selection screen). No action.

> I grew up in a remote mountain village in Japan.
> When I moved to Tokyo, I met students from top schools, and the gap was huge.
> That gap wasn't about talent. It was about **access**.
>
> **AI Teacher** closes that gap.
> Video lessons, plus a teacher agent you can talk with, anywhere in the world.
>
> And today, AI gives kids answers too fast, and they stop thinking.
> Our teacher never just hands you the answer.
> **It thinks together with you.**

## ② Demo + Google technologies (about 40 seconds; here you operate the app while speaking)

**The order of speaking is ②-B → ②-A → ②-C.** Explain the original lessons on the first screen, then open a lesson.

### ②-B Explaining original lessons (speak first; do not click)

**🖥 Screen to open:** Stay on the first "subject-selection" screen and point the mouse at the **"Learn with your own materials (Original)" card**.
(Clicking it goes to the "Learn with your own materials" screen, where you choose a PDF, Markdown or Excel file. If there is time, show only this screen and come back.)

> Normally, teachers can also create their own original lessons.
> Just upload a PDF, and **Gemini** reads it directly, and agents built with **ADK** design the lesson.
> And we plan to let you install lessons that the community has certified as excellent.

### ②-A Regular lesson (show the pre-generated Sheki lesson)

**🖥 Screens and actions (click in this order):**
1. On the subject-selection screen, choose **"Social studies"**
2. Filter by grade: **"High school"**
3. Choose the unit **"Learning from a TV-drama filming location: the history of Azerbaijan and Sheki"** (the one labeled "Video lesson")
4. Press **"Start the lesson"** → the teacher greets you → the video plays → ask by voice → quiz

Note: the same "Social studies / high school" list also has "The history of Azerbaijan, and the castle, specialties and food of Sheki", but that is a "materials lesson" (slides), and **it uses slides, not Omni video**.
Because you want to show Gemini Omni video, always choose the "Video lesson" one above.

> This is what a lesson looks like. It's about the history of Sheki in Azerbaijan.
> Generating a lesson takes a while, so I made this one in advance.
> The video is generated by **Gemini Omni**, and the teacher talks with **Gemini TTS**.
> Ask by voice anytime, and take a quiz at the end.

### ②-C Separate-engine design (the language point)

**🖥 Screen to open:** Stay on the ②-A lesson as it plays (the screen showing the teacher and the video). No action.

> The video and the teacher's voice come from separate Google engines.
> So the lesson video doesn't depend on language, and the teacher can speak many languages.

## ③ Closing (about 20 seconds)

**🖥 Screen to open:** Stay on the ②-A lesson screen (or the quiz screen). No action.

> ✂ Through **MCP**, we connect to other learning services, like Udemy or Studysapuri.
> Whatever you didn't understand becomes an AI lesson, and you can ask the teacher again and again, until it clicks.
>
> Quality education should not depend on where you were born.
> **A teacher for every learner.**
>
> I would love the chance to talk with the Google team about how agents like this can be used.
> Thank you very much for listening.

---

## Google services used (technical requirement; always mention)

| Role | Service | Setting (`backend/app/config.py`) |
| --- | --- | --- |
| **Video generation** | **Gemini Omni** (Interactions API) | `gemini-omni-1.2-flash` (Veo 3.1 was discontinued on 2026-10-22, so its successor is used) |
| Lesson design | Gemini API | `gemini-3.8-flash` |
| Conversation with students | Gemini API | `gemini-3.5-flash-lite` |
| Agents | **ADK** (Agent Development Kit) `Workflow` | Two stages: research → structuring |
| Research | Grounding with Google Search | `google_search` |
| The teacher's voice | Gemini speech synthesis | `gemini-3.8-flash-tts` |
| Material retrieval (RAG) | Gemini Embeddings | `gemini-embedding-001` |
| Reading PDFs | PDF attached directly to Gemini | Not parsed on the server |

- Say clearly that **video generation is Gemini Omni**. Always name it in ② so it is clear that the judging requirement is met.
- HeyGen (avatar) is a non-Google service. It is not used by default, so do not mention it in the presentation.
- If a judge asks: answer in one breath, "Video is Gemini Omni, conversation and design are Gemini, agents are ADK, and the voice is Gemini TTS."

## Wording that was corrected (②-B, ②-C)

- **"Supports any language" → "can speak many languages":** Gemini TTS supports many languages,
  but if you claim "any language", you are in trouble when asked about an unsupported one.
  The lesson video is silent and shows no people, so state only the fact that the video side does not depend on language.
  The app's screens and lessons are currently in Japanese. If asked, answer: "The design can support multiple languages. Currently it is Japanese."
- **"Install certified lectures" → "we plan to":** this feature is not implemented (what exists now is saving lessons as favorites and searching materials via MCP).
  Do not say "you can"; present it as a plan.
- **"Teachers' own original lessons":** implemented, so you can say it as is (created from a PDF or .md).
- The demo of the "regular lesson" uses a lesson generated in advance (put into the vault from the admin screen).

## Delivery notes

- Pause briefly and stress "access" in the opening and "thinks together with you".
- Clearly separate "Gemini Omni", "ADK" and "Gemini TTS".
- Cutting it shorter (cut in this order):
  1. The two ✂ sentences in ③ (MCP)
  2. "and Gemini Embeddings find the right material" in ②
  3. The second sentence of ⓪, "Let me show you how…"

## Cautions against overstatement

- Stay with "**could** help reduce the education gap" ("closes" is said as a goal).
- The MCP integration currently calls a search tool at a destination configured by the operator, and the demo uses a mock server.
  Real integration with Udemy and Studysapuri is not implemented. If asked, answer:
  "The MCP mechanism works. Connecting to specific services comes next."
- Your own background (coming from a remote mountain area, the gap seen after moving to Tokyo) is your personal fact, so you may tell it as is.
- Before speaking, **check that the video was actually made by Omni**. If the demo is still on mocks, a mock (dummy) video will appear.
  Use a video from the vault that was made with the production API key.

## How original lessons work (for when asked)

- Input is a **lesson scenario in PDF or .md**. The length can be chosen from 5 to 60 minutes (one slide per 5 minutes).
- PDFs are not parsed on the server; they are attached to Gemini to read (to avoid vulnerabilities in parsing libraries).
- When done, the file, memory and session are all discarded. No personal information is stored.
- There are three purposes: lessons / reinforcement of weak points / exam-prep tests. Hand in an answer sheet and it analyzes the weak points and creates a reinforcement lesson.

## Expected Q&A

- **Which Google services do you use?**
  Gemini Omni for video generation, Gemini for lesson design and chat, ADK for the agents, Gemini TTS for the teacher's voice, and Gemini Embeddings for retrieval.
- **How is this different from ChatGPT?**
  It doesn't just answer. It teaches with video and slides, and it asks you questions to make you think.
- **How do you keep costs down?**
  Each lesson is generated once, stored, and reused.
- **Is it safe for kids?**
  API keys stay on the server. Personal data isn't stored. Uploaded files are discarded after the lesson is made.
