import argparse
from src.model import memory_guard
from src.utils import config, run_path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", choices=["pilot","low_vram"], default="pilot")
    p.add_argument("--run", required=True)
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()
    if args.resume and args.smoke:
        p.error("Use a fresh smoke run")
    from src.trainer import train
    with memory_guard():
        train(config(args.config), run_path(args.run, args.smoke), args.smoke, args.resume)


if __name__ == "__main__":
    main()
