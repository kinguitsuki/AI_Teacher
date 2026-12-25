"""授業シナリオ（学校・教育機関が作った授業の台本）の受け取り。

受け付けるのは PDF（.pdf）、Markdown（.md）、Excel（.xlsx）。
PDF は、このサーバーでは解析しない。確かめるのは「先頭の数バイトが PDF か」と「大きさ」だけで、読み取りは Gemini の
ネイティブの PDF 読み取りに任せる。PDF を解析するライブラリは、細工されたファイルによる長時間の処理・メモリ枯渇の
脆弱性が頻繁に見つかっており、アップロードを受ける入口に置くのは危ないため。
Markdown と Excel の表は自前で読める（API キーなしのモックでも試せる）。画像（写真・スキャン）は受け付けない。紙の指導案や答案は、PDF にして渡す。

ファイルは保存しない（授業を作ったら、メモリからも捨てる）。
"""

import re
import struct
import zlib
from io import BytesIO
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from .guard import clean_text

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5MB。Gemini へ直接添付できる大きさにも収まる
MAX_TEXT_CHARS = 20_000
ACCEPTED_EXTENSIONS = (".pdf", ".md", ".xlsx")
KIND_MESSAGE = "PDF（.pdf）、Markdown（.md）、Excel（.xlsx）のファイルを選んでください。"
DEFAULT_NAME = "オリジナルの授業"

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BLANK_LINES = re.compile(r"\n{3,}")
_SHEET_NAME = re.compile(r"xl/worksheets/sheet[0-9]+\.xml\Z")
_MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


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
    curriculum: bool = False  # 学校の単元一覧。授業シナリオとは違い、指定された単元だけを使う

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


def _rich_text(node: ElementTree.Element) -> str:
    """<si> / <is> の本文。ふりがな（rPh）と、その設定（phoneticPr）は含めない（「単元タンゲン」のようになるため）。"""
    parts: list[str] = []
    for child in node:
        if child.tag == f"{_MAIN_NS}t":
            parts.append(child.text or "")
        elif child.tag == f"{_MAIN_NS}r":  # 書式の違う部分ごとに分かれた文字
            parts += [t.text or "" for t in child.findall(f"{_MAIN_NS}t")]
    return "".join(parts)


def _xlsx_text(data: bytes) -> str:
    """表の値だけを有界に取り出す。式・マクロ・外部リンクは実行も参照もしない。"""
    def read_part(book: ZipFile, name: str) -> bytes:
        with book.open(name) as part:
            content = part.read(2 * 1024 * 1024 + 1)
        if len(content) > 2 * 1024 * 1024:
            raise ScenarioError("Excel ファイルが大きすぎます。必要な単元だけに分けてください。", 413)
        return content

    try:
        with ZipFile(BytesIO(data)) as workbook:
            entries = workbook.infolist()
            if (len(entries) > 200 or sum(entry.file_size for entry in entries) > 12 * 1024 * 1024
                    or any(entry.file_size > 2 * 1024 * 1024 for entry in entries)):
                raise ScenarioError("Excel ファイルが大きすぎます。必要な単元だけに分けてください。", 413)
            if any(entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED) for entry in entries):
                raise ScenarioError(".xlsx 形式のExcelファイルを選んでください。", 415)  # Excel は、この 2 つの圧縮しか使わない
            names = set(workbook.namelist())
            sheets = sorted(name for name in names if _SHEET_NAME.fullmatch(name))
            if "xl/workbook.xml" not in names or not sheets or any("vbaProject" in name or name.startswith("xl/externalLinks/") for name in names):
                raise ScenarioError(".xlsx 形式のExcelファイルを選んでください。", 415)
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                root = ElementTree.fromstring(read_part(workbook, "xl/sharedStrings.xml"))
                shared = [_rich_text(node) for node in root.findall(f"{_MAIN_NS}si")]
            lines: list[str] = []
            for sheet in sheets[:20]:
                lines.append(f"## {PurePosixPath(sheet).stem}")
                root = ElementTree.fromstring(read_part(workbook, sheet))
                for row in root.iter(f"{_MAIN_NS}row"):
                    cells: list[str] = []
                    for cell in list(row)[:30]:
                        if cell.tag != f"{_MAIN_NS}c":
                            continue
                        value = cell.find(f"{_MAIN_NS}v")
                        inline = cell.find(f"{_MAIN_NS}is")
                        raw = value.text if value is not None else _rich_text(inline) if inline is not None else ""
                        if cell.get("t") == "s" and raw:
                            index = int(raw)
                            raw = shared[index] if 0 <= index < len(shared) else ""
                        cleaned = clean_text(raw or "")[:200]
                        if cleaned:
                            cells.append(cleaned)
                    if cells:
                        lines.append(" | ".join(cells))
                    if len(lines) > 600:
                        raise ScenarioError("Excel の行が多すぎます。必要な単元だけに分けてください。", 413)
            text = "\n".join(lines).strip()
            if not text or not any(line for line in lines if not line.startswith("## ")):
                raise ScenarioError("Excel に読み取れる文字がありません。")
            if len(text) > MAX_TEXT_CHARS:
                raise ScenarioError("Excel の文字が多すぎます（2 万字まで）。", 413)
            return text
    except (BadZipFile, zlib.error, struct.error, EOFError, OSError, ElementTree.ParseError, ValueError, LookupError, RuntimeError) as exc:
        if isinstance(exc, ScenarioError):
            raise
        raise ScenarioError(".xlsx 形式のExcelファイルを選んでください。", 415) from exc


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
    if extension == ".xlsx":
        return Scenario(name=name, text=_xlsx_text(data), curriculum=True)

    text = _CONTROL.sub("", _decode(data).replace("\r\n", "\n").replace("\r", "\n"))
    text = _BLANK_LINES.sub("\n\n", text).strip()
    if not text:
        raise ScenarioError("ファイルが空です。")
    if len(text) > MAX_TEXT_CHARS:
        raise ScenarioError("テキストが長すぎます（2 万字まで）。", 413)
    return Scenario(name=name, text=text)
