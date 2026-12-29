from src.utils import config
from src.model import snapshot, tokenizer

if __name__ == "__main__":
    cfg = config()
    tokenizer(cfg, online=True)
    print("Cached base:", snapshot(cfg, online=True))
