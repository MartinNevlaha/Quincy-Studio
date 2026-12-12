"""Package an offline Slovak update from locally held Quincy card images."""

from argparse import ArgumentParser
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quincy_studio.packaging.sd_slovak import build_slovak_update


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, help="Local copy of the supported original English SD card")
    parser.add_argument("slovak", type=Path, help="Validated Slovak card image directory")
    parser.add_argument("output", type=Path, help="Destination .quincy update package")
    parser.add_argument("--earlier", action="append", default=[], type=Path, help="Earlier supported Slovak edition")
    args = parser.parse_args()
    print(build_slovak_update(args.original, args.slovak, args.output, earlier=tuple(args.earlier)))


if __name__ == "__main__":
    main()
