import os
from dataclasses import dataclass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

@dataclass
class TrainingConfig:
    # Model
    model_name_or_path: str = "microsoft/deberta-v3-small"
    max_length: int = 96  # 99% of complaints are under 35 words; 96 covers 100% while speeding up CPU training ~4x

    # Data paths
    train_file: str = os.path.join(BASE_DIR, "data", "processed", "train.csv")
    val_file: str = os.path.join(BASE_DIR, "data", "processed", "val.csv")
    test_file: str = os.path.join(BASE_DIR, "data", "processed", "test.csv")
    mapping_file: str = os.path.join(BASE_DIR, "data", "processed", "label_mapping.json")
    output_dir: str = os.path.join(BASE_DIR, "models", "deberta_rms")

    # Training Hyperparameters
    batch_size: int = 16
    learning_rate: float = 3e-5
    num_train_epochs: int = 4
    weight_decay: float = 0.01
    warmup_ratio: float = 0.1
    seed: int = 42

    # Evaluation & Checkpointing
    evaluation_strategy: str = "epoch"
    save_strategy: str = "epoch"
    metric_for_best_model: str = "macro_f1"
    greater_is_better: bool = True
    save_total_limit: int = 1
