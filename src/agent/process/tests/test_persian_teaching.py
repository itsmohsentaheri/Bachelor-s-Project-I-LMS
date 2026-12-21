import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from knowledge_graph.language import set_document_language
from process.stages import onboarding, book_questions
from process.stages.stage_02_adaptive_teaching import chapter_analyzer, config, planner, teacher


def test_persian_onboarding_questions_and_fallbacks():
    set_document_language("fa")
    try:
        complete = lambda *_: json.dumps({"reply": "کدام فصل را بهتر می‌شناسید؟", "done": False})
        assert onboarding.start({}, complete)["reply"] == "کدام فصل را بهتر می‌شناسید؟"
        assert onboarding.reply({}, [{"role": "user", "content": "مبتدی هستم"}], complete)["reply"] == "کدام فصل را بهتر می‌شناسید؟"
        assert onboarding.start({}, lambda *_: "")["reply"].endswith("؟")
        assert onboarding._wants_to_stop("دیگر سؤالی ندارم")
        graph = {"topics": [{"node_id": "a", "title": "الف", "topic": "فصل"},
                            {"node_id": "b", "title": "ب", "topic": "فصل"}]}
        plan = onboarding.explicit_prefix_plan(graph, [{"role": "user", "content": "فقط ۱ اتم اول"}])
        assert plan["chapters"][0]["atom_ids"] == ["a"]
    finally:
        set_document_language(None)


def test_persian_book_questions():
    questions = book_questions.find_book_questions("تمرین‌ها ۱. چه تفاوتی میان سوئیچ و روتر وجود دارد؟ ۲. پروتکل شبکه را توضیح دهید.")
    assert "چه تفاوتی میان سوئیچ و روتر وجود دارد؟" in questions
    assert any("پروتکل شبکه" in question for question in questions)


def test_persian_profile_and_prompt():
    assert "شبکه" in chapter_analyzer._goal_tokens({"goals": ["یادگیری شبکه"]})
    assert chapter_analyzer._prior_mastery({"prior_knowledge": "سطح پیشرفته"}, config.CONFIG)[1] == "profile_prior"
    assert planner._parse_minutes("هفته‌ای ۵ ساعت") == 300
    set_document_language("fa")
    try:
        system, user, _ = teacher.build_unit_prompt("درس", "فصل", {"unit_id": "u", "teaching_depth": "standard"},
            [{"node_id": "a", "title": "شبکه", "source": "متن کتاب", "pages": [2]}], [], {})
        data = json.loads(user)
        assert "فارسی" in system
        assert "مقدمه و اهمیت موضوع" in data["required_content_structure"]
        assert data["derived_sources"][0]["ref"] == "صفحه 2"
    finally:
        set_document_language(None)
