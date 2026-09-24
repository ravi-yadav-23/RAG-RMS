import argparse
import glob
import json
import os
import sys
import numpy as np
import pandas as pd

# Add current module to path if needed
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

from text_normalizer import clean_text, format_input_text

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
DEFAULT_PROCESSED_DIR = os.path.join(BASE_DIR, "data", "processed")

REQUIRED_COLUMNS = ["subject", "description", "master_category", "subcategory"]

def load_raw_data(raw_path: str) -> pd.DataFrame:
    """Load from a single file or merge all CSVs found in raw directory with robust header & whitespace handling."""
    import io
    
    files_to_read = []
    if os.path.isfile(raw_path):
        files_to_read.append(raw_path)
    elif os.path.isdir(raw_path):
        new_csv = os.path.join(raw_path, "new.csv")
        canonical_csv = os.path.join(raw_path, "synthetic_samples.csv")
        if os.path.exists(new_csv):
            files_to_read.append(new_csv)
        elif os.path.exists(canonical_csv):
            files_to_read.append(canonical_csv)
        else:
            files = glob.glob(os.path.join(raw_path, "*.csv*"))
            files_to_read.extend([f for f in files if f.endswith(".csv") or f.endswith(".template")])
    else:
        raise FileNotFoundError(f"Path does not exist: {raw_path}")

    if not files_to_read:
        raise FileNotFoundError(f"No CSV files found in {raw_path}")

    dfs = []
    for f in files_to_read:
        print(f"Reading: {f}")
        with open(f, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
        
        # Filter out repeated header lines and empty lines
        clean_lines = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            if "subject,description,master_category,subcategory" in stripped.lower():
                continue
            clean_lines.append(line)
            
        clean_lines.insert(0, "subject,description,master_category,subcategory\n")
        try:
            sub_df = pd.read_csv(io.StringIO("".join(clean_lines)), skipinitialspace=True)
            dfs.append(sub_df)
        except Exception as e:
            print(f"Error parsing {f}: {e}")

    if not dfs:
        raise ValueError("No valid data loaded.")

    df = pd.concat(dfs, ignore_index=True)
    return df

def validate_and_process(df: pd.DataFrame, processed_dir: str, random_seed: int = 42):
    # Verify columns
    missing_cols = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing required columns in dataset: {missing_cols}. Required: {REQUIRED_COLUMNS}")

    # Drop NaNs in critical fields
    initial_len = len(df)
    df = df.dropna(subset=REQUIRED_COLUMNS).copy()
    if len(df) < initial_len:
        print(f"Dropped {initial_len - len(df)} rows with missing values.")

    # Clean text and strip whitespace & lingering quotes in all string columns
    for col in REQUIRED_COLUMNS:
        df[col] = df[col].astype(str).str.strip().str.strip('"').str.strip("'")

    # Normalize known minor label variations
    df["subcategory"] = df["subcategory"].replace({
        "Reappear Registration / Re-evaluation": "Reappear Registration / Re-evaluation / Scrutiny"
    })

    # Drop exact duplicate rows
    initial_dupes = len(df)
    df = df.drop_duplicates(subset=["subject", "description"]).copy()
    print(f"Deduplication: Kept {len(df)} unique samples (removed {initial_dupes - len(df)} duplicates).")

    # Build input text for transformer
    df["input_text"] = df.apply(lambda row: format_input_text(row["subject"], row["description"]), axis=1)

    # Inspect class distribution
    unique_subcats = sorted(df["subcategory"].unique())
    num_classes = len(unique_subcats)
    print(f"\nTotal unique target classes: {num_classes}")

    # Build Label Mappings
    label2id = {label: i for i, label in enumerate(unique_subcats)}
    id2label = {i: label for i, label in enumerate(unique_subcats)}
    label2master = {}
    for subcat in unique_subcats:
        label2master[subcat] = df[df["subcategory"] == subcat]["master_category"].iloc[0]

    df["label"] = df["subcategory"].map(label2id)

    # Robust per-class stratified split ensuring every class is represented in all splits
    np.random.seed(random_seed)
    train_indices = []
    val_indices = []
    test_indices = []

    for subcat, group in df.groupby("subcategory"):
        indices = group.index.tolist()
        np.random.shuffle(indices)
        n = len(indices)
        
        if n <= 3:
            train_indices.append(indices[0])
            val_indices.append(indices[1] if n > 1 else indices[0])
            test_indices.append(indices[2] if n > 2 else indices[0])
        elif n == 4:
            train_indices.extend(indices[:2])
            val_indices.append(indices[2])
            test_indices.append(indices[3])
        else:
            n_val = max(1, int(round(n * 0.15)))
            n_test = max(1, int(round(n * 0.15)))
            n_train = n - n_val - n_test
            
            train_indices.extend(indices[:n_train])
            val_indices.extend(indices[n_train:n_train + n_val])
            test_indices.extend(indices[n_train + n_val:])

    train_df = df.loc[train_indices].copy()
    val_df = df.loc[val_indices].copy()
    test_df = df.loc[test_indices].copy()

    os.makedirs(processed_dir, exist_ok=True)

    # Save CSVs
    train_path = os.path.join(processed_dir, "train.csv")
    val_path = os.path.join(processed_dir, "val.csv")
    test_path = os.path.join(processed_dir, "test.csv")
    mapping_path = os.path.join(processed_dir, "label_mapping.json")

    train_df.to_csv(train_path, index=False, encoding="utf-8-sig")
    val_df.to_csv(val_path, index=False, encoding="utf-8-sig")
    test_df.to_csv(test_path, index=False, encoding="utf-8-sig")

    with open(mapping_path, "w", encoding="utf-8") as f:
        json.dump({
            "id2label": id2label,
            "label2id": label2id,
            "label2master": label2master,
            "num_classes": num_classes
        }, f, indent=2)

    print(f"\nSaved processed files successfully in {processed_dir}:")
    print(f"  Train: {len(train_df)} rows ({train_df['subcategory'].nunique()} classes) -> {train_path}")
    print(f"  Val:   {len(val_df)} rows ({val_df['subcategory'].nunique()} classes) -> {val_path}")
    print(f"  Test:  {len(test_df)} rows ({test_df['subcategory'].nunique()} classes) -> {test_path}")
    print(f"  Label Mapping -> {mapping_path}")

def main():
    parser = argparse.ArgumentParser(description="Clean and split raw RMS ticket classification dataset.")
    parser.add_argument("--raw_path", type=str, default=DEFAULT_RAW_DIR, help="Path to raw CSV or raw directory")
    parser.add_argument("--processed_dir", type=str, default=DEFAULT_PROCESSED_DIR, help="Directory to save processed datasets")
    args = parser.parse_args()

    df = load_raw_data(args.raw_path)
    validate_and_process(df, args.processed_dir)

if __name__ == "__main__":
    main()
