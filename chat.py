import argparse
from src.inference import Session, options, export
from src.utils import message


def main():
    cfg, adapter = options(argparse.ArgumentParser())
    session = Session(cfg, adapter)
    settings = cfg["inference"]
    history = []
    print("Commands: /reset /export /quit")
    while True:
        try:
            line = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line == "/quit":
            break
        if line == "/reset":
            history.clear()
        elif line == "/export":
            print(export(history, settings))
        elif line:
            pending = history + [message("user", line)]
            answer = ""
            print("AI> ", end="", flush=True)
            try:
                for chunk in session.reply(pending, settings):
                    print(chunk, end="", flush=True)
                    answer += chunk
            except ValueError as exc:
                print(exc)
                continue
            print()
            history = pending + [message("assistant", answer)]


if __name__ == "__main__":
    main()
