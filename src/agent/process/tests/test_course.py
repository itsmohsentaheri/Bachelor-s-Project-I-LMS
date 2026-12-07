"""Course progression checks without external graph, database, or model services."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / "gen_graph"),
                str(Path(__file__).resolve().parents[3] / "backend" / "server")]

from process.stages import stage_02_03_course as course


class CourseTest(unittest.TestCase):
  def test_atom_requires_teaching_and_passing_agent_test(self):
    graph = {"course": "Example", "topics": [
        {"node_id": "atom-1", "title": "One", "learning_objective": "Understand one"},
        {"node_id": "atom-2", "title": "Two", "learning_objective": "Understand two"}]}
    questions = [{"question": f"Question {i}", "options": {k: k for k in "ABCD"},
                  "answer": "A", "explanation": "Because A"} for i in range(3)]
    with tempfile.TemporaryDirectory() as directory, \
         patch.dict(os.environ, {"BACHELOR_PROJECT_DIR": directory}), \
         patch.object(course, "_load_graph", return_value=graph), \
         patch.object(course, "_source", return_value="[Page 1] Source passage"), \
         patch.object(course, "update_user_path"), \
         patch.object(course, "_complete", side_effect=lambda system, *_: json.dumps({"questions": questions})
                      if "assessment agent" in system else "A lesson [Page 1]"):
        document_id, chat_id = "a" * 64, "chat-12345"
        self.assertFalse(course.read(document_id, chat_id)["opening_complete"])
        with self.assertRaises(ValueError):
            course.teach(document_id, chat_id, "atom-1")
        course.mark_quiz(document_id, chat_id, False)
        course.teach(document_id, chat_id, "atom-1")
        public_test = course.test(document_id, chat_id, "atom-1")["atoms"][0]["test"]
        self.assertNotIn("answer", public_test["questions"][0])
        result = course.submit(document_id, chat_id, "atom-1", public_test["id"], ["B", "B", "B"])
        self.assertEqual(result["atoms"][0]["status"], "needs_review")
        self.assertFalse(result["ready_for_final"])
        test_id = course.test(document_id, chat_id, "atom-1")["atoms"][0]["test"]["id"]
        self.assertEqual(course.submit(document_id, chat_id, "atom-1", test_id, ["A"] * 3)["atoms"][0]["status"], "complete")
        course.teach(document_id, chat_id, "atom-2")
        test_id = course.test(document_id, chat_id, "atom-2")["atoms"][1]["test"]["id"]
        self.assertTrue(course.submit(document_id, chat_id, "atom-2", test_id, ["A"] * 3)["ready_for_final"])
        self.assertEqual(course.read(document_id, chat_id)["atoms"][0]["attempts"], 2)


if __name__ == "__main__":
    unittest.main()
