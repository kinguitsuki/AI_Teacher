🌐 **English** | [日本語](../local-avatar.md)

# The Teacher in the Local Environment (Sample Male × Lip Sync)

In the local environment within production mode, the app does not connect to HeyGen, and the following teacher gives the lesson. In the demo environment, it shows the photo specified by `TEACHER_PHOTO_PATH` and speaks with the browser's voice. With the server AI in production mode, HeyGen is used.

| State | How the teacher looks | Voice |
|---|---|---|
| Normal (a lesson created on the spot) | A sample female face image (a Vermeer painting) (a ring of light spreads while the teacher speaks) | Browser voice |
| Lines whose video was made in advance | A video in which the mouth moves in sync with the audio (lipsink_talk) | The video's audio (Windows speech synthesis) |

In the demo and local environments, "Connect / Disconnect avatar" and "Mute microphone" are not shown, and the HeyGen guidance is not shown either.

## Why "make it in advance"?

Lip sync takes about **37 times** the duration of the audio (even with lightweight settings, 6 minutes 34 seconds for a 10.6-second line; RTX 4060 Laptop, 8 GB VRAM).
That cannot be used for a teacher speaking on the spot. So we turn the lesson's lines into videos in advance, and during the lesson the teacher speaks with video only for "the lines that are ready".

## How to use

1. **Face image and connection target** (backend/.env; already configured)
   ```
   LIPSYNC_FACE_PATH=C:\project\practice\parts\lipsink_talk\third_party\LivePortrait\assets\examples\source\s10.jpg
   LIPSYNC_URL=http://127.0.0.1:8100
   ```
2. **Start the lipsink_talk server** (in another terminal. While it is rendering, it uses up the GPU. The script unloads the Ollama model first.)
   ```powershell
   cd C:\project\practice\parts\lipsink_talk
   $env:IMAGE_UPSCALE_SIDE="0"; $env:FACE_RESTORE_WEIGHT="0"; $env:LATENTSYNC_STEPS="20"; $env:LATENTSYNC_GUIDANCE="2.0"
   .venv\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 8100
   ```
3. **Turn the lines into videos** (in the backend folder)
   ```powershell
   .venv\Scripts\python.exe -m scripts.prerender_clips math-pythagoras --dry-run   # only the count and estimated time
   .venv\Scripts\python.exe -m scripts.prerender_clips math-pythagoras --limit 1   # try just one
   .venv\Scripts\python.exe -m scripts.prerender_clips math-pythagoras             # all of them
   ```
4. On the screen, choose the local environment and start the same unit. The lines that are ready are spoken with video.

- Local lessons are stored (`.cache/local-lessons`). With the same unit, the same model, and the same instructions, the lines are the same, so the videos already made are used as they are.
  Only regular lessons are stored. Unit tests, weak-point and practice-test lessons, and lessons built from uploaded material are not.
  If you change the prompt, the lesson is regenerated, so regenerate the videos as well.
- A video's name is a hash of the face image, voice, and line. If you change any of them, the old video is not used.
- Replies to students and feedback on quizzes are text created on the spot, so they do not become video (browser voice).

## Constraints and notes

- **The videos may play without sound (from reading the code only; not checked on a real machine).** The screen plays them with `muted`, and speech synthesis is not called for lines that have a video. Check on a real machine that the voice is audible before relying on this.
- **Voice cloning (GPT-SoVITS) cannot be used.** On this PC, the Windows application control policy (Smart App Control)
  blocks GPT-SoVITS's torch DLL (WinError 4551). We have not changed any OS settings. Instead, we use Windows speech synthesis (SAPI).
- **The only voice is female (Haruka).** No Japanese male voice is installed on this PC. The sample has a male face, so the gender of the face and the voice do not match.
  To make them match, either change the face image to a female character (`LIPSYNC_FACE_PATH`), or install a Japanese male voice and write its name in `LIPSYNC_VOICE`.
- The face image is a sample bundled with LivePortrait (`s10.jpg`; a male in a 3D-animation style). Its origin and terms of use are unconfirmed, so before submitting the video for review,
  replace it with an image that is fine to use (self-made, or with a clear license). **Do not use photographs of real people.**
  The two images in lipsink_talk's `data/faces/` look like photographs of real people, so we did not include them.
- We do not move the face; only the mouth is synced (settings that move the face take even more time).
