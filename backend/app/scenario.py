"""授業シナリオ（学校・教育機関が作った授業の台本）の受け取り。

受け付けるのは **PDF（.pdf）と Markdown（.md）だけ**。
PDF は、このサーバーでは解析しない。確かめるのは「先頭の数バイトが PDF か」と「大きさ」だけで、読み取りは Gemini の
ネイティブの PDF 読み取りに任せる。PDF を解析するライブラリは、細工されたファイルによる長時間の処理・メモリ枯渇の
脆弱性が頻繁に見つかっており、アップロードを受ける入口に置くのは危ないため。
Markdown は自前で読める（API キーなしのモックでも試せる）。画像（写真・スキャン）は受け付けない。紙の指導案や答案は、PDF にして渡す。

どちらも保存しない（授業を作ったら、メモリからも捨てる）。
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

from .guard import clean_text

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5MB。Gemini へ直接添付できる大きさにも収まる
MAX_TEXT_CHARS = 20_000
ACCEPTED_EXTENSIONS = (".pdf", ".md")
KIND_MESSAGE = "PDF（.pdf）か Markdown（.md）のファイルを選んでください。"
DEFAULT_NAME = "オリジナルの授業"

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BLANK_LINES = re.compile(r"\n{3,}")


class ScenarioError(ValueError):
    """受け取れないシナリオ。message は、そのまま生徒（利用者）に見せてよい文言。"""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Scenario:
    name: str  # 授業の仮の題名（ファイル名から）。本当の題名は、授業ができたあとのもの
    text: str | None = None  # テキストのシナリオ
    data: bytes | None = None  # PDF のシナリオ。解析せず、Gemini に添付して読ませる
    mime: str | None = None  # data の種類（application/pdf）

    @property
    def kind(self) -> str:
        return "text" if self.data is None else "pdf"


def _is_pdf(data: bytes) -> bool:
    """先頭のバイト列が PDF か（中身を解析するのではなく、見出しの数バイトを見るだけ）。"""
    return data.startswith(b"%PDF-")


def scenario_name(filename: str | None) -> str:
    """ファイル名から、授業の仮の題名を作る。パスや拡張子は落とし、長さを制限する。"""
    if not filename:
        return DEFAULT_NAME
    base = PureWindowsPath(PurePosixPath(filename).name).name  # どちらの区切り文字でも、末尾だけを取る
    stem = clean_text(base.rsplit(".", 1)[0] if "." in base else base)
    return stem[:40] or DEFAULT_NAME


def _decode(data: bytes) -> str:
    if b"\x00" in data:
        raise ScenarioError(KIND_MESSAGE, 415)
    for encoding in ("utf-8-sig", "cp932"):  # 日本語のテキストは、Shift_JIS 系で保存されていることも多い
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ScenarioError(KIND_MESSAGE, 415)


def parse_upload(data: bytes, filename: str | None = None) -> Scenario:
    """アップロードされた中身から、シナリオを作る。種類は、ファイル名や申告ではなく、中身で決める。"""
    if not data.strip():
        raise ScenarioError("ファイルが空です。")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ScenarioError("ファイルが大きすぎます（5MB まで）。", 413)

    # 拡張子は、受け付ける種類を絞る入口。種類の最終判定は中身で行い、名前と中身が食い違うものは受け付けない
    extension = PureWindowsPath(PurePosixPath(filename or "").name).suffix.lower()
    if extension not in ACCEPTED_EXTENSIONS:
        raise ScenarioError(KIND_MESSAGE, 415)
    name = scenario_name(filename)
    if _is_pdf(data) != (extension == ".pdf"):
        raise ScenarioError(KIND_MESSAGE, 415)
    if extension == ".pdf":
        return Scenario(name=name, data=data, mime="application/pdf")

    text = _CONTROL.sub("", _decode(data).replace("\r\n", "\n").replace("\r", "\n"))
    text = _BLANK_LINES.sub("\n\n", text).strip()
    if not text:
        raise ScenarioError("ファイルが空です。")
    if len(text) > MAX_TEXT_CHARS:
        raise ScenarioError("テキストが長すぎます（2 万字まで）。", 413)
    return Scenario(name=name, text=text)
