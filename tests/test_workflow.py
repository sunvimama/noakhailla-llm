import csv
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from compare_models import compare
from src.evaluation import retained, signature
from src.preprocessing import ARCHIVE, ORGANIZED, SPLITS, collect
from src.runs import selected
from src.utils import DATA, file_hash, read, save, write


def archive(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as z:
        for name, data in files.items():
            z.writestr(name,data)
    return buffer.getvalue()


class WorkflowTests(unittest.TestCase):
    def test_repetition_review(self):
        from compare_models import review_tags
        self.assertEqual(review_tags("Anne khaiben?", "anne khaiben"), ["Prompt copied"])
        self.assertIn("Adjacent repeated phrase", review_tags("", "nam loy, nam loy"))
        self.assertIn("Long numeric sequence", review_tags("", "1000000000000"))
        self.assertIn("Long numeric sequence", review_tags("", " ".join(f"{n}khori" for n in range(11))))
        self.assertEqual(review_tags("", "heda ai chini"), [])

    def test_nested_allowlist(self):
        files = {"noakhailla/"+v[0]:b"file" for v in SPLITS.values()}
        files["noakhailla/"+ORGANIZED] = archive({"ref/nk_samples.pdf":b"%PDF-1.7","ignore":b"other"})
        files["legacy.txt"] = b"excluded"
        with tempfile.TemporaryDirectory() as t:
            path = Path(t)/ARCHIVE
            path.write_bytes(archive(files))
            original = file_hash(path)
            self.assertEqual(set(collect(path)),{v[0] for v in SPLITS.values()}|{"nk_samples.pdf"})
            self.assertEqual(file_hash(path),original)
            del files["noakhailla/"+SPLITS["validation"][0]]
            path.write_bytes(archive(files))
            with self.assertRaises(ValueError):
                collect(path)

    def test_anchor_retention(self):
        result = retained([dict(capability=True),dict(capability=False)],
                          [dict(capability=False),dict(capability=True)])
        self.assertEqual(result["capability"],dict(base_hits=1,retained=0,lost=1,gained=1))

    @unittest.skipUnless((DATA/"manifest.json").exists(),"prepare data first")
    def test_local_reports_and_integrity(self):
        from src.runs import identity
        cfg = dict(inference={})
        sig = signature(cfg)
        with tempfile.TemporaryDirectory() as t, patch("compare_models.REPORTS",Path(t)):
            run = Path(t)/"fixture"
            step = run/"checkpoint-35"
            save(run/"run.json",dict(config=cfg,identity=identity(cfg),smoke=False,points=[35]))
            save(run/"complete.json",{})
            save(step/"adapter_config.json",{})
            weights = step/"adapter_model.safetensors"
            write(weights,b"integrity-test")
            sha = file_hash(weights)
            save(step/"metrics.json",dict(step=35,identity=identity(cfg),adapter_sha256=sha,
                 spec_sha256=file_hash(step/"adapter_config.json")))
            report = dict(signature=sig,settings={},split="validation",metrics=dict(assistant_loss=1),
                         details=dict(top_openings=[],repeated_phrases=[],nk_counts={}),flags=[],
                         responses=[dict(id="a",prompt="",category="fixture",history=[],response="<tag>")])
            save(Path(t)/sig/"base.json",report)
            save(run/"evaluation/35.json",dict(**report,adapter_sha256=sha))
            with patch("builtins.print"):
                compare(run,cfg,[35])
            self.assertIn("&lt;tag&gt;",(run/"comparison.html").read_text(encoding="utf8"))
            with (run/"human-35.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
            self.assertEqual(len(rows[0]),11)
            self.assertEqual(rows[1][3:],[""]*8)
            save(run/"selected.json",dict(step=35,sha256=sha,signature=sig))
            self.assertEqual(selected(run,cfg),step)
            write(weights,b"changed")
            with self.assertRaises(ValueError):
                selected(run,cfg)
