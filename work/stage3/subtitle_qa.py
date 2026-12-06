"""Check the native subtitle safety area, including moving labels and live projections."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"overlay"))
from verify_layout import main


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="check every timeline frame")
    main(1 if parser.parse_args().all else 3)
