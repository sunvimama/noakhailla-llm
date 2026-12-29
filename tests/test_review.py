import copy
import json
import unittest
from unittest.mock import patch

from export_review import build_cases, prompt
from src.evaluation import benchmark
from src.utils import ROOT, read


class ReviewExportTests(unittest.TestCase):
    def test_private_or_changed_message_blocked(self):
        case = benchmark()[0]
        question = case["prompts"][0]
        item = dict(id="1.1", category=case["category"], prompt=question, response="",
                    history=[{"role":"user","content":question}])
        with patch("export_review.benchmark", return_value=[case]):
            self.assertEqual(len(build_cases({"Base":{"responses":[item]}})),1)
            wrong = copy.deepcopy(item)
            wrong["history"][0]["content"] = "unverified"
            with self.assertRaises(ValueError):
                build_cases({"Base":{"responses":[wrong]}})
            with self.assertRaises(ValueError):
                build_cases({"Base":{"responses":[item,item]}})

    def test_all_review_prompts_and_replies(self):
        dest = ROOT/"evaluations"/"pilot01"
        cases, summary = read(dest/"diagnostics.json"), read(dest/"metrics.json")
        models = list(summary["models"])
        self.assertEqual(models, ["Base","35","70","106","141"])
        self.assertEqual(len(cases),24)
        self.assertEqual(sum(len(c["turns"]) for c in cases),29)
        for n,(case,spec) in enumerate(zip(cases,benchmark(),strict=True),1):
            self.assertEqual([t["user"] for t in case["turns"]],spec["prompts"])
            self.assertTrue(all(list(t["answers"])==models for t in case["turns"]))
            block = (dest/"scenarios"/f"{n:02}.md").read_text(encoding="utf8")
            self.assertEqual(json.loads(block.strip().splitlines()[-1]),case)
        for name in ["all",*models]:
            selected = models if name=="all" else [name]
            path = dest/f"chatgpt-{name.lower()}.md"
            self.assertEqual(path.read_text(encoding="utf8"),prompt(cases,selected,summary))
