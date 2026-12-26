"""1 日あたりの利用回数の上限（従量課金の暴走を防ぐ、簡易な歯止め）。

数えるのはプロセス内だけで、再起動すると 0 に戻る。インスタンスを増やすと、その数だけ上限も増える。
確実な上限が要る場合は、課金元（Google Cloud の割り当てなど）で設定するか、共有の保存先で数えること。
"""

from datetime import date


class DailyBudget:
    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._day = date.today()
        self._used = 0

    def take(self, count: int = 1) -> bool:
        """count 回分を使う。上限を超えるなら、何も使わずに False。"""
        today = date.today()
        if today != self._day:
            self._day, self._used = today, 0
        if self._used + count > self._limit:
            return False
        self._used += count
        return True

    def reserve(self) -> date | None:
        """1 回分を先に押さえ、押さえた日付を返す。上限なら None。使わずに済んだら refund で戻す。"""
        return self._day if self.take() else None

    def refund(self, day: date) -> None:
        """reserve した 1 回分を戻す。日付が変わったあとなら、きょうの分には影響させない。"""
        if day == self._day and self._used > 0:
            self._used -= 1
