import argparse
import os
import unittest

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--native", action="store_true", help="Require the cached model tokenizer")
    if p.parse_args().native:
        os.environ["NOAKHAILLA_NATIVE_TEST"] = "1"
    suite = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
