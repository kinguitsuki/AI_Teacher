"""モック実装。API キーなしでも、画面と授業の流れ全体を動かせるようにする。

実際の Gemini / Omni / HeyGen は呼ばない。UI の開発・デモのリハーサル・自動テストで使う。
"""

from collections.abc import Sequence

from ..schemas import Lesson, QuizItem, Slide, Source


class MockLessonPlanner:
    async def plan(
        self, *, lesson_id: str, topic: str, grade: str, materials: Sequence[str] = (), media: str = "video"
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
        lesson = Lesson(
            allowed=True,
            title=f"{topic}を学ぼう",
            intro=f"今日のテーマは「{topic}」です。さて、どんなことが起きると思いますか？ まずは自分の予想を立ててみましょう。",
            explanation=(
                f"{topic}について、まとめます。{from_materials}"
                "これはモックの授業です。API キーを設定すると、Gemini が本物の授業を作ります。"
            ),
            key_points=["まず予想を立てる", "結果をよく観察する", "理由を言葉にして確かめる"],
            quiz=[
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
    async def reply(self, *, lesson_id: str, message: str, lesson: Lesson) -> str:
        return f"いい質問ですね。「{message}」は、今日の「{lesson.title}」と関係がありそうです。（モック応答です）"
