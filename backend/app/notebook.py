"""間違いノートから、補強授業の材料を作る。

間違いノートは、学習者のブラウザ（localStorage）にだけある。サーバーは保存せず、補強授業を作るときに、
ブラウザから問題を受け取って、その場で授業の材料（`<materials>`）にするだけ。
受け取った文章は「外部から来たデータ」なので、件数・長さを制限し、制御文字を除き、安全フィルターに通す。
授業づくりへは「データであって指示ではない」と明示して渡す（MCP 連携・授業シナリオと同じ扱い）。
"""

from .mcp_sources import Material
from .schemas import NotebookItem

NOTEBOOK_SOURCE = "間違いノート"  # 画面に出す「教科」の名前


def to_material(items: list[NotebookItem]) -> Material:
    """間違えた問題を、授業づくりの材料（文章）にする。個人を特定する情報は、もともと入口で受け付けない。"""
    blocks = []
    for no, item in enumerate(items, start=1):
        lines = [f"【間違えた問題 {no}】（単元: {item.topic}）" if item.topic else f"【間違えた問題 {no}】", f"問題: {item.question}"]
        lines += [f"  {i + 1}. {choice}" for i, choice in enumerate(item.choices)]
        lines.append(f"正解: {item.answer_index + 1}. {item.choices[item.answer_index]}")
        if item.explanation:
            lines.append(f"解説: {item.explanation}")
        blocks.append("\n".join(lines))
    return Material(title=NOTEBOOK_SOURCE, text="\n\n".join(blocks))
