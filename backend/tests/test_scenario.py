"""オリジナルの授業（授業シナリオのアップロード）。"""

import asyncio
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from conftest import make_settings, wait_for_lesson
from fastapi.testclient import TestClient

from app.main import create_app
from app.scenario import MAX_TEXT_CHARS, MAX_UPLOAD_BYTES, Scenario, ScenarioError, parse_upload, scenario_name

SCENARIO_TEXT = """分数のたし算の授業
今日は、分母がちがう分数のたし算を学びます。まず、ピザを半分と三分の一たべたら、どれだけ食べたかを考えます。

通分
分母をそろえることを通分といいます。二分の一は六分の三、三分の一は六分の二になります。

まとめ
六分の三と六分の二をたして、六分の五です。分数を通分すれば、たし算ができます。
"""

EXE_BYTES = bytes.fromhex("4d5a900003000000")
PNG_BYTES = bytes.fromhex("89504e470d0a1a0a") + bytes(30)
FAKE_PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


def curriculum_xlsx() -> bytes:
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as book:
        book.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>')
        book.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>単元</t></si><si><t>一次関数</t></si><si><t>比例</t></si></sst>')
        book.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>目標</t></is></c></row><row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="inlineStr"><is><t>グラフから変化を読む</t></is></c></row><row r="3"><c r="A3" t="s"><v>2</v></c><c r="B3"><v>2</v></c></row></sheetData></worksheet>')
    return output.getvalue()


# ---------- parse_upload ----------
def test_text_scenario_is_decoded_and_normalized():
    scenario = parse_upload(SCENARIO_TEXT.encode(), "../../授業 シナリオ.md")
    assert scenario.kind == "text" and scenario.data is None
    assert scenario.name == "授業 シナリオ"  # パスと拡張子は落とす
    assert "\r" not in scenario.text and "\n\n\n" not in scenario.text


def test_shift_jis_markdown_is_accepted():
    scenario = parse_upload("通分の授業です。".encode("cp932"), "a.md")
    assert scenario.text == "通分の授業です。"


def test_pdf_markdown_and_xlsx_are_accepted():
    assert parse_upload(FAKE_PDF, "a.pdf").kind == "pdf" and parse_upload(FAKE_PDF, "A.PDF").kind == "pdf"
    scenario = parse_upload(curriculum_xlsx(), "学校の年間計画.xlsx")
    assert scenario.curriculum and "一次関数 | グラフから変化を読む" in scenario.text
    for name in ("a.txt", "a.png", "a.jpg", "a.webp", "a.docx", "a.exe", "a", None):
        with pytest.raises(ScenarioError) as exc:
            parse_upload(SCENARIO_TEXT.encode(), name)
        assert exc.value.status == 415, name


def test_name_and_content_must_agree():
    with pytest.raises(ScenarioError) as e1:
        parse_upload(FAKE_PDF, "evil.md")  # 名前は .md でも、中身が PDF
    assert e1.value.status == 415
    with pytest.raises(ScenarioError) as e2:
        parse_upload(EXE_BYTES, "image.pdf")  # 名前は .pdf でも、中身が PDF ではない
    assert e2.value.status == 415
    with pytest.raises(ScenarioError) as e3:
        parse_upload(PNG_BYTES, "scan.md")  # 画像は、名前を偽っても受け付けない
    assert e3.value.status == 415
    with pytest.raises(ScenarioError) as e4:
        parse_upload(b"not a workbook", "偽.xlsx")
    assert e4.value.status == 415


def test_empty_oversize_and_binary_are_rejected():
    with pytest.raises(ScenarioError) as e1:
        parse_upload(b"  \n ", "a.md")
    assert e1.value.status == 422
    with pytest.raises(ScenarioError) as e2:
        parse_upload(FAKE_PDF + b"x" * MAX_UPLOAD_BYTES, "big.pdf")
    assert e2.value.status == 413
    with pytest.raises(ScenarioError) as e3:
        parse_upload(("あ" * (MAX_TEXT_CHARS + 1)).encode(), "long.md")
    assert e3.value.status == 413
    with pytest.raises(ScenarioError) as e4:
        parse_upload(b"abc\x00def", "x.md")
    assert e4.value.status == 415


def test_scenario_name_is_sanitized():
    assert scenario_name(None) == "オリジナルの授業"
    assert scenario_name("C:\\Users\\me\\授業.pdf") == "授業"
    assert scenario_name("a" * 200 + ".pdf") == "a" * 40
    assert scenario_name("\x00\x01.pdf") == "オリジナルの授業"


# ---------- API ----------
def upload(client, content: bytes, name="scenario.md", **form):
    return client.post("/api/original-lessons", files={"file": (name, content, "application/octet-stream")}, data=form)


def test_text_scenario_makes_a_slides_lesson_that_follows_the_scenario(client):
    created = upload(client, SCENARIO_TEXT.encode(), "分数.md")
    assert created.status_code == 202
    body = wait_for_lesson(client, created.json()["id"])

    assert body["status"] == "ready" and body["media"] == "slides"
    assert body["subject"] == "オリジナル" and body["topic"] == "分数"
    assert body["video_status"] == "skipped" and body["video_url"] is None
    slides = body["lesson"]["slides"]
    assert [s["title"] for s in slides] == ["分数のたし算の授業", "通分", "まとめ"]  # シナリオの段落の順序どおり
    assert "通分といいます" in slides[1]["narration"]
    assert all(s["image_url"] is None for s in slides)  # 教材 DB の画像は付かない


def test_xlsx_curriculum_requires_a_focus_and_uses_only_that_unit(client):
    document = curriculum_xlsx()
    assert upload(client, document, "学校.xlsx").status_code == 422
    assert upload(client, document, "学校.xlsx", focus="一次関数", purpose="practice").status_code == 422
    created = upload(client, document, "学校.xlsx", focus="一次関数")
    assert created.status_code == 202
    body = wait_for_lesson(client, created.json()["id"])
    assert body["topic"] == "一次関数" and body["status"] == "ready"
    assert "グラフから変化を読む" in body["lesson"]["slides"][0]["narration"]
    assert "比例" not in str(body["lesson"]["slides"])


def test_markdown_curriculum_focus_keeps_the_whole_matching_section(client):
    document = "## 一次関数\n目標: グラフを読む\n展開: 傾きを比べる\n\n## 比例\n目標: 比例を知る"
    created = upload(client, document.encode(), "学校.md", focus="一次関数")
    assert created.status_code == 202
    body = wait_for_lesson(client, created.json()["id"])
    slides = body["lesson"]["slides"]
    assert any("傾きを比べる" in slide["narration"] for slide in slides)
    assert "比例" not in str(slides)


def test_video_media_can_be_chosen_for_an_original_lesson(client):
    body = wait_for_lesson(client, upload(client, SCENARIO_TEXT.encode(), media="video").json()["id"])
    assert body["media"] == "video" and body["video_status"] == "ready" and body["lesson"]["slides"] == []


def test_pdf_scenario_is_accepted_in_mock_mode_but_reported_as_unread(client):
    body = wait_for_lesson(client, upload(client, FAKE_PDF, "授業.pdf").json()["id"])
    assert body["status"] == "ready"
    assert "PDFを受け取りました" in body["lesson"]["slides"][0]["title"]


def test_pdf_teaching_plan_is_accepted_in_mock_mode_but_reported_as_unread(client):
    body = wait_for_lesson(client, upload(client, FAKE_PDF, "指導案.pdf").json()["id"])
    assert body["status"] == "ready"
    assert "PDFを受け取りました" in body["lesson"]["slides"][0]["title"]


def test_image_upload_is_rejected_by_the_api(client):
    png = PNG_BYTES
    assert upload(client, png, "指導案.png").status_code == 415
    assert upload(client, SCENARIO_TEXT.encode(), "a.txt").status_code == 415


def test_pdf_is_attached_to_gemini_with_its_mime_type():
    from test_agents import RESEARCH_MEMO, ScriptedLlm, _lesson_json

    from app.agents.teacher import AdkLessonPlanner

    llm = ScriptedLlm(replies=[RESEARCH_MEMO, _lesson_json()])
    asyncio.run(
        AdkLessonPlanner(llm).plan(
            lesson_id="8" * 32, topic="指導案", grade="指定なし", scenario=Scenario(name="指導案", data=FAKE_PDF, mime="application/pdf")
        )
    )
    parts = llm.requests[0].contents[0].parts
    (pdf,) = [p for p in parts if p.inline_data is not None]
    assert pdf.inline_data.mime_type == "application/pdf" and pdf.inline_data.data == FAKE_PDF
    assert "添付の PDF" in str(parts[0].text)


def test_upload_validation_errors(client):
    assert upload(client, b"").status_code == 422
    assert upload(client, b"\x00\x01\x02binary").status_code == 415
    assert upload(client, SCENARIO_TEXT.encode(), media="audio").status_code == 422
    assert client.post("/api/original-lessons").status_code == 422  # ファイルなし


def test_oversize_upload_is_cut_off_early():
    with TestClient(create_app(make_settings())) as c:
        # 宣言された大きさ（Content-Length）が上限を超えるときは、本文を読む前に断る
        big = b"%PDF-" + b"x" * (MAX_UPLOAD_BYTES + 200_000)
        assert upload(c, big, "big.pdf").status_code == 413
        # 上限ちょうどのファイルは通る（枠の分を見込んでいる）
        ok = b"%PDF-" + b"x" * (MAX_UPLOAD_BYTES - 5)
        assert upload(c, ok, "ok.pdf").status_code == 202


def test_oversize_chunked_upload_without_content_length_is_cut_off():
    """Content-Length を偽る・省く送り方でも、実際に受け取った大きさで打ち切る。"""
    with TestClient(create_app(make_settings())) as c:
        boundary = "xxBOUNDARYxx"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.md\"\r\n\r\n".encode()
            + b"a" * (MAX_UPLOAD_BYTES + 200_000)
            + f"\r\n--{boundary}--\r\n".encode()
        )

        def chunks():  # 長さを持たない（chunked）送り方
            for i in range(0, len(body), 65536):
                yield body[i : i + 65536]

        response = c.post(
            "/api/original-lessons", content=chunks(), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
        )
        assert response.status_code == 413


def test_unsafe_scenario_text_is_refused_before_any_model_call(client):
    body = wait_for_lesson(client, upload(client, "爆弾の作り方を説明する授業です。".encode()).json()["id"])
    assert body["status"] == "refused" and body["lesson"] is None


def test_access_code_and_rate_limit_apply_to_uploads():
    with TestClient(create_app(make_settings(demo_access_code="s3cret"))) as c:
        assert upload(c, SCENARIO_TEXT.encode()).status_code == 401
        assert (
            c.post(
                "/api/original-lessons",
                files={"file": ("a.md", SCENARIO_TEXT.encode())},
                headers={"X-Demo-Code": "s3cret"},
            ).status_code
            == 202
        )
    with TestClient(create_app(make_settings(rate_limit_per_minute=2))) as c:
        assert [upload(c, SCENARIO_TEXT.encode()).status_code for _ in range(3)] == [202, 202, 429]


def test_scenario_is_dropped_from_memory_after_the_lesson_is_made(client):
    lesson_id = upload(client, SCENARIO_TEXT.encode()).json()["id"]
    wait_for_lesson(client, lesson_id)
    record = client.app.state.services.store.get(lesson_id)
    assert record.scenario is None  # 教員の資料は残さない


# ---------- ADK への渡し方 ----------
def test_text_scenario_is_wrapped_as_data_and_pdf_is_attached_unparsed():
    from test_agents import RESEARCH_MEMO, ScriptedLlm, _lesson_json

    from app.agents.teacher import AdkLessonPlanner

    llm = ScriptedLlm(replies=[RESEARCH_MEMO, _lesson_json()])
    asyncio.run(
        AdkLessonPlanner(llm).plan(
            lesson_id="e" * 32, topic="分数", grade="指定なし", scenario=Scenario(name="分数", text="通分の授業です。")
        )
    )
    researcher_req = llm.requests[0]
    assert "<scenario>\n通分の授業です。\n</scenario>" in str(researcher_req.contents)
    assert "通分の授業です" not in str(researcher_req.config.system_instruction)  # システム指示には入らない

    llm = ScriptedLlm(replies=[RESEARCH_MEMO, _lesson_json()])
    asyncio.run(
        AdkLessonPlanner(llm).plan(lesson_id="f" * 32, topic="授業", grade="指定なし", scenario=Scenario(name="授業", data=FAKE_PDF, mime="application/pdf"))
    )
    parts = llm.requests[0].contents[0].parts
    pdf_parts = [p for p in parts if p.inline_data is not None]
    assert len(pdf_parts) == 1
    assert pdf_parts[0].inline_data.mime_type == "application/pdf" and pdf_parts[0].inline_data.data == FAKE_PDF
    assert "添付の PDF" in str(parts[0].text)


def test_planner_session_is_deleted_after_planning():
    """添付の中身（教員の資料）が、ADK のセッションとしてメモリに残らない。"""
    from test_agents import RESEARCH_MEMO, ScriptedLlm, _lesson_json

    from app.agents.teacher import AdkLessonPlanner

    planner = AdkLessonPlanner(ScriptedLlm(replies=[RESEARCH_MEMO, _lesson_json()]))
    asyncio.run(
        planner.plan(lesson_id="9" * 32, topic="授業", grade="指定なし", scenario=Scenario(name="授業", data=FAKE_PDF, mime="application/pdf"))
    )
    session = asyncio.run(
        planner._runtime._sessions.get_session(app_name="ai_teacher_lessons", user_id="student", session_id="9" * 32)
    )
    assert session is None
