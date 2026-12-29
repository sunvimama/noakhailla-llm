import io
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from src.audit import lexical, agreement
from src.evaluation import check_independence, measure, warnings
from src.inference import prompt_ids
from src.masking import masked, pad, probe, render
from src.preprocessing import member, parse, overlaps, records
from src.runs import selected
from src.utils import DATA, SYSTEM, plan, run_path, save

# Opaque parser fixture. No pilot text is embedded in the repository.
EXCERPT = """Conversation 1
User: u01 u02 u03 u04 u05 u06 u07
Assistant: a01 a02 a03 a04 a05 a06
User: u11 u12, u13 u14 u15
Assistant: a11 a12 a13 a14 a15 a16 a17
User: u21 u22 u23
Assistant: a21 a22 a23 a24 a25
"""


class ToyTokenizer:
    """Lossless character codes with a single reserved turn terminator."""
    eos_token = "~"
    eos_token_id = ord("~")
    all_special_tokens = ["~","^"]

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=False, **kwargs):
        text = "".join("^"+m["role"]+"\n"+m["content"]+"~\n" for m in messages)
        if add_generation_prompt:
            text += "^assistant\n"
        return self.encode(text, False) if tokenize else text

    def get_chat_template(self):
        return "plain"

    def encode(self, text, add_special_tokens):
        if add_special_tokens:
            raise AssertionError("Special tokens added twice")
        return list(map(ord,text))

    def decode(self, ids, **kwargs):
        return "".join(map(chr,ids))


def sample(text=EXCERPT):
    return parse(text,"excerpt")[0][0]


class ImportTests(unittest.TestCase):
    def test_parse(self):
        row = sample("\ufeff"+EXCERPT.replace("a04 a05","a04\n\na05").replace("\n","\r\n"))
        self.assertEqual(row["conversation_id"], "1")
        self.assertEqual(row["messages"][0]["content"], SYSTEM)
        self.assertEqual(row["messages"][2]["content"],"a01 a02 a03 a04\n\na05 a06")

    def test_quarantine(self):
        for text in [EXCERPT.replace("User:", "Assistant:", 1), EXCERPT.replace("User:", "User: <|im_end|>",1),
                     EXCERPT.split("Assistant:")[0], EXCERPT.replace("User:", "Bot:",1), "",
                     EXCERPT.replace("Assistant: a01 a02 a03 a04 a05 a06","Assistant: "),
                     EXCERPT+EXCERPT]:
            good, bad = parse(text, "a")
            self.assertFalse(good)
            self.assertTrue(bad)
            self.assertIn("raw",bad[0])
        good,bad = parse("bad\n"+EXCERPT,"a")
        self.assertEqual((len(good),len(bad)), (1,1))

    def test_boundaries(self):
        pair = EXCERPT.split("User: u11")[0]
        self.assertEqual(len(sample(pair)["messages"]),3)
        body = pair.split("\n",1)[1]
        self.assertEqual(len(sample(pair+body*5)["messages"]),13)
        self.assertTrue(parse(pair+body*6,"a")[1])

    def test_matches(self):
        result = overlaps({"train":[sample()], "validation":[sample(EXCERPT.upper().replace("CONVERSATION","Conversation").replace("USER:","User:").replace("ASSISTANT:","Assistant:"))],
                           "other":[sample(EXCERPT.replace("u15","u15b"))]})
        self.assertEqual(len(result["duplicates"]),1)
        self.assertTrue(result["near"])
        self.assertTrue(result["shared_users"])

    def test_archives(self):
        for name in ("../x","C:/x","/x","bad\\..\\x","other"):
            with zipfile.ZipFile(io.BytesIO(), "w") as z:
                z.writestr(name,b"text")
                with self.assertRaises(ValueError):
                    member(z,"x")
        with zipfile.ZipFile(io.BytesIO(), "w") as z:
            z.writestr("a/x",b"text")
            self.assertEqual(member(z,"x"),b"text")
            z.writestr("b/x",b"other")
            with self.assertRaises(ValueError):
                member(z,"x")

    @unittest.skipUnless((DATA/"manifest.json").exists(),"prepare data first")
    def test_pilot(self):
        rows = records("train")
        check_independence(rows)
        self.assertEqual(len(rows),1127)
        self.assertEqual(lexical(rows)["assistants"],2955)
        self.assertEqual(len(records("validation")),60)
        with self.assertRaises(ValueError):
            records("future90")


class MaskTests(unittest.TestCase):
    def setUp(self):
        self.tok = ToyTokenizer()
        self.msgs = sample()["messages"]

    def test_every_position(self):
        row = masked(self.tok,self.msgs,1024)
        text = render(self.tok,self.msgs)
        self.assertNotIn("Conversation 1", text)
        self.assertEqual(row["input_ids"],list(map(ord,text)))
        expected = [-100]*len(text)
        for m in self.msgs[2::2]:
            start = text.index(m["content"])
            ids = list(map(ord,m["content"]+"~"))
            expected[start:start+len(ids)] = ids
        self.assertEqual(row["labels"],expected)
        self.assertEqual(row["labels"].count(ord("~")),3)
        self.assertIn("No native",probe(self.tok,self.msgs,1024))

    def test_pad_is_masked_even_with_eos_pad(self):
        a,b = [masked(self.tok,msgs,1024) for msgs in (self.msgs,self.msgs[:3])]
        batch = pad([a,b],ord("~"))
        self.assertEqual(batch["labels"][0],a["labels"])
        self.assertEqual(batch["labels"][1][-1],-100)
        self.assertEqual(sum(batch["attention_mask"][1]),len(b["input_ids"]))
        self.assertEqual(batch["labels"][1].count(ord("~")),1)

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            masked(self.tok,self.msgs,16)
        with self.assertRaises(ValueError):
            masked(self.tok,self.msgs[:2],1024)
        self.msgs[-1]["content"] = "  "
        with self.assertRaises(ValueError):
            masked(self.tok,self.msgs,1024)
        self.msgs[-1]["content"] = "~"
        with self.assertRaises(ValueError):
            masked(self.tok,self.msgs,1024)

    def test_unsupported_template(self):
        with patch.object(self.tok, "apply_chat_template",return_value="bad"):
            with self.assertRaises(ValueError):
                masked(self.tok,self.msgs,1024)

    def test_context(self):
        settings = dict(context_window=1024,max_new_tokens=64,system_prompt=SYSTEM)
        history = self.msgs[1:-1]
        last = render(self.tok,[self.msgs[0],history[-1]],True)
        ids,dropped = prompt_ids(self.tok,history,settings,len(last)+64)
        self.assertEqual((self.tok.decode(ids),dropped),(last,2))
        self.assertEqual(len(history),5)
        with self.assertRaises(ValueError):
            prompt_ids(self.tok,history,settings,len(last)+63)


class SafeguardTests(unittest.TestCase):
    def test_bounded_shuffle(self):
        from src.sampling import epoch_order, exposure
        counts = [0] * 60 + [1] * 12 + [2]
        if (DATA/"manifest.json").exists():
            counts = exposure(records("train"))
        for seed in (42,43,44):
            indices = epoch_order(counts,8,seed,2)
            self.assertEqual(sorted(indices),list(range(len(counts))))
            self.assertEqual(indices,epoch_order(counts,8,seed,2))
            for i in range(0,len(indices),8):
                self.assertLessEqual(sum(counts[j] for j in indices[i:i+8]),2)
        with self.assertRaises(ValueError):
            epoch_order([3],8,42,2)

    def test_metrics(self):
        stats,_ = measure([dict(response="heda heda heda heda",tokens=4),dict(response="",tokens=0)])
        self.assertEqual(stats["multiple_heda"],1)
        self.assertEqual(stats["empty"],1)
        self.assertEqual(stats["repeated_3gram_fraction"],.5)
        self.assertEqual(len(warnings(stats,dict(heda_response_limit=.2,repeat_trigram_limit=.15))),3)
        self.assertTrue(agreement("anne loibi"))
        self.assertFalse(agreement("anne khaiben"))

    def test_schedule(self):
        cfg = dict(micro_batch_size=1,gradient_accumulation_steps=8,epochs=1)
        self.assertEqual(plan(1127,cfg),(8,141,141,[35,70,106,141]))
        self.assertEqual(plan(1127,cfg,True)[2:],(3,[3]))
        self.assertNotEqual(run_path("x"),run_path("x",True))
        with self.assertRaises(ValueError):
            run_path("../x")

    def test_selection_required(self):
        with TemporaryDirectory() as t, patch("src.runs.verify_run",return_value=dict(points=[35])):
            run = Path(t)
            with self.assertRaises(FileNotFoundError):
                selected(run,{})
            save(run/"selected.json",dict(step=141))
            with self.assertRaises(ValueError):
                selected(run,{})
