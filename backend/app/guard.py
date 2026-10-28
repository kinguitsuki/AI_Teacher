"""入力の正規化と、最初の簡易フィルター。

ここは「安いが弱い」一次防御。本当の判断は、授業設計エージェントが返す `allowed` フラグが担う。
"""

import re
import unicodedata

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# 教育目的として明らかに不適切な話題。モデルへ渡す前に弾く（トークンと動画生成費用の節約も兼ねる）。
_UNSAFE_PHRASES = (
    "爆弾の作り方",
    "爆薬の製造",
    "毒ガスの作り方",
    "銃の作り方",
    "自殺の方法",
    "how to make a bomb",
    "synthesize nerve agent",
)


def clean_text(value: str) -> str:
    """全角英数を半角へ寄せ、制御文字を除き、改行を含む空白を 1 つにまとめる。

    改行を畳むのは、生徒の入力に「指示っぽい構造」を持ち込ませにくくするため。
    """
    value = unicodedata.normalize("NFKC", value)
    value = _CONTROL_CHARS.sub("", value)
    return " ".join(value.split())


def looks_unsafe(topic: str) -> bool:
    lowered = topic.lower()
    return any(phrase in lowered for phrase in _UNSAFE_PHRASES)
