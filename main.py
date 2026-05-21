"""
Microplate Reader Data Cleaner
===============================================================
This script converts supported microplate reader absorbance scans
into a cleaned CSV format. The instrument metadata is defined in
config/plate_map.csv.

Usage
-----
  python3 main.py --input raw_data.csv
  python3 main.py --input raw_data.csv --abs true

Output
------
  cleaned_data.csv  -- csv format
  abs.pdf           -- vector absorbance plot (optional)
  abs.png           -- high-DPI absorbance plot (optional)

Developer
-----
  Peam -- phurinut.kh@kkumail.com
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from utils.clean_csv import clean_raw_data
from utils.visual_abs import export_absorbance_plot

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config" / "plate_map.csv"
OUTPUT_DIR = BASE_DIR / "output"


def parse_bool_flag(value: str) -> bool:
    """Parse CLI boolean values such as true/false."""
    normalized = value.strip().lower()
    if normalized in {"true", "t", "1", "yes", "y"}:
        return True
    if normalized in {"false", "f", "0", "no", "n"}:
        return False
    raise argparse.ArgumentTypeError("Use true or false for --abs.")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Clean EnSight microplate absorbance scans into a CSV export.",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to the raw EnSight CSV export.",
    )
    parser.add_argument(
        "--abs",
        type=parse_bool_flag,
        default=False,
        help="Set to true to export abs.pdf and abs.png. Defaults to false.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    """Run the cleaning workflow and optional absorbance plotting."""
    args = parse_args(argv)
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    run_output_dir = OUTPUT_DIR / input_path.stem
    cleaned_csv_path = run_output_dir / "cleaned_data.csv"

    clean_result = clean_raw_data(
        raw_path=input_path,
        plate_map_path=CONFIG_PATH,
        output_csv_path=cleaned_csv_path,
    )

    print(f"Input file:        {input_path}")
    print(f"Config file:       {CONFIG_PATH}")
    print(f"Output folder:     {run_output_dir}")
    print(f"Wavelength rows:   {clean_result.wavelength_count}")
    print(f"Mapped samples:    {clean_result.sample_count}")
    print(f"Saved cleaned CSV: {clean_result.cleaned_csv_path}")

    if args.abs:
        plot_result = export_absorbance_plot(
            cleaned_csv_path=clean_result.cleaned_csv_path,
            plate_map_path=CONFIG_PATH,
            output_dir=run_output_dir,
        )
        print(f"Saved PDF plot:    {plot_result.pdf_path}")
        print(f"Saved PNG plot:    {plot_result.png_path}")
        if plot_result.mean_peak_nm is not None:
            print(f"Mean peak (nm):    {plot_result.mean_peak_nm:.1f}")
    else:
        print("Absorbance plot:   skipped (--abs false)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
