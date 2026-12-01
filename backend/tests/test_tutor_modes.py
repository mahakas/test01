from app.services.tutor_service import build_tutor_messages


def test_solver_and_designer_modes_add_distinct_grounded_instructions():
    solver = build_tutor_messages(
        query="این تمرین را حل کن",
        grade_number=12,
        context="منبع نمونه",
        mode="problem_solver",
    )
    designer = build_tutor_messages(
        query="از این درس سوال بساز",
        grade_number=12,
        context="منبع نمونه",
        mode="question_designer",
    )

    assert "گام‌های کوتاه و سقراطی بشکن" in solver[0]["content"]
    assert "سه سؤال تمرینی" in designer[0]["content"]
    assert "منبع نمونه" in solver[1]["content"]
    assert "منبع نمونه" in designer[1]["content"]


def test_rich_visual_contract_is_added_even_when_a_skill_overrides_the_base_prompt():
    messages = build_tutor_messages(
        query="نمودار این مفهوم را نشان بده",
        grade_number=12,
        context="منبع تأییدشده",
        mode="tutor",
        system_prompt_override="پرامپت مهارت مدیریتی",
    )

    system = messages[0]["content"]
    assert "پرامپت مهارت مدیریتی" in system
    assert "کدبلاک `svg`" in system
    assert "عدد، نقطهٔ داده، مقیاس یا رابطهٔ تازه اختراع نکن" in system
    assert "تو معلم خصوصی فارسیِ دانش‌آموزان ایران هستی" not in system
