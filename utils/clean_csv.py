"""Convert EnSight absorbance scan exports into a cleaned wide CSV."""

from __future__ import annotations

import csv
import io
import re
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

BLOCK_MARKER = "Result for Absorbance mono 1"
COMMENT_PREFIX = "#"
PLATE_ROWS = set("ABCDEFGH")
PLATE_MAP_FORMAT = "ensight_absorbance_scan"
REQUIRED_COLUMNS = ("well", "sample", "replicate", "include_in_plot")
WELL_PATTERN = re.compile(r"^[A-H](?:[1-9]|1[0-2])$")
SANITIZE_PATTERN = re.compile(r"[^0-9A-Za-z]+")


@dataclass(frozen=True)
class PlateMapEntry:
    """One configured well assignment from the plate map."""

    well: str
    sample_name: str
    sample_key: str
    replicate_label: str
    include_in_plot: bool


@dataclass(frozen=True)
class SampleDefinition:
    """Configuration for one logical sample."""

    sample_name: str
    sample_key: str
    include_in_plot: bool
    entries: tuple[PlateMapEntry, ...]


@dataclass(frozen=True)
class PlateMap:
    """Parsed plate-map configuration plus comment metadata."""

    metadata: dict[str, str]
    samples: tuple[SampleDefinition, ...]


@dataclass(frozen=True)
class CleanResult:
    """Summary of a successful clean/export run."""

    cleaned_csv_path: Path
    sample_count: int
    wavelength_count: int


def parse_bool_token(value: str) -> bool:
    """Parse true/false tokens from the plate-map CSV."""
    normalized = value.strip().lower()
    if normalized in {"true", "t", "1", "yes", "y"}:
        return True
    if normalized in {"false", "f", "0", "no", "n"}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def sanitize_sample_name(sample_name: str) -> str:
    """Create a CSV-safe sample key from a human-readable sample name."""
    sample_key = SANITIZE_PATTERN.sub("_", sample_name.strip()).strip("_")
    if not sample_key:
        raise ValueError("Sample names must contain at least one letter or number.")
    return sample_key


def parse_numeric_value(token: str) -> float:
    """Convert a raw plate token into a float or NaN."""
    stripped = token.strip()
    if stripped == "" or stripped.lower() == "nan":
        return np.nan
    try:
        return float(stripped)
    except ValueError:
        return np.nan


def load_plate_map(path: Path) -> PlateMap:
    """Read the comment-aware plate map from CSV."""
    metadata: dict[str, str] = {}
    csv_lines: list[str] = []

    for line in path.read_text(encoding="utf-8-sig").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(COMMENT_PREFIX):
            payload = stripped.removeprefix(COMMENT_PREFIX).strip()
            if "=" in payload:
                key, value = payload.split("=", 1)
                metadata[key.strip()] = value.strip()
            continue
        csv_lines.append(line)

    if not csv_lines:
        raise ValueError(f"No CSV rows found in plate map: {path}")

    reader = csv.DictReader(io.StringIO("\n".join(csv_lines)))
    if reader.fieldnames is None:
        raise ValueError(f"Plate map is missing a header row: {path}")

    missing_columns = [column for column in REQUIRED_COLUMNS if column not in reader.fieldnames]
    if missing_columns:
        raise ValueError(
            "Plate map is missing required columns: "
            + ", ".join(missing_columns),
        )

    configured_format = metadata.get("format_type")
    if configured_format and configured_format != PLATE_MAP_FORMAT:
        raise ValueError(
            f"Unsupported plate-map format {configured_format!r}. "
            f"Expected {PLATE_MAP_FORMAT!r}.",
        )

    sample_name_by_key: dict[str, str] = {}
    seen_wells: set[str] = set()
    samples_by_key: OrderedDict[str, dict[str, object]] = OrderedDict()

    for row_number, row in enumerate(reader, start=2):
        well = row["well"].strip().upper()
        sample_name = row["sample"].strip()
        replicate_label = row["replicate"].strip()
        include_in_plot = parse_bool_token(row["include_in_plot"])

        if not WELL_PATTERN.fullmatch(well):
            raise ValueError(f"Invalid well {well!r} on plate-map row {row_number}.")
        if not sample_name:
            raise ValueError(f"Empty sample name on plate-map row {row_number}.")
        if not replicate_label:
            raise ValueError(f"Empty replicate label on plate-map row {row_number}.")
        if well in seen_wells:
            raise ValueError(f"Duplicate well {well!r} on plate-map row {row_number}.")
        seen_wells.add(well)

        sample_key = sanitize_sample_name(sample_name)
        existing_sample_name = sample_name_by_key.get(sample_key)
        if existing_sample_name is not None and existing_sample_name != sample_name:
            raise ValueError(
                "Two sample names sanitize to the same CSV-safe value: "
                f"{existing_sample_name!r} and {sample_name!r} -> {sample_key!r}.",
            )
        sample_name_by_key[sample_key] = sample_name

        sample_record = samples_by_key.setdefault(
            sample_key,
            {
                "sample_name": sample_name,
                "include_in_plot": include_in_plot,
                "entries": [],
                "replicate_labels": set(),
            },
        )
        if sample_record["sample_name"] != sample_name:
            raise ValueError(
                f"Sample key collision for {sample_key!r} on plate-map row {row_number}.",
            )
        if sample_record["include_in_plot"] != include_in_plot:
            raise ValueError(
                f"Conflicting include_in_plot values for sample {sample_name!r}.",
            )
        if replicate_label in sample_record["replicate_labels"]:
            raise ValueError(
                f"Duplicate replicate label {replicate_label!r} for sample {sample_name!r}.",
            )

        entry = PlateMapEntry(
            well=well,
            sample_name=sample_name,
            sample_key=sample_key,
            replicate_label=replicate_label,
            include_in_plot=include_in_plot,
        )
        sample_record["entries"].append(entry)
        sample_record["replicate_labels"].add(replicate_label)

    samples = tuple(
        SampleDefinition(
            sample_name=record["sample_name"],
            sample_key=sample_key,
            include_in_plot=record["include_in_plot"],
            entries=tuple(record["entries"]),
        )
        for sample_key, record in samples_by_key.items()
    )
    if not samples:
        raise ValueError(f"No sample assignments found in plate map: {path}")

    return PlateMap(metadata=metadata, samples=samples)


def parse_ensight_absorbance_scan(raw_path: Path) -> dict[int, dict[str, float]]:
    """Parse the EnSight absorbance export into well values by wavelength."""
    text = raw_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    if not text.startswith("EnSight Results from"):
        raise ValueError(
            f"Unsupported raw file format for {raw_path.name}. "
            "Expected an EnSight export.",
        )

    blocks = text.split(BLOCK_MARKER)[1:]
    if not blocks:
        raise ValueError(f"No absorbance blocks found in {raw_path.name}.")

    plate_by_wavelength: dict[int, dict[str, float]] = {}

    for block in blocks:
        lines = block.split("\n")
        wavelength: int | None = None
        for line in lines:
            if line.startswith("V-"):
                try:
                    wavelength = int(line.split(",")[5])
                except (IndexError, ValueError):
                    wavelength = None
                break
        if wavelength is None:
            continue

        well_values: dict[str, float] = {}
        for line in lines:
            if not line:
                continue
            row_name = line.split(",", 1)[0].strip()
            if len(row_name) == 1 and row_name in PLATE_ROWS:
                fields = line.split(",")
                for col_index in range(1, 13):
                    if col_index >= len(fields):
                        continue
                    token = fields[col_index]
                    if token.strip() == "":
                        continue
                    well_values[f"{row_name}{col_index}"] = parse_numeric_value(token)
                if row_name == "H":
                    break

        plate_by_wavelength[wavelength] = well_values

    if not plate_by_wavelength:
        raise ValueError(f"No wavelength rows found in {raw_path.name}.")

    return plate_by_wavelength


def validate_mapped_wells(
    plate_map: PlateMap,
    plate_by_wavelength: dict[int, dict[str, float]],
) -> None:
    """Ensure every mapped well contains at least one numeric value."""
    invalid_wells: list[str] = []

    for sample in plate_map.samples:
        for entry in sample.entries:
            has_numeric_value = any(
                not pd.isna(well_values.get(entry.well, np.nan))
                for well_values in plate_by_wavelength.values()
            )
            if not has_numeric_value:
                invalid_wells.append(entry.well)

    if invalid_wells:
        invalid_well_list = ", ".join(sorted(invalid_wells))
        raise ValueError(
            "These configured wells never contained a numeric value in the raw export: "
            f"{invalid_well_list}",
        )


def build_cleaned_dataframe(
    plate_map: PlateMap,
    plate_by_wavelength: dict[int, dict[str, float]],
) -> pd.DataFrame:
    """Build the wide cleaned CSV layout from the parsed plate values."""
    wavelengths = sorted(plate_by_wavelength)
    dataframe = pd.DataFrame({"wavelength_nm": wavelengths})

    for sample in plate_map.samples:
        replicate_columns: list[str] = []
        for entry in sample.entries:
            column_name = f"{sample.sample_key}_{entry.replicate_label}"
            dataframe[column_name] = [
                plate_by_wavelength.get(wavelength, {}).get(entry.well, np.nan)
                for wavelength in wavelengths
            ]
            replicate_columns.append(column_name)

        dataframe[f"{sample.sample_key}_mean"] = dataframe[replicate_columns].mean(
            axis=1,
            skipna=True,
        )
        dataframe[f"{sample.sample_key}_SD"] = dataframe[replicate_columns].std(
            axis=1,
            skipna=True,
            ddof=1,
        )

    return dataframe


def clean_raw_data(
    raw_path: Path,
    plate_map_path: Path,
    output_csv_path: Path,
) -> CleanResult:
    """Run the full cleaning pipeline and export cleaned_data.csv."""
    plate_map = load_plate_map(plate_map_path)
    plate_by_wavelength = parse_ensight_absorbance_scan(raw_path)
    validate_mapped_wells(plate_map, plate_by_wavelength)

    dataframe = build_cleaned_dataframe(plate_map, plate_by_wavelength)
    output_csv_path.parent.mkdir(parents=True, exist_ok=True)
    dataframe.to_csv(output_csv_path, index=False, float_format="%.6f")

    return CleanResult(
        cleaned_csv_path=output_csv_path,
        sample_count=len(plate_map.samples),
        wavelength_count=len(dataframe),
    )
