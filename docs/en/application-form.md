🌐 **English** | [日本語](../application-form.md)

# Application form: draft answers (Google AI Challenge)

Text for the judges to read. Character counts are guidelines (recommended limits). Copy and paste. Lines starting with `>` are the answer text.

Note: the original form is in Japanese and its limits are counted in Japanese characters. The answers below are translations for reference, and the limits do not carry over to English.

## Applicant information

- Name (full name): enter your real name (to be filled in by the applicant)
- Pen name: optional
- Email address: to be filled in by the applicant

## Idea title

> AI Teacher: a teacher of your own who doesn't give you the answer but thinks together with you

## Idea summary (100 characters or fewer recommended)

> From materials and PDFs, it generates lessons with video and a teacher agent. You can ask questions by voice as many times as you like, and it thinks with you instead of giving the answer. Mistakes become lessons that reinforce weak points. It aims to close the regional gap in education.

## Application category

**Work & Learn category (はたらく・まなぶ部門)**

## Main AI tools used

- ✅ **Gemini** (Gemini API. Lesson design and conversation with students)
- ✅ **Other (name specifically):** `Gemini Omni (video generation), ADK (Agent Development Kit), Gemini TTS, Gemini Embeddings`
- Google AI Studio: tick ✅ if used, e.g. to issue API keys (remove if not used)
- Gemini Notebook and Google Antigravity: remove if not used

## Demo video URL

https://youtu.be/4-nbiTqrp2U (already entered. Check that it is set to unlisted and that it plays while logged out)

## Background (Insight & Purpose) (400 characters or fewer recommended)

> I come from a remote rural village deep in the mountains. After moving to Tokyo and meeting people from top schools in the city, I keenly felt that, before academic ability, the quality of education and the opportunities they had received were very different. The gap is decided not by talent but by where you were born.
> In recent years, more and more children also ask AI for answers right away and lose the ability to think for themselves.
> So I built an AI that delivers lessons of at least a certain quality wherever you are, and that becomes "a teacher of your own who thinks together with you" instead of handing over the answer right away.

## How AI is used and what is novel (Creativity & How) (400 characters or fewer recommended)

Videos are generated with Gemini Omni, and lesson scripts are written by an ADK agent (two stages: research → structuring) and Gemini. Materials are retrieved with Gemini Embeddings, and PDFs are read directly by Gemini. The teacher's voice is Gemini TTS.
> Because video and voice are split across separate engines, the video does not depend on language, and the design is easy to extend to multiple languages.

## Change and reach (Impact & Scalability) (400 characters or fewer recommended)

> This is currently a prototype. It already works from watching a lesson, to asking questions by voice, to generating a reinforcement lesson from mistakes. Teachers themselves can also create original lessons from a PDF.
> Next, we aim to connect through MCP to materials from external learning services (Udemy, Studysapuri, etc.), turn whatever the learner didn't understand into an AI lesson, and let them ask the teacher as many times as needed until they understand. We will also build a way to share excellent lessons and add multilingual support, so that the same quality of lessons can reach regions short of teachers and learning opportunities.

## Deliverable URL

https://github.com/kinguitsuki/AI_Teacher

(History checked: no real API key or `.env` is included. `image.png` at the repository root is an AI-generated photo, so it can be published as is.)

## Consents before applying

The three checkboxes (privacy policy, application terms, age 18 or over) are to be ticked by the applicant after reading the contents.

---

## Notes on wording

- MCP is written as "next" (future). At present it searches a destination configured by the operator, and the demo uses a mock. Real integration with Udemy and others is not done yet.
- We did not write "closed the education gap"; we wrote "aim to". There are no performance figures yet.
- Cost savings from the vault (保管庫) are an explanation of a mechanism that avoids regenerating lesson videos.
