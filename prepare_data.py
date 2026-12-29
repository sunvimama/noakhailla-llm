from argparse import ArgumentParser
from src.preprocessing import locate, prepare

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--source", help="Explicit extracted folder or named archive")
    source = locate(parser.parse_args().source)
    print("Using", source)
    prepare(source)
