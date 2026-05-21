# Microplate Reader Cleaner

Config-driven cleaner for EnSight absorbance scan exports. It converts a raw microplate-reader CSV into a wide `cleaned_data.csv`, and it can optionally export `abs.pdf` plus `abs.png`.

## Folder layout

- `main.py` - CLI entry point
- `config/plate_map.csv` - fixed plate-map config with comments at the top
- `utils/clean_csv.py` - raw-data cleaning logic
- `utils/visual_abs.py` - absorbance plotting logic
- `output/` - generated result folders

## Run with uv

From this folder:

```bash
uv sync
uv run python main.py --input ../data/raw/New-calibration-curve-and-batch102,114,1NT.csv --abs true
```

## Run with pip

From this folder:

```bash
pip install -r requirements.txt
python3 main.py --input ../data/raw/New-calibration-curve-and-batch102,114,1NT.csv --abs true
```

If your machine uses `python` instead of `python3`, that is also fine.

## CLI

```bash
python3 main.py --input raw_data.csv
python3 main.py --input raw_data.csv --abs true
python3 main.py --input raw_data.csv --abs false
```

- `--input` is required
- `--abs` is optional and defaults to `false`
- `--abs true` exports `abs.pdf` and `abs.png`
- `--abs false` only exports `cleaned_data.csv`

## Output

Each run writes into:

```text
output/<input_file_stem>/
```

Example:

```text
output/New-calibration-curve-and-batch102,114,1NT/
  cleaned_data.csv
  abs.pdf
  abs.png
```

Re-running the same input overwrites files with the same names.

## Plate-map config

The script always reads:

```text
config/plate_map.csv
```

Comment lines starting with `#` are ignored by the parser, so you can keep instructions and metadata at the top of the file.

Required columns:

```csv
well,sample,replicate,include_in_plot
```

Rules:

- One row = one well assignment
- `include_in_plot=false` still keeps the sample in `cleaned_data.csv`
- Sample order follows the first appearance in the config file
- Replicate labels are used exactly as written
- Sample names are auto-sanitized for CSV columns
- Plot labels use the original sample names from the config
- If two sample names sanitize to the same CSV-safe name, the script stops with an error
- If a configured well never has a numeric value in the raw export, the script stops with an error

Example rows:

```csv
well,sample,replicate,include_in_plot
A1,DI water 1,A,false
B1,DI water 1,B,false
C1,DI water 1,C,false
E1,SN Batch 102,A,true
F1,SN Batch 102,B,true
G1,SN Batch 102,C,true
```

## Cleaned CSV format

The cleaned export keeps the full wavelength scan and uses a wide format:

```text
wavelength_nm,
Sample_A,Sample_B,Sample_C,
Sample_mean,Sample_SD,
...
```

The script keeps every wavelength block found in the raw export, even if a wavelength row is all blank for the mapped wells.

## Plot behavior

- The plot uses only samples where `include_in_plot=true`
- It plots the sample mean columns only
- `PEAK_SEARCH_MIN = 600` is defined in `utils/visual_abs.py`
- The script auto-detects the main peak for each plotted sample and draws a mean-peak vertical guide line
