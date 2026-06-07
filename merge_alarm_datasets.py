#!/usr/bin/env python3
"""
Merge Alarm Datasets - Combines all alarm CSV files into a single dataset.

Supports both legacy (5-field) and extended (17-field) export modes.
"""

import csv
import os
import glob
from typing import List, Dict, Any, Tuple


def merge_alarm_datasets(mode: str = "legacy"):
    """
    Merge all alarm CSV files from data/alarm_datasets/ into a single dataset.

    Args:
        mode: Export mode - "legacy" (5 fields) or "extended" (17 fields)

    Returns:
        True if successful, False otherwise
    """
    # Define input and output directories
    base_dir = os.path.dirname(os.path.abspath(__file__))
    input_dir = os.path.join(base_dir, "data", "alarm_datasets")

    # Field names based on mode
    if mode == "extended":
        fieldnames = [
            "编号", "图标", "告警级别", "确认状态", "清除状态",
            "告警名称", "告警源", "设备", "发生时间", "清除时间",
            "定位信息", "关联当前层业务", "关键信息",
            "前一条告警", "统一告警代码", "告警类型", "闪断次数"
        ]
        output_file = os.path.join(base_dir, "data", "alarm_datasets", "sim_alarm_datasets_extended.csv")
        csv_pattern = os.path.join(input_dir, "alarm_ep*_step*_extended.csv")
    else:
        fieldnames = [
            "告警级别", "告警名称", "设备", "定位信息", "最近发生时间"
        ]
        output_file = os.path.join(base_dir, "data", "sim_alarm_datasets.csv")
        csv_pattern = os.path.join(input_dir, "alarm_ep*_step*.csv")

    # Check input directory
    if not os.path.exists(input_dir):
        print(f"Input directory not found: {input_dir}")
        return False

    # Find all alarm CSV files, exclude summary statistics and extended files (for legacy)
    csv_files = sorted(glob.glob(csv_pattern))

    # For legacy mode, exclude extended files
    if mode == "legacy":
        csv_files = [f for f in csv_files if "_extended" not in f]

    if not csv_files:
        print(f"No alarm CSV files found in {input_dir} (mode: {mode})")
        return False

    print(f"Found {len(csv_files)} alarm CSV files (mode: {mode})")

    total_records = 0
    all_records = []

    # Read each CSV file
    for csv_file in csv_files:
        filename = os.path.basename(csv_file)
        print(f"  Reading {filename}...")

        try:
            with open(csv_file, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                records = list(reader)
                all_records.extend(records)
                print(f"    + {len(records)} records")
                total_records += len(records)
        except Exception as e:
            print(f"    Error reading {filename}: {e}")

    # Write merged dataset
    print(f"\nWriting merged dataset to {output_file}...")
    with open(output_file, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(all_records)

    print(f"\nMerge complete!")
    print(f"Total records written: {total_records}")
    print(f"Output file: {output_file}")

    return True


def merge_all_modes():
    """Merge datasets in both legacy and extended modes."""
    print("Merging datasets in legacy mode...")
    legacy_success = merge_alarm_datasets(mode="legacy")

    print("\nMerging datasets in extended mode...")
    extended_success = merge_alarm_datasets(mode="extended")

    return legacy_success and extended_success


if __name__ == "__main__":
    try:
        # Check if extended files exist, merge accordingly
        base_dir = os.path.dirname(os.path.abspath(__file__))
        input_dir = os.path.join(base_dir, "data", "alarm_datasets")
        extended_pattern = os.path.join(input_dir, "alarm_ep*_step*_extended.csv")
        extended_files = glob.glob(extended_pattern)

        if extended_files:
            print("Extended mode files detected. Merging both modes...")
            success = merge_all_modes()
        else:
            print("Merging datasets in legacy mode...")
            success = merge_alarm_datasets(mode="legacy")

        exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\nMerge interrupted by user")
    except Exception as e:
        print(f"\nError during merge: {e}")
        import traceback
        traceback.print_exc()
