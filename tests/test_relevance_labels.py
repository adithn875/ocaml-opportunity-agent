import json
import unittest
from pathlib import Path

from ocaml_agent.job_tags import find_languages

LABELS = json.loads((Path(__file__).parent / "data/relevance_labels.json").read_text())
# Older labels hold only an ID, for scripts/evaluate_relevance.py. These hold the
# sentences of a real listing that decide its label.
EXAMPLES = [label for label in LABELS if "text" in label]


class RelevanceLabelTests(unittest.TestCase):
    def test_languages_of_real_listings(self):
        answers = find_languages([{**label, "description": label["text"]} for label in EXAMPLES])
        for label, answer in zip(EXAMPLES, answers):
            with self.subTest(source=label["source"], title=label["title"]):
                self.assertEqual(answer["languages"], label["languages"])
                # The rule must not miss a relevant role. The language model rejects
                # the other roles that name a language without using it.
                if label["label"] == "relevant":
                    self.assertTrue(answer["clear"])


if __name__ == "__main__":
    unittest.main()
