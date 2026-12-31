"""Durable, chat- and document-scoped learner activity journal."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path


def _directory() -> Path:
    return Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[4]))


def _connect():
    directory = _directory() / ".local_data"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "learning_history.sqlite3"
    connection = sqlite3.connect(path, timeout=10)
    os.chmod(path, 0o600)
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("""CREATE TABLE IF NOT EXISTS learning_activity (
        id INTEGER PRIMARY KEY, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        chat_id TEXT NOT NULL, document_id TEXT NOT NULL, action TEXT NOT NULL,
        status TEXT NOT NULL, request TEXT NOT NULL, context TEXT NOT NULL,
        response TEXT, error TEXT)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS chat_conversation (
        chat_id TEXT NOT NULL, document_id TEXT NOT NULL,
        PRIMARY KEY (chat_id, document_id))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS chat_message (
        id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL, document_id TEXT NOT NULL,
        message_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
        node_id TEXT, unit_id TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        UNIQUE (chat_id, document_id, message_id, role))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS chat_history_cutoff (
        chat_id TEXT NOT NULL, document_id TEXT NOT NULL, activity_id INTEGER NOT NULL,
        PRIMARY KEY (chat_id, document_id))""")
    return connection


def conversation(chat_id, document_id, legacy=None):
    with _connect() as connection:
        connection.execute('BEGIN IMMEDIATE')
        created = connection.execute('INSERT OR IGNORE INTO chat_conversation VALUES (?, ?)',
                                     (chat_id, document_id)).rowcount
        if created and isinstance(legacy, list):
            for index, message in enumerate(legacy):
                if (isinstance(message, dict) and message.get('kind') != 'course_lesson' and message.get('role') in ('user', 'assistant')
                        and isinstance(message.get('content'), str) and message['content'].strip()):
                    connection.execute('INSERT INTO chat_message (chat_id, document_id, message_id, role, content) VALUES (?, ?, ?, ?, ?)',
                                       (chat_id, document_id, f'legacy-{index}', message['role'], message['content'][:6000]))
        rows = connection.execute('SELECT role, content, message_id, node_id, unit_id, created_at FROM chat_message WHERE chat_id = ? AND document_id = ? ORDER BY id',
                                  (chat_id, document_id)).fetchall()
        activity_ids = {int(activity_id) for _, _, message_id, _, _, _ in rows
                        if (match := re.fullmatch(r'(?:unit-question-(\d+)-\d+|chapter-result-pass-(\d+))', message_id))
                        for activity_id in [match.group(1) or match.group(2)]}
        activities = {}
        if activity_ids:
            placeholders = ','.join('?' for _ in activity_ids)
            records = connection.execute(f'SELECT id, context FROM learning_activity WHERE chat_id = ? AND document_id = ? AND action IN (?, ?) AND status = ? AND id IN ({placeholders})',
                                         (chat_id, document_id, 'unit_submit', 'chapter_submit', 'completed', *activity_ids)).fetchall()
            activities = {activity_id: json.loads(context) for activity_id, context in records}
        cutoff = connection.execute('SELECT activity_id FROM chat_history_cutoff WHERE chat_id = ? AND document_id = ?',
                                    (chat_id, document_id)).fetchone()
        lessons = connection.execute("SELECT id, created_at, action, request, context, response FROM learning_activity "
                                     "WHERE chat_id = ? AND document_id = ? AND id > ? AND status = 'completed' "
                                     "AND action IN ('teach', 'teach_unit', 'interactive_start', 'interactive_continue') ORDER BY id",
                                     (chat_id, document_id, cutoff[0] if cutoff else 0)).fetchall()
    events = []
    combined_answers = set()
    for row_index, (role, content, message_id, node_id, unit_id, created_at) in enumerate(rows):
        if message_id in combined_answers and role == 'user':
            continue
        message = {'role': role, 'content': content}
        match = re.fullmatch(r'unit-question-(\d+)-(\d+)', message_id) if role == 'assistant' else None
        if match:
            activity_id, index = map(int, match.groups())
            answers = activities.get(activity_id, {}).get('question_answers', [])
            if index < len(answers) and isinstance(answers[index].get('question'), dict):
                item = answers[index]
                question = item['question']
                selected = str(item.get('user_answer') or '')
                message.update({'kind': 'unit_test_question', 'assessment_id': activity_id, 'question_index': index,
                                'question': {key: question[key] for key in ('question', 'type', 'options', 'origin') if key in question},
                                'selected': selected})
                message['content'] += f"\n\nLearner's answer: {selected}"
                combined_answers.add(f'unit-answer-{activity_id}-{index}')
        if message_id.startswith(('unit-result-pass-', 'unit-result-fail-')):
            message.update({'kind': 'unit_test_result', 'passed': message_id.startswith('unit-result-pass-'),
                            'node_id': node_id, 'unit_id': unit_id})
        chapter_match = re.fullmatch(r'chapter-result-pass-(\d+)', message_id)
        if chapter_match:
            message.update({'kind': 'chapter_test_result',
                            'chapter_title': activities.get(int(chapter_match.group(1)), {}).get('chapter')})
        events.append((created_at, 1, row_index, message))
    seen_sections = set()
    for activity_id, created_at, action, raw_request, raw_context, raw_response in lessons:
        request = json.loads(raw_request)
        result = json.loads(raw_response or '{}').get('result') or {}
        chapter = next((item for item in result.get('chapters') or []
                        if any(unit.get('unit_id') == request.get('unit_id') for unit in item.get('units') or [])), None)
        unit = next((item for chapter in result.get('chapters') or [] for item in chapter.get('units') or []
                     if item.get('unit_id') == request.get('unit_id')), None)
        if action == 'teach':
            atom = next((item for item in result.get('atoms') or [] if item.get('node_id') == request.get('node_id')), None)
            unit = {'unit_id': atom.get('unit_id') or atom['node_id'], 'atom_ids': [atom['node_id']],
                    'lesson': atom.get('lesson')} if atom else None
        if not unit:
            continue
        interactive = unit.get('interactive') if action.startswith('interactive_') else None
        if interactive:
            section = interactive.get('section')
            key = (unit['unit_id'], interactive.get('session_id'), interactive.get('section_index'))
            previous = json.loads(raw_context).get('interactive') or {}
            if not section or key in seen_sections or (action == 'interactive_continue' and
                    previous.get('session_id') == interactive.get('session_id') and
                    previous.get('section_index') == interactive.get('section_index')):
                continue
            seen_sections.add(key)
            lesson = {'teaching_language': interactive.get('language'), 'sections': [section]}
            atom_ids = section.get('atom_ids') or []
        else:
            lesson = unit.get('lesson') if action in ('teach', 'teach_unit') else None
            atom_ids = unit.get('atom_ids') or []
        if not lesson:
            continue
        atoms = [{key: atom.get(key) for key in ('node_id', 'title', 'related_resources')}
                 for atom in result.get('atoms') or [] if atom.get('node_id') in atom_ids]
        message = {'role': 'assistant', 'kind': 'course_lesson', 'unit_id': unit['unit_id'],
                   'lesson': lesson, 'atoms': atoms, 'content': json.dumps(lesson, ensure_ascii=False),
                   'lesson_mode': 'interactive' if interactive else 'standard',
                   'lesson_scope': 'atom' if action == 'teach' else 'unit',
                   'node_id': request.get('node_id') or (atom_ids[0] if atom_ids else None),
                   'chapter_title': chapter.get('title') if chapter else request.get('chapter'),
                   'unit_state': {key: unit.get(key) for key in ('status', 'assessment', 'assessment_score')}}
        if interactive:
            message.update({'session_id': interactive.get('session_id'), 'section_index': interactive.get('section_index'),
                            'section_count': interactive.get('section_count')})
        events.append((created_at, 0, activity_id, message))
    events.sort(key=lambda event: event[:3])
    return [event[3] for event in events]


def append_message(chat_id, document_id, message_id, role, content, node_id=None, unit_id=None):
    with _connect() as connection:
        connection.execute('INSERT OR IGNORE INTO chat_conversation VALUES (?, ?)', (chat_id, document_id))
        connection.execute('INSERT OR IGNORE INTO chat_message (chat_id, document_id, message_id, role, content, node_id, unit_id) VALUES (?, ?, ?, ?, ?, ?, ?)',
                           (chat_id, document_id, message_id, role, content, node_id, unit_id))


def clear_conversation(chat_id, document_id):
    with _connect() as connection:
        connection.execute('INSERT OR IGNORE INTO chat_conversation VALUES (?, ?)', (chat_id, document_id))
        connection.execute('DELETE FROM chat_message WHERE chat_id = ? AND document_id = ?', (chat_id, document_id))
        connection.execute('INSERT OR REPLACE INTO chat_history_cutoff VALUES (?, ?, COALESCE((SELECT MAX(id) FROM learning_activity WHERE chat_id = ? AND document_id = ?), 0))',
                           (chat_id, document_id, chat_id, document_id))


def _search_pattern(query, offset, limit):
    if not isinstance(query, str) or len(query) > 200:
        raise ValueError('Search text must be at most 200 characters.')
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError('Offset must be a non-negative integer.')
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 50:
        raise ValueError('Limit must be between 1 and 50.')
    return '%' + query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


def search_conversation(chat_id, document_id, query='', offset=0, limit=20):
    pattern = _search_pattern(query, offset, limit)
    with _connect() as connection:
        rows = connection.execute("SELECT role, content, node_id, unit_id, created_at FROM chat_message "
                                  "WHERE chat_id = ? AND document_id = ? AND content LIKE ? ESCAPE '\\' "
                                  "ORDER BY id DESC LIMIT ? OFFSET ?",
                                  (chat_id, document_id, pattern, limit + 1, offset)).fetchall()
    return {'messages': [dict(zip(('role', 'content', 'node_id', 'unit_id', 'created_at'), row))
                         for row in rows[:limit]],
            'next_offset': offset + limit if len(rows) > limit else None}


def search_teaching_conversation(chat_id, document_id, query='', offset=0, limit=20):
    pattern = _search_pattern(query, offset, limit)
    with _connect() as connection:
        rows = connection.execute(
            "SELECT created_at, action, request, context, response FROM learning_activity "
            "WHERE chat_id = ? AND document_id = ? AND status = 'completed' "
            "AND action IN ('onboarding_start', 'onboarding_reply', 'onboarding_build', "
            "'teach', 'teach_unit', 'interactive_start', 'interactive_answer', 'interactive_clarify', 'interactive_continue') "
            "AND (request LIKE ? ESCAPE '\\' OR response LIKE ? ESCAPE '\\') "
            "ORDER BY id DESC LIMIT ? OFFSET ?",
            (chat_id, document_id, pattern, pattern, limit + 1, offset)).fetchall()
    activities = []
    for created, action, raw_request, raw_context, raw_response in rows[:limit]:
        request = json.loads(raw_request)
        context = json.loads(raw_context)
        result = (json.loads(raw_response or '{}').get('result') or {})
        assistant = None
        if action.startswith('onboarding_'):
            messages = (result.get('onboarding') or {}).get('messages') or []
            if messages and messages[-1].get('role') == 'assistant':
                assistant = messages[-1].get('content')
        elif action == 'teach':
            atom = next((item for item in result.get('atoms') or [] if item.get('node_id') == request.get('node_id')), None)
            assistant = atom.get('lesson') if atom else None
        else:
            for chapter in result.get('chapters') or []:
                unit = next((item for item in chapter.get('units') or []
                             if item.get('unit_id') == request.get('unit_id')), None)
                if unit:
                    assistant = unit.get('lesson') if action == 'teach_unit' else unit.get('interactive')
                    break
        activities.append({'created_at': created, 'action': action, 'node_id': request.get('node_id'),
                           'unit_id': request.get('unit_id'), 'user': request.get('answer') or request.get('message'),
                           'question': (context.get('interactive') or {}).get('question'), 'assistant': assistant})
    return {'activities': activities, 'next_offset': offset + limit if len(rows) > limit else None}


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def context_for(request, response=None):
    base = _directory() / ".agent_chats" / request["chat_id"] / "documents" / request["document_id"]
    state = _read_json(base / "course.json")
    context = {key: request[key] for key in ("chapter", "node_id", "unit_id", "test_id", "quiz_id", "question_id", "session_id") if request.get(key)}
    node_id = request.get("node_id")
    chapter = request.get("chapter")
    unit_id = request.get("unit_id")
    if node_id:
        context["atom"] = (state.get("atoms") or {}).get(node_id, {})
    if chapter:
        context["chapter_state"] = (state.get("chapters") or {}).get(chapter, {})
    if unit_id:
        unit_state = (state.get("teaching_units") or {}).get(unit_id, {})
        if request.get("action") == "unit_submit":
            context["test"] = unit_state.get("assessment")
        session = unit_state.get("interactive") or {}
        context["interactive"] = {key: session.get(key) for key in ("section", "section_index", "question", "hint", "session_id")}
        for title, plan in (state.get("teaching_plans") or {}).items():
            unit = next((item for item in plan.get("units", []) if item.get("unit_id") == unit_id), None)
            if unit:
                context["unit"] = unit
                context.setdefault("chapter", title)
                break
    quiz_id = request.get("quiz_id") or (response or {}).get("quiz_id")
    if isinstance(quiz_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{12,80}", quiz_id):
        context["quiz"] = _read_json(base / f"quiz-{quiz_id}.json")
    action = request.get("action", "")
    test = None
    if action in ("quiz_submit", "final_quiz_submit"):
        test = context.get("quiz")
    elif action in ("atom_submit", "socratic_reply"):
        test = context.get("atom", {}).get("test")
    elif action == "unit_submit":
        test = context.get("test")
    elif action in ("chapter_submit", "placement_submit", "placement_nodes_submit"):
        chapter_state = context.get("chapter_state", {})
        test = (chapter_state.get("quiz") if action == "chapter_submit" else
                chapter_state.get("placement") if action == "placement_submit" else
                (chapter_state.get("node_placement") or {}).get("test"))
        if action == "placement_nodes_submit":
            context["node_id"] = (chapter_state.get("node_placement") or {}).get("node_id")
    if test and isinstance(request.get("answers"), list):
        context["question_answers"] = [
            {"question": question, "user_answer": answer}
            for question, answer in zip(test.get("questions", []), request["answers"])
        ]
    elif action == "socratic_reply" and test:
        questions = test.get("questions") or []
        index = test.get("question_index", 0)
        if isinstance(index, int) and 0 <= index < len(questions):
            context["question_answer"] = {"question": questions[index], "phase": test.get("phase"),
                                          "probe": test.get("probe"), "user_answer": request.get("answer")}
    elif action in ("interactive_answer", "interactive_clarify"):
        context["question_answer"] = {"question": context.get("interactive", {}).get("question"),
                                      "user_answer": request.get("answer")}
    return context


def begin(request):
    action = request.get("action") or "chat"
    context = context_for(request)
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO learning_activity (chat_id, document_id, action, status, request, context) VALUES (?, ?, ?, 'started', ?, ?)",
            (request["chat_id"], request["document_id"], action,
             json.dumps(request, ensure_ascii=False), json.dumps(context, ensure_ascii=False)))
        return cursor.lastrowid


def finish(activity_id, request, response=None, error=None):
    context = context_for(request, response) if error is None else {}
    with _connect() as connection:
        connection.execute("UPDATE learning_activity SET status = ?, response = ?, error = ? WHERE id = ?",
                           ("failed" if error else "completed",
                            json.dumps({"result": response, "context_after": context}, ensure_ascii=False) if response is not None else None,
                            str(error) if error else None, activity_id))
        if not error and request.get("action") in ASSESSMENT_ACTIONS:
            if request.get("action") == "unit_submit":
                _record_unit_test(connection, activity_id, request, response)
            elif request.get("action") == "chapter_submit":
                _record_chapter_success(connection, activity_id, request, response)
            _write_progress(connection, request["chat_id"], request["document_id"])


def _record_unit_test(connection, activity_id, request, response):
    result = (response or {}).get('result') or {}
    if not isinstance(result.get('passed'), bool):
        return
    row = connection.execute('SELECT context FROM learning_activity WHERE id = ?', (activity_id,)).fetchone()
    answers = json.loads(row[0]).get('question_answers', []) if row else []
    persian = request.get('language') == 'fa'
    chat_id, document_id = request['chat_id'], request['document_id']
    connection.execute('INSERT OR IGNORE INTO chat_conversation VALUES (?, ?)', (chat_id, document_id))

    def append(message_id, role, content):
        connection.execute('INSERT OR IGNORE INTO chat_message (chat_id, document_id, message_id, role, content, node_id, unit_id) VALUES (?, ?, ?, ?, ?, ?, ?)',
                           (chat_id, document_id, message_id, role, content, request.get('node_id'), request.get('unit_id')))

    for index, item in enumerate(answers):
        question = item.get('question') or {}
        text = str(question.get('question') or '')
        options = question.get('options') or {}
        if isinstance(options, dict) and options:
            text += '\n\n' + '\n'.join(f'{key}. {value}' for key, value in options.items())
        append(f'unit-question-{activity_id}-{index}', 'assistant', text)
        append(f'unit-answer-{activity_id}-{index}', 'user', str(item.get('user_answer') or ''))
    score = result.get('score', 0)
    if result['passed']:
        content = f'آزمون را با موفقیت گذراندید. نمره: {score}٪.' if persian else f'You passed the test. Score: {score}%.'
    else:
        content = (f'نمره شما {score}٪ است. مطالب درس را مرور کنید و دوباره در آزمون شرکت کنید.' if persian else
                   f'Your score is {score}%. Review the lesson material and retake the test.')
    for index, item in enumerate(result.get('review') or []):
        if not isinstance(item, dict):
            continue
        details = []
        if item.get('answer'):
            label = 'پاسخ درست' if persian else 'Correct answer'
            details.append(f"{label}: {item['answer']}")
        if item.get('explanation'):
            details.append(str(item['explanation']))
        if details:
            content += f"\n\n{index + 1}. " + ' — '.join(details)
    status = 'pass' if result['passed'] else 'fail'
    append(f'unit-result-{status}-{activity_id}', 'assistant', content)


def _record_chapter_success(connection, activity_id, request, response):
    chapters = (response or {}).get('chapters') or []
    chapter_index = next((index for index, chapter in enumerate(chapters)
                          if chapter.get('title') == request.get('chapter')), None)
    if chapter_index is None or not chapters[chapter_index].get('quiz_complete'):
        return
    has_next = chapter_index + 1 < len(chapters)
    if request.get('language') == 'fa':
        content = 'آزمون فصل را با موفقیت گذراندید و بر این فصل مسلط شدید.'
        if has_next:
            content += ' اکنون می‌توانید یادگیری فصل بعد را آغاز کنید.'
    else:
        content = 'You passed the chapter test and mastered this chapter.'
        if has_next:
            content += ' You can now start the next chapter.'
    chat_id, document_id = request['chat_id'], request['document_id']
    connection.execute('INSERT OR IGNORE INTO chat_conversation VALUES (?, ?)', (chat_id, document_id))
    connection.execute('INSERT OR IGNORE INTO chat_message (chat_id, document_id, message_id, role, content) VALUES (?, ?, ?, ?, ?)',
                       (chat_id, document_id, f'chapter-result-pass-{activity_id}', 'assistant', content))


ASSESSMENT_ACTIONS = ("quiz_submit", "final_quiz_submit", "atom_submit", "unit_submit",
                      "chapter_submit", "placement_submit", "placement_nodes_submit", "socratic_reply")


def _write_progress(connection, chat_id, document_id):
    rows = connection.execute(
        "SELECT id, created_at, action, context, response FROM learning_activity "
        "WHERE chat_id = ? AND document_id = ? AND status = 'completed' ORDER BY id",
        (chat_id, document_id)).fetchall()
    attempts = []
    for activity_id, created, action, raw_context, raw_response in rows:
        if action not in ASSESSMENT_ACTIONS or not raw_response:
            continue
        context = json.loads(raw_context)
        response = json.loads(raw_response).get("result") or {}
        result = response.get("result", response)
        if not isinstance(result, dict):
            continue
        review = result.get("review") or []
        score = result.get("score")
        if not isinstance(score, (int, float)) and action == "placement_nodes_submit" and review:
            score = review[0].get("score") if isinstance(review[0], dict) else None
        if not isinstance(score, (int, float)):
            continue
        question_answers = context.get("question_answers") or []
        details = []
        for index, item in enumerate(review):
            if not isinstance(item, dict):
                continue
            question = question_answers[index].get("question", {}) if index < len(question_answers) else {}
            question = question if isinstance(question, dict) else {}
            details.append({"topic": question.get("topic") or context.get("node_id") or context.get("chapter") or "",
                            "node_id": question.get("node_id") or context.get("node_id"),
                            "question": question.get("question") or item.get("question"),
                            "answer": item.get("selected"), "score": item.get("score"),
                            "feedback": item.get("explanation") or item.get("feedback")})
        attempts.append({"id": activity_id, "submitted_at": created, "action": action,
                         "chapter": context.get("chapter"), "node_id": context.get("node_id"),
                         "unit": context.get("unit"), "score": score, "questions": details})
    base = _directory() / ".agent_chats" / chat_id / "documents" / document_id
    base.mkdir(parents=True, exist_ok=True)
    temporary = base / "learning-progress.json.tmp"
    temporary.write_text(json.dumps({"chat_id": chat_id, "document_id": document_id, "attempts": attempts},
                                    ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, base / "learning-progress.json")
