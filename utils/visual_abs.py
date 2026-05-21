"""Create absorbance-by-wavelength plots from cleaned scan data."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.signal import find_peaks

from utils.clean_csv import load_plate_map

PEAK_SEARCH_MIN = 600
PEAK_PROMINENCE = 0.005
PNG_DPI = 400


@dataclass(frozen=True)
class PlotResult:
    """Summary of the absorbance plot export."""

    pdf_path: Path
    png_path: Path
    mean_peak_nm: float | None


def find_main_peak(wavelengths: np.ndarray, absorbance: np.ndarray) -> tuple[float, float]:
    """Find the main peak above PEAK_SEARCH_MIN or fall back to max absorbance."""
    mask = wavelengths >= PEAK_SEARCH_MIN
    wavelength_subset = wavelengths[mask]
    absorbance_subset = absorbance[mask]

    if wavelength_subset.size == 0 or np.all(np.isnan(absorbance_subset)):
        return np.nan, np.nan

    peaks, properties = find_peaks(absorbance_subset, prominence=PEAK_PROMINENCE)
    if len(peaks) == 0:
        peak_index = int(np.nanargmax(absorbance_subset))
        return float(wavelength_subset[peak_index]), float(absorbance_subset[peak_index])

    most_prominent = peaks[np.argmax(properties["prominences"])]
    return float(wavelength_subset[most_prominent]), float(absorbance_subset[most_prominent])


def export_absorbance_plot(
    cleaned_csv_path: Path,
    plate_map_path: Path,
    output_dir: Path,
) -> PlotResult:
    """Export the combined absorbance plot as PDF and PNG."""
    plate_map = load_plate_map(plate_map_path)
    dataframe = pd.read_csv(cleaned_csv_path)
    wavelengths = pd.to_numeric(dataframe["wavelength_nm"], errors="coerce").to_numpy(dtype=float)

    plotted_samples = [sample for sample in plate_map.samples if sample.include_in_plot]
    if not plotted_samples:
        raise ValueError("No samples are marked include_in_plot=true in the plate map.")

    instrument_name = plate_map.metadata.get("instrument_name", "Microplate Reader")
    title = f"{instrument_name} Absorbance by Wavelength"

    fig, axis = plt.subplots(figsize=(11, 6.5))
    peak_wavelengths: list[float] = []

    for sample in plotted_samples:
        mean_column = f"{sample.sample_key}_mean"
        if mean_column not in dataframe.columns:
            raise ValueError(f"Missing mean column in cleaned data: {mean_column}")

        absorbance = pd.to_numeric(dataframe[mean_column], errors="coerce").to_numpy(dtype=float)
        axis.plot(wavelengths, absorbance, linewidth=1.6, label=sample.sample_name)

        peak_nm, peak_absorbance = find_main_peak(wavelengths, absorbance)
        if not np.isnan(peak_nm):
            peak_wavelengths.append(peak_nm)
            axis.scatter([peak_nm], [peak_absorbance], s=35)

    mean_peak_nm: float | None = None
    if peak_wavelengths:
        mean_peak_nm = float(np.nanmean(peak_wavelengths))
        axis.axvline(
            x=mean_peak_nm,
            color="gray",
            linestyle="--",
            linewidth=1.1,
            label=f"Mean peak {mean_peak_nm:.1f} nm",
        )

    axis.set_xlabel("Wavelength (nm)", fontsize=12)
    axis.set_ylabel("Absorbance (A.U.)", fontsize=12)
    axis.set_title(title, fontsize=13)
    axis.grid(True, linestyle="--", alpha=0.35)
    axis.legend(fontsize=9, ncol=2)
    plt.tight_layout()

    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = output_dir / "abs.pdf"
    png_path = output_dir / "abs.png"
    fig.savefig(pdf_path, bbox_inches="tight")
    fig.savefig(png_path, dpi=PNG_DPI, bbox_inches="tight")
    plt.close(fig)

    return PlotResult(pdf_path=pdf_path, png_path=png_path, mean_peak_nm=mean_peak_nm)
