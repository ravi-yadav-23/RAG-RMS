import argparse
import json
import os
import sys
import numpy as np
import pandas as pd
import torch
from sklearn.metrics import classification_report, confusion_matrix
from transformers import AutoModelForSequenceClassification, DebertaV2Tokenizer

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODEL_DIR = os.path.join(BASE_DIR, "models", "deberta_rms")
DEFAULT_TEST_FILE = os.path.join(BASE_DIR, "data", "processed", "test.csv")

def evaluate_test_set(model_dir: str, test_file: str):
    print(f"Loading model from: {model_dir}")
    if not os.path.exists(model_dir):
        raise FileNotFoundError(f"Model directory does not exist: {model_dir}. Train the model first.")

    mapping_file = os.path.join(model_dir, "label_mapping.json")
    if not os.path.exists(mapping_file):
        raise FileNotFoundError(f"label_mapping.json not found in {model_dir}")

    with open(mapping_file, "r", encoding="utf-8") as f:
        mapping = json.load(f)

    id2label = {int(k): v for k, v in mapping["id2label"].items()}
    target_names = [id2label[i] for i in range(len(id2label))]

    tokenizer = DebertaV2Tokenizer.from_pretrained(model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(model_dir)
    model.eval()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)

    print(f"Reading test data from: {test_file}")
    test_df = pd.read_csv(test_file)
    print(f"Number of test samples: {len(test_df)}")

    all_preds = []
    all_probs = []

    # Batch prediction
    batch_size = 16
    for i in range(0, len(test_df), batch_size):
        batch_texts = test_df["input_text"].iloc[i:i+batch_size].tolist()
        inputs = tokenizer(
            batch_texts,
            padding=True,
            truncation=True,
            max_length=256,
            return_tensors="pt"
        ).to(device)

        with torch.no_grad():
            outputs = model(**inputs)
            probs = torch.softmax(outputs.logits, dim=-1).cpu().numpy()
            preds = np.argmax(probs, axis=-1)

        all_preds.extend(preds)
        all_probs.extend(probs)

    test_df["predicted_label_id"] = all_preds
    test_df["predicted_subcategory"] = [id2label[p] for p in all_preds]
    test_df["confidence"] = [float(np.max(prob)) for prob in all_probs]

    y_true = test_df["label"].tolist()
    y_pred = test_df["predicted_label_id"].tolist()

    print("\n=======================================================")
    print("              CLASSIFICATION REPORT")
    print("=======================================================\n")
    print(classification_report(y_true, y_pred, target_names=target_names, digits=4, zero_division=0))

    # Error Analysis
    misclassified = test_df[test_df["label"] != test_df["predicted_label_id"]]
    print("=======================================================")
    print(f" ERROR ANALYSIS: {len(misclassified)} / {len(test_df)} Misclassified Examples")
    print("=======================================================\n")

    if not misclassified.empty:
        for idx, row in misclassified.head(10).iterrows():
            print(f"Subject:    {row['subject']}")
            print(f"True Label: {row['subcategory']}")
            print(f"Pred Label: {row['predicted_subcategory']} (conf: {row['confidence']:.3f})")
            print(f"Desc:       {row['description'][:100]}...")
            print("-" * 50)
    else:
        print("Perfect 100% test accuracy! No misclassifications.")

def main():
    parser = argparse.ArgumentParser(description="Evaluate fine-tuned DeBERTa model on RMS test set.")
    parser.add_argument("--model_dir", type=str, default=DEFAULT_MODEL_DIR, help="Path to saved model")
    parser.add_argument("--test_file", type=str, default=DEFAULT_TEST_FILE, help="Path to test CSV")
    args = parser.parse_args()

    evaluate_test_set(args.model_dir, args.test_file)

if __name__ == "__main__":
    main()
