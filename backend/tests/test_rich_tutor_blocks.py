"""Rich tutor response blocks must stay grounded and safe to render."""

from app.services.learning_blocks import blocks_from_answer


SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">'
    '<line x1="5" y1="30" x2="95" y2="10" stroke="#2563eb"/>'
    '<text x="5" y="38">زمان</text></svg>'
)


def test_answer_keeps_latex_and_extracts_safe_svg_mermaid_and_server_citations():
    answer = (
        "برای محاسبه از رابطهٔ زیر استفاده می‌کنیم:\n\n"
        "$$v = \\frac{\\Delta x}{\\Delta t}$$\n\n"
        "```svg\n" + SVG + "\n```\n\n"
        "```mermaid\ngraph TD\nA[جابه‌جایی] --> B[سرعت]\n```"
    )
    sources = [{"citation": "فیزیک ۳، فصل ۱، صفحهٔ ۱۲", "book_title": "فیزیک ۳", "printed_page_number": 12}]

    blocks = blocks_from_answer(answer, sources)
    types = [block.type for block in blocks]

    assert types == ["text_markdown", "diagram_svg", "diagram_mermaid", "citation_ref"]
    assert "$$v = \\frac{\\Delta x}{\\Delta t}$$" in blocks[0].content
    assert "```svg" not in blocks[0].content and "```mermaid" not in blocks[0].content
    assert "<line" in blocks[1].content and "زمان" in blocks[1].content
    assert blocks[1].metadata["caption"]
    assert "A[جابه‌جایی] --> B[سرعت]" in blocks[2].content
    assert blocks[3].content == sources[0]["citation"]


def test_unsafe_svg_and_unsupported_mermaid_are_not_exposed_as_raw_code():
    bad_svg = '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    bad_mermaid = 'graph TD\nA-->B\nclick A "javascript:alert(1)"'
    blocks = blocks_from_answer(
        f"```svg\n{bad_svg}\n```\n```mermaid\n{bad_mermaid}\n```",
        [],
    )

    assert [block.type for block in blocks] == ["callout_tip", "callout_tip"]
    assert all("script" not in block.content and "javascript:" not in block.content for block in blocks)
    assert all("نمایش داده نشد" in block.content for block in blocks)


def test_nonvisual_answer_stays_in_one_markdown_block():
    blocks = blocks_from_answer("پاسخ با فرمول $F=ma$.", [])

    assert len(blocks) == 1
    assert blocks[0].type == "text_markdown"
    assert "$F=ma$" in blocks[0].content
