"""単元ごとの「できあがった授業」の保管庫（台本・映像・先生の映像）。

一度作ったものは、運営者が管理画面で消すまで作り直さない（費用と待ち時間を抑える）。
ファイル名は単元の ID（英数字とハイフンだけ）から決める。それ以外の文字列はパスに使わない。
"""

import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..curriculum import UNIT_ID_PATTERN
from ..schemas import Lesson, Source

log = logging.getLogger("ai_teacher.library")

_UNIT_ID = re.compile(UNIT_ID_PATTERN)
KINDS = ("lesson", "video", "video2", "teacher_video")


@dataclass
class SavedLesson:
    lesson: Lesson
    sources: list[Source]
    references: list[str]


class Library:
    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)
        for sub in ("lessons", "videos", "teacher"):
            (self._root / sub).mkdir(parents=True, exist_ok=True)

    def _path(self, kind: str, unit_id: str) -> Path:
        if not _UNIT_ID.fullmatch(unit_id):
            raise ValueError("invalid unit id")
        if kind == "lesson":
            return self._root / "lessons" / f"{unit_id}.json"
        if kind == "video":
            return self._root / "videos" / f"{unit_id}.mp4"
        if kind == "video2":
            return self._root / "videos" / f"{unit_id}-2.mp4"
        if kind == "teacher_video":
            return self._root / "teacher" / f"{unit_id}.mp4"
        raise ValueError("invalid kind")

    # ---- 台本 ----
    def load_lesson(self, unit_id: str) -> SavedLesson | None:
        path = self._path("lesson", unit_id)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return SavedLesson(
                lesson=Lesson.model_validate(raw["lesson"]),
                sources=[Source.model_validate(s) for s in raw.get("sources", [])],
                references=[str(r) for r in raw.get("references", [])],
            )
        except FileNotFoundError:
            return None
        except Exception:  # 壊れたファイルは「無い」ものとして扱う（作り直せる）
            log.warning("saved lesson is unreadable: %s", unit_id)
            return None

    def save_lesson(self, unit_id: str, saved: SavedLesson) -> None:
        body = {
            "lesson": saved.lesson.model_dump(),
            "sources": [s.model_dump() for s in saved.sources],
            "references": saved.references,
        }
        self._write(self._path("lesson", unit_id), json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"))

    # ---- 映像 ----
    def file(self, kind: str, unit_id: str) -> Path | None:
        path = self._path(kind, unit_id)
        return path if path.is_file() else None

    def video_sets(self) -> list[str]:
        """映像（前半）がそろっている名前の一覧。「自分の教材」の授業（orig-）は、授業の内容が入るので、出さない。"""
        folder = self._root / "videos"
        names = {p.stem for p in folder.glob("*.mp4")}
        sets = [n for n in names if not (n.endswith("-2") and n[:-2] in names) and _UNIT_ID.fullmatch(n) and not n.startswith("orig-")]
        return sorted(sets)

    def video_title(self, set_id: str) -> str | None:
        """単元ではない映像の名前（videos/<名前>.title.txt）。なければ None。"""
        if not _UNIT_ID.fullmatch(set_id):
            return None
        try:
            text = (self._root / "videos" / f"{set_id}.title.txt").read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return text[:80] or None

    def put_video(self, kind: str, unit_id: str, data: bytes) -> Path:
        path = self._path(kind, unit_id)
        self._write(path, data)
        return path

    def delete(self, kind: str, unit_id: str) -> None:
        self._path(kind, unit_id).unlink(missing_ok=True)

    def _write(self, path: Path, data: bytes) -> None:
        # 書き込み途中のファイルを配信しないよう、一時ファイルへ書いてから置き換える
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
