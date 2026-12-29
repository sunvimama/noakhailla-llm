"""Enabled by --native via run_tests.py after the tokenizer-only audit."""
import os
import unittest


@unittest.skipUnless(os.getenv("NOAKHAILLA_NATIVE_TEST") == "1","use run_tests.py for native tokenizer checks")
class NativeTests(unittest.TestCase):
    def test_shifted_loss_positions(self):
        import torch
        from types import SimpleNamespace
        from src.model import supervised_logits

        positions = torch.arange(7).view(1, 7, 1)

        def forward(use_cache, logits_to_keep=slice(None)):
            return SimpleNamespace(logits=positions[:, logits_to_keep, :])

        labels = torch.tensor([[-100, -100, 12, 99, -100, 33, 99]])
        for architecture in ("qwen2","generic"):
            forward.config = SimpleNamespace(model_type=architecture)
            logits, targets = supervised_logits(forward, {}, labels)
            self.assertEqual(logits.flatten().tolist(), [1,2,4,5])
            self.assertEqual(targets.tolist(), [12,99,33,99])

    def test_cached_tokenizer(self):
        from src.masking import masked, probe
        from src.model import tokenizer
        from src.preprocessing import records
        from src.utils import config
        cfg = config()
        tok = tokenizer(cfg)
        for split in ["train","validation"]:
            rows = records(split)
            print(probe(tok, rows[0]["messages"], cfg["max_sequence_length"]))
            for row in rows:
                msgs = row["messages"]
                encoded = masked(tok,msgs,cfg["max_sequence_length"])
                labels = [y for y in encoded["labels"] if y!=-100]
                expected = "".join(m["content"]+tok.eos_token for m in msgs[2::2])
                self.assertEqual(tok.decode(labels,clean_up_tokenization_spaces=False),expected)
                self.assertEqual(labels.count(tok.eos_token_id),len(msgs)//2)
                self.assertEqual(encoded["input_ids"],tok.apply_chat_template(msgs,tokenize=True,return_dict=False))
