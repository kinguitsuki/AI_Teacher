"""デモ用の MCP サーバー（プロセス内）。外部の学習サービスが無くても、MCP 連携の流れを確かめられる。

本物の MCP クライアント（`mcp_sources.McpMaterialSource`）が、プロセス内でこのサーバーへつなぐ。
つまり、接続・ツール呼び出し・結果の読み取りは、本番と同じコードを通る。
教材の文章は、この作品用に書いたサンプルで、実在のサービスの教材ではない。
"""

from mcp.server.mcpserver import MCPServer

from .mcp_sources import Connector, McpHub, McpMaterialSource, build_hub

_VIDEO_LIBRARY = [
    {
        "title": "光合成のしくみ（動画講座の要約）",
        "text": "植物は、葉の葉緑体で光のエネルギーを使い、二酸化炭素と水からデンプンなどの養分と酸素をつくる。これが光合成。"
        "光が強いほど、また二酸化炭素が多いほど、光合成は盛んになる。夜は光合成ができず、呼吸だけが行われる。",
    },
    {
        "title": "三平方の定理（動画講座の要約）",
        "text": "直角三角形で、斜辺の長さを c、ほかの 2 辺を a、b とすると、a² + b² = c² が成り立つ。"
        "3 辺が 3、4、5 の三角形は直角三角形。この関係を使うと、2 辺がわかれば残りの 1 辺を求められる。",
    },
    {
        "title": "現在完了形（動画講座の要約）",
        "text": "現在完了形は have（has）+ 過去分詞で表す。「ずっと〜している（継続）」「〜したことがある（経験）」"
        "「ちょうど〜したところだ（完了）」の 3 つの使い方がある。例: I have lived here for ten years.",
    },
]

_LIBRARY = [
    {
        "title": "江戸時代の身分と暮らし（教材ライブラリ）",
        "text": "江戸時代の社会は、武士・百姓・町人などの身分に分かれていた。人口の多くは百姓で、年貢として米を納めた。"
        "町人は城下町で商工業を営み、各地で市が開かれて経済が発展した。",
    },
    {
        "title": "雇用の形態と企業の責任（教材ライブラリ）",
        "text": "雇用には、正規雇用と非正規雇用（パート・アルバイト・契約社員など）がある。賃金や雇用の期間、福利厚生に違いがある。"
        "企業は、働く人の健康や安全に配慮し、社会保険に加入させる責任を負う。ワークライフバランスの考え方も大切になっている。",
    },
    {
        "title": "光合成のしくみ（教材ライブラリ）",
        "text": "光合成は、植物が光を使って養分をつくるはたらき。葉の細胞にある葉緑体で行われ、材料は二酸化炭素と水。"
        "できた養分はデンプンとして蓄えられ、酸素は空気中へ放出される。",
    },
]


def _search(library: list[dict[str, str]], query: str) -> dict:
    """キーワードの文字が、題名か本文に 1 文字でも多く重なる順に返す（デモ用の単純な検索）。"""
    keys = {c for c in query if not c.isspace()}

    def score(item: dict[str, str]) -> int:
        return sum(1 for c in keys if c in item["title"] or c in item["text"])

    ranked = sorted(library, key=score, reverse=True)
    return {"results": [item for item in ranked if score(item) > 0][:5]}


def _server(name: str, library: list[dict[str, str]]) -> MCPServer:
    server = MCPServer(name)

    @server.tool()
    def search_lessons(query: str) -> dict:
        """キーワードで教材を検索する。"""
        return _search(library, query)

    return server


def build_demo_hub() -> McpHub:
    """モックモードの既定の連携先。2 つの「学習サービス」を同時に使える例。"""
    demos = [
        (Connector(id="demo-video", name="デモ連携A（動画講座）", description="動画講座の要約から授業をつくる（デモ）",
                   url="http://localhost/demo-a", search_tool="search_lessons"), _VIDEO_LIBRARY),
        (Connector(id="demo-library", name="デモ連携B（教材ライブラリ）", description="教材ライブラリの文章から授業をつくる（デモ）",
                   url="http://localhost/demo-b", search_tool="search_lessons"), _LIBRARY),
    ]
    sources = {c.id: (c, McpMaterialSource(c, server=_server(c.id, lib))) for c, lib in demos}
    return McpHub(sources)


__all__ = ["build_demo_hub", "build_hub"]
