import argparse
import json
import os
import shutil
import sys
import numpy as np
import pandas as pd
import torch
from datasets import Dataset
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
from transformers import (
    AutoConfig,
    AutoModelForSequenceClassification,
    AutoTokenizer,
    DebertaV2Tokenizer,
    DataCollatorWithPadding,
    Trainer,
    TrainingArguments,
    set_seed,
)

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

from config import TrainingConfig

def compute_metrics(eval_pred):
    logits, labels = eval_pred
    preds = np.argmax(logits, axis=-1)
    acc = accuracy_score(labels, preds)
    precision, recall, macro_f1, _ = precision_recall_fscore_support(labels, preds, average="macro", zero_division=0)
    _, _, weighted_f1, _ = precision_recall_fscore_support(labels, preds, average="weighted", zero_division=0)
    return {
        "accuracy": acc,
        "macro_f1": macro_f1,
        "weighted_f1": weighted_f1,
        "precision": precision,
        "recall": recall
    }

def train_model(config: TrainingConfig):
    set_seed(config.seed)

    # 1. Load label mappings
    if not os.path.exists(config.mapping_file):
        raise FileNotFoundError(f"Mapping file not found at {config.mapping_file}. Run clean_and_split.py first.")

    with open(config.mapping_file, "r", encoding="utf-8") as f:
        mapping_data = json.load(f)

    # id2label needs keys as int or str
    id2label = {int(k): v for k, v in mapping_data["id2label"].items()}
    label2id = mapping_data["label2id"]
    num_classes = mapping_data["num_classes"]

    print(f"Loaded {num_classes} classes from {config.mapping_file}")

    # 2. Load processed datasets
    if not os.path.exists(config.train_file) or not os.path.exists(config.val_file):
        raise FileNotFoundError("Processed train or val CSV not found. Run clean_and_split.py first.")

    train_df = pd.read_csv(config.train_file)
    val_df = pd.read_csv(config.val_file)

    print(f"Train samples: {len(train_df)} | Validation samples: {len(val_df)}")

    # 3. Initialize Tokenizer & Model
    print(f"Initializing model and tokenizer: {config.model_name_or_path}...")
    tokenizer = DebertaV2Tokenizer.from_pretrained(config.model_name_or_path)

    model_config = AutoConfig.from_pretrained(
        config.model_name_or_path,
        num_labels=num_classes,
        id2label=id2label,
        label2id=label2id
    )

    model = AutoModelForSequenceClassification.from_pretrained(
        config.model_name_or_path,
        config=model_config
    )

    # 4. Prepare HF Datasets & Tokenization
    def tokenize_function(examples):
        return tokenizer(
            examples["input_text"],
            truncation=True,
            max_length=config.max_length
        )

    train_ds = Dataset.from_pandas(train_df[["input_text", "label"]])
    val_ds = Dataset.from_pandas(val_df[["input_text", "label"]])

    tokenized_train = train_ds.map(tokenize_function, batched=True)
    tokenized_val = val_ds.map(tokenize_function, batched=True)

    data_collator = DataCollatorWithPadding(tokenizer=tokenizer)

    # 5. Training Arguments
    use_fp16 = torch.cuda.is_available()

    training_args = TrainingArguments(
        output_dir=os.path.join(config.output_dir, "checkpoints"),
        eval_strategy=config.evaluation_strategy,
        save_strategy=config.save_strategy,
        learning_rate=config.learning_rate,
        per_device_train_batch_size=config.batch_size,
        per_device_eval_batch_size=config.batch_size,
        num_train_epochs=config.num_train_epochs,
        weight_decay=config.weight_decay,
        warmup_ratio=config.warmup_ratio,
        load_best_model_at_end=True,
        metric_for_best_model=config.metric_for_best_model,
        greater_is_better=config.greater_is_better,
        save_total_limit=config.save_total_limit,
        fp16=use_fp16,
        logging_steps=20,
        report_to="none"
    )

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=tokenized_train,
        eval_dataset=tokenized_val,
        tokenizer=tokenizer,
        data_collator=data_collator,
        compute_metrics=compute_metrics,
    )

    print("\n--- Starting DeBERTa Fine-tuning ---")
    trainer.train()

    # 6. Save final artifacts
    print(f"\nSaving best model and tokenizer to {config.output_dir}...")
    os.makedirs(config.output_dir, exist_ok=True)
    trainer.save_model(config.output_dir)
    tokenizer.save_pretrained(config.output_dir)

    # Copy mapping file into model folder for portable deployment
    dest_mapping = os.path.join(config.output_dir, "label_mapping.json")
    shutil.copyfile(config.mapping_file, dest_mapping)
    print(f"Exported self-contained artifacts to: {config.output_dir}")

def main():
    parser = argparse.ArgumentParser(description="Fine-tune DeBERTa for RMS ticket classification.")
    parser.add_argument("--epochs", type=int, default=None, help="Number of training epochs")
    parser.add_argument("--batch_size", type=int, default=None, help="Batch size per device")
    parser.add_argument("--lr", type=float, default=None, help="Learning rate")
    args = parser.parse_args()

    cfg = TrainingConfig()
    if args.epochs is not None:
        cfg.num_train_epochs = args.epochs
    if args.batch_size is not None:
        cfg.batch_size = args.batch_size
    if args.lr is not None:
        cfg.learning_rate = args.lr

    train_model(cfg)

if __name__ == "__main__":
    main()
