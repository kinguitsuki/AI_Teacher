"""モック実装。API キーなしでも、画面と授業の流れ全体を動かせるようにする。

実際の Gemini / Omni / HeyGen は呼ばない。UI の開発・デモのリハーサル・自動テストで使う。
"""

from collections.abc import Sequence
from dataclasses import replace
import re

from ..lesson_rules import slide_limit
from ..scenario import Scenario
from ..schemas import Lesson, QuizItem, Slide, Source


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in text.replace("\n", "。").split("。") if s.strip()]


def _scenario_slides(scenario: Scenario, limit: int = 6) -> list[Slide]:
    """モック: シナリオの段落（空行で区切る）1 つにつき、スライド 1 枚。段落が 1 つなら、文を 2 つずつに分ける。"""
    if scenario.text is None:
        label = "PDF"
        return [
            Slide(
                title=f"{label}を受け取りました",
                points=[
                    f"ファイル名: {scenario.name}",
                    f"モックでは、{label}の中身を読めません",
                    f"API キーを設定すると、Gemini が{label}の内容どおりに授業を作ります",
                ],
                narration=f"{label}のシナリオを受け取りました。モックでは中身を読めないので、API キーを設定すると、シナリオどおりの授業になります。",
            )
        ]
    blocks = [b.strip() for b in scenario.text.split("\n\n") if b.strip()]
    if len(blocks) == 1:
        s = _sentences(blocks[0])
        blocks = ["。".join(s[i : i + 2]) + "。" for i in range(0, len(s), 2)] or blocks
    slides = []
    for i, block in enumerate(blocks[:limit], 1):  # 授業のスライドの上限（sanitize_lesson と同じ）
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        has_heading = len(lines) > 1 and len(lines[0]) <= 20
        body = "\n".join(lines[1:]) if has_heading else block
        slides.append(
            Slide(
                title=lines[0] if has_heading else f"ポイント {i}",
                points=_sentences(body)[:3],
                narration=body.replace("\n", " "),
            )
        )
    return slides


def _mock_quiz(count: int) -> list[QuizItem]:
    """モック: 弱点の補強・対策テスト用に、決まった形の問題を並べる（本物は、弱点に合わせた新しい問題を作る）。"""
    return [
        QuizItem(
            question=f"（モック）対策問題 {i}: 間違えたところを見直すとき、最初にすることはどれ？",
            choices=["どこで間違えたかを確かめる", "答えだけ覚える", "見ないことにする"],
            answer_index=0,
            explanation="間違いの原因を見つけることが、弱点を直す近道です。",
        )
        for i in range(1, count + 1)
    ]


class MockLessonPlanner:
    async def plan(
        self,
        *,
        lesson_id: str,
        topic: str,
        grade: str,
        materials: Sequence[str] = (),
        media: str = "video",
        scenario: Scenario | None = None,
        minutes: int | None = None,
        purpose: str = "lesson",
    ) -> tuple[Lesson, list[Source]]:
        # 検索した教材の先頭を、解説に取り込む（RAG の結果が授業に反映されることを、モックでも見せる）
        from_materials = f"教材によると、{materials[0]}" if materials else ""
        # スライドの授業: 教材 1 件につきスライド 1 枚（教材の文をそのまま説明にする）。画像は教材の番号から、あとで付く
        slides = (
            [
                Slide(
                    title=f"ポイント {i}",
                    points=[s for s in text.split("。") if s.strip()][:3],
                    narration=text,
                    material_no=i,
                )
                for i, text in enumerate(materials[:4], 1)
            ]
            if media == "slides"
            else []
        )
        if scenario is not None:
            # オリジナルの授業: シナリオの流れに沿って作る（動画の授業でも、先生の解説はシナリオの内容にする）
            if scenario.curriculum and scenario.text:
                words = [word for word in re.split(r"\s+", topic) if len(word) >= 2]
                needle = max(enumerate(words), key=lambda pair: (len(pair[1]), pair[0]))[1] if words else topic
                if scenario.text.startswith("## sheet"):
                    relevant = [line for line in scenario.text.splitlines() if needle in line]
                    focused = "\n\n".join(relevant)
                else:
                    sections = re.split(r"(?=^## )", scenario.text, flags=re.MULTILINE)
                    focused = "\n\n".join(section for section in sections if section.strip() and needle in section.splitlines()[0])
                if not focused:
                    from ..lesson_rules import LessonRejected
                    raise LessonRejected("指定した単元がカリキュラムに見つかりません")
                scenario = replace(scenario, text=focused)
            scenario_slides = _scenario_slides(scenario, slide_limit(minutes))
            if media == "slides":
                slides = scenario_slides
            from_materials = f"シナリオによると、{scenario_slides[0].narration}"
        lesson = Lesson(
            allowed=True,
            title=f"{topic}を学ぼう",
            intro=f"今日のテーマは「{topic}」です。さて、どんなことが起きると思いますか？ まずは自分の予想を立ててみましょう。",
            explanation=(
                f"{topic}について、まとめます。{from_materials}"
                "これはモックの授業です。API キーを設定すると、Gemini が本物の授業を作ります。"
            ),
            key_points=["まず予想を立てる", "結果をよく観察する", "理由を言葉にして確かめる"],
            quiz=_mock_quiz({"weakness": 4, "practice": 8, "unit_test": 8}[purpose])
            if purpose != "lesson"
            else [
                QuizItem(
                    question="科学的に調べるとき、最初にすることはどれ？",
                    choices=["予想を立てる", "結果を決めつける", "何もしない"],
                    answer_index=0,
                    explanation="予想を立てると、結果との違いから新しい発見が生まれます。",
                ),
                QuizItem(
                    question="観察の結果が予想と違ったときは？",
                    choices=["なかったことにする", "理由を考える", "やめてしまう"],
                    answer_index=1,
                    explanation="違いの理由を考えることが、一番の学びになります。",
                ),
            ],
            # 題材ごとにキャッシュが分かれるよう、題材を含める（モックでも「生成待ち」が毎回再現される）
            video_prompt_en=f"A calm, well-lit classroom demonstration about {topic}, in a single continuous shot."
            if media == "video"
            else "",
            slides=slides,
        )
        return lesson, [Source(title="モック（出典なし）", url="https://example.com/mock")]


class MockChatResponder:
    async def reply(self, *, lesson_id: str, message: str, lesson: Lesson, mode: str = "direct") -> str:
        if mode == "think":
            return f"いい質問ですね。まず、今日の「{lesson.title}」で学んだことを思い出して、自分ならどう考えるか教えてください。（モック応答です）"
        return f"いい質問ですね。「{message}」は、今日の「{lesson.title}」と関係がありそうです。（モック応答です）"

    async def forget(self, lesson_id: str) -> None:
        """履歴を持たないので、何もしない。"""
