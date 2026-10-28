"""モック実装。API キーなしでも、画面と授業の流れ全体を動かせるようにする。

実際の Gemini / Omni / HeyGen は呼ばない。UI の開発・デモのリハーサル・自動テストで使う。
"""

from ..schemas import Lesson, QuizItem, Source


class MockLessonPlanner:
    async def plan(self, *, lesson_id: str, topic: str, grade: str) -> tuple[Lesson, list[Source]]:
        lesson = Lesson(
            allowed=True,
            title=f"{topic}を観察してみよう",
            intro=f"今日のテーマは「{topic}」です。さて、どんなことが起きると思いますか？ まずは自分の予想を立ててみましょう。",
            explanation=(
                f"{topic}について、観察したことをまとめます。"
                "大切なのは、予想と結果を見比べて、どうしてそうなったのかを考えることです。"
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
            video_prompt_en=f"A calm, well-lit classroom science demonstration about {topic}, in a single continuous shot.",
        )
        return lesson, [Source(title="モック（出典なし）", url="https://example.com/mock")]


class MockChatResponder:
    async def reply(self, *, lesson_id: str, message: str, lesson: Lesson) -> str:
        return f"いい質問ですね。「{message}」は、今日の「{lesson.title}」と関係がありそうです。（モック応答です）"
