import re
import unittest
from collections import Counter

import parse_tex_corpus as parser


class TexCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = parser.parse_all()
        cls.exercises = {exercise["id"]: exercise for exercise in cls.corpus["exercises"]}

    def test_callout_totals_match_source_macros(self):
        source_counts = Counter()
        for section in self.corpus["sections"]:
            source = parser.bs.strip_comments(parser.bs.read(parser.ROOT / section["rel_path"]))
            source_counts.update(re.findall(r"\\(gsqeditor|gsqeditornote|gsqnotice)(?=\s*\{)", source))
        stats = self.corpus["stats"]
        self.assertEqual(stats["editor_notes"], source_counts["gsqeditor"] + source_counts["gsqeditornote"])
        self.assertEqual(stats["notices"], source_counts["gsqnotice"])

    def test_opening_editor_note_keeps_its_continuation(self):
        editors, notices = parser.extract_intro_callouts(
            r"\gsqindentpara{A standalone paragraph.}"
            r"\gsqeditor{Introduction.}\gsqindentpara{Continuation one.}"
            r"\gsqdisp{x=1}\gsqnotice{A warning.}\gsqindentpara{Continuation two.}"
            r"\gsqpart{A}\gsqindentpara{A part opening.}"
        )
        self.assertEqual(len(editors), 1)
        self.assertIn("Continuation one.", editors[0])
        self.assertIn("$$ x=1 $$", editors[0])
        self.assertIn("Continuation two.", editors[0])
        self.assertNotIn("A warning.", editors[0])
        self.assertNotIn("A standalone paragraph.", editors[0])
        self.assertNotIn("A part opening.", editors[0])
        self.assertEqual(notices, ["A warning."])

    def test_revised_conclusion_preserves_ownership_and_reference(self):
        conclusion = next(item for item in self.corpus["conclusions"] if item["id"] == "supp-34")
        self.assertEqual(conclusion["plain_title"], "变限积分阶的估计")
        self.assertEqual(conclusion["after_exercise_id"], "xiti4-3#q-1")
        self.assertIn("supp-34", self.exercises["xiti4-3#q-1"]["attached_conclusions"])
        self.assertIn("supp-21", conclusion["supp_refs"])
        self.assertEqual(len(conclusion["notices"]), 1)

    def test_source_layout_exceptions_preserve_subquestions(self):
        for exercise_id, num, stem_fragment, starred in (
            ("xiti1-3#q-7", "3", "是否存在", False),
            ("xiti4-5#q-2", "4", "x^{11}", True),
            ("xiti4-8#exam-12", "0", "收敛", False),
            ("xiti10-7#q-3", "4", r"\mathrm{ch}2x", True),
        ):
            with self.subTest(exercise_id=exercise_id):
                exercise = self.exercises[exercise_id]
                subitem = next(item for item in exercise["subquestions"] if item["num"] == num)
                self.assertIn(stem_fragment, subitem["stem_tex"])
                self.assertIn(r"\gsqsub{(" + num + ")}", subitem["solution_tex"])
                self.assertEqual(subitem["starred"], starred)
                self.assertEqual(subitem["href"], exercise["href"])
        beta = self.exercises["xiti4-8#exam-12"]
        self.assertEqual(beta["number"], 12)
        self.assertTrue(beta["starred"])
        self.assertEqual(beta["source_macro"], "gsqquestion")
        self.assertEqual(self.exercises["xiti8-2#exam-19"]["source_macro"], "gsqexamquestion")

    def test_unique_items_and_section_membership(self):
        exercise_ids = [item["id"] for item in self.corpus["exercises"]]
        subquestion_ids = [item["id"] for exercise in self.corpus["exercises"] for item in exercise["subquestions"]]
        self.assertEqual(len(exercise_ids) + len(subquestion_ids), len(set(exercise_ids + subquestion_ids)))
        self.assertCountEqual(exercise_ids, [eid for section in self.corpus["sections"] for eid in section["exercise_ids"]])
        self.assertCountEqual(
            [item["id"] for item in self.corpus["conclusions"]],
            [cid for section in self.corpus["sections"] for cid in section["conclusion_ids"]],
        )


if __name__ == "__main__":
    unittest.main()
