import unittest

from ocaml_agent.job_tags import derive_tags, find_languages


class JobTagTests(unittest.TestCase):
    def test_tags_are_the_languages_of_the_work(self):
        for title, description, expected in (
            ("OCaml compiler engineer", "Build static analysis tools.", ["OCaml"]),
            ("Backend engineer", "You will write Haskell every day.", ["Haskell"]),
            ("Software engineer", "Build web services.", []),
            ("Compiler engineer", "Work on LLVM and formal verification.", []),
            ("Proof engineer", "Write proofs in Isabelle.", []),
        ):
            with self.subTest(title=title):
                self.assertEqual(derive_tags(title, description), expected)

    def test_each_job_gets_its_own_answer_in_order(self):
        jobs = [
            {"title": "Engineer", "description": "Line one.\nWe write F#.", "source": "A"},
            {"title": "Engineer", "description": None, "source": None},
            {"title": "Engineer", "description": "Python, Java, Go or Scala.", "source": "A"},
        ]
        self.assertEqual(find_languages(jobs), [
            {"languages": ["F#"], "clear": True},
            {"languages": [], "clear": False},
            {"languages": ["Scala"], "clear": False},
        ])
        self.assertEqual(find_languages([]), [])
