#!/usr/bin/env python3
"""
Merge Alarm Datasets - Combines all alarm CSV files into a single dataset.
"""

import csv
import os
import glob
from typing import List, Dict, Any


def merge_alarm_datasets():
    """
    Merge all alarm CSV files from data/alarm_datasets/ into data/sim_alarm_datasets.csv.
    """
    # Define input and output directories
    base_dir = os.path.dirname(os.path.abspath(__file__))
    input_dir = os.path.join(base_dir, "data", "alarm_datasets")
    output_file = os.path.join(base_dir, "data", "sim_alarm_datasets.csv")

    # Check input directory
    if not os.path.exists(input_dir):
        print(f"Input directory not found: {input_dir}")
        return False

    # Find all alarm CSV files, exclude summary statistics
    csv_pattern = os.path.join(input_dir, "alarm_ep*_step*.csv")
    csv_files = sorted(glob.glob(csv_pattern))

    if not csv_files:
        print(f"No alarm CSV files found in {input_dir}")
        return False

    print(f"Found {len(csv_files)} alarm CSV files")

    # Field names (fixed 6 columns as specified)
    fieldnames = [
        "告警级别",
        "告警名称",
        "设备",
        "定位信息",
        "最近发生时间",
        "拓扑 id"
    ]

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
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_records)

    print(f"\nMerge complete!")
    print(f"Total records written: {total_records}")
    print(f"Output file: {output_file}")

    return True


if __name__ == "__main__":
    try:
        success = merge_alarm_datasets()
        exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\nMerge interrupted by user")
    except Exception as e:
        print(f"\nError during merge: {e}")
        import traceback
        traceback.print_exc()
