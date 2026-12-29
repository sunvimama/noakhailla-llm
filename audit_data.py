from argparse import ArgumentParser
from src.audit import audit
from src.utils import REPORTS, config, save

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--lexical-only", action="store_true")
    parser.add_argument("--offline", action="store_true", help="Use the cached tokenizer")
    args = parser.parse_args()
    if args.lexical_only:
        save(REPORTS / "lexical.json", audit())
    else:
        from src.model import tokenizer
        cfg = config()
        save(REPORTS / "audit.json", audit(tokenizer(cfg, online=not args.offline), cfg))
