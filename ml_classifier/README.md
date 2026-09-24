# RMS ML Classifier (DeBERTa-v3)

A standalone machine learning module for university ticket/complaint classification across 10 high-volume RMS categories.

This module operates independently from the Stage 1 RAG chatbot, allowing training, evaluation, and inference experiments without risking existing functionality.

---


## 1. Directory Structure

```
ml_classifier/
├── data/
│   ├── raw/
│   │   └── synthetic_samples.csv        # Place raw ~500 sample dataset here
│   └── processed/
│       ├── train.csv                    # Stratified train set (70%)
│       ├── val.csv                      # Stratified validation set (15%)
│       ├── test.csv                     # Stratified test set (15%)
│       └── label_mapping.json           # ID <-> Label mappings
├── preprocessing/
│   ├── clean_and_split.py               # Data cleaner & stratified splitter
│   └── text_normalizer.py               # Text cleaning & sequence merger
├── training/
│   ├── config.py                        # Hyperparameters & model settings
│   ├── train.py                         # DeBERTa fine-tuning script
│   └── evaluate.py                      # Accuracy, F1, Confusion Matrix
├── inference/
│   ├── predictor.py                     # RMSClassifier inference engine
│   └── run_sample_inference.py          # Quick CLI test runner
├── models/
│   └── deberta_rms/                     # Saved model checkpoints & tokenizer
├── notebooks/
│   └── explore_data.ipynb               # EDA & distribution checks
├── requirements.txt                     # Dependencies
└── README.md
```

---

## 2. The 10 Target Classes

| # | Master Category | Subcategory |
|---|---|---|
| 1 | `Examination` | `Results - Theory/ETP Exams` |
| 2 | `Examination` | `Reappear Registration / Re-evaluation` |
| 3 | `Academics` | `Student Attendance` |
| 4 | `Academics` | `Continuous Assessment (CA)` |
| 5 | `IT-Network/Internet/Wi-fi/UMS` | `UMS Password` |
| 6 | `IT-Network/Internet/Wi-fi/UMS` | `Wi-Fi Signals/Connectivity/Any Other` |
| 7 | `Fee and Accounts` | `Tuition/Hostel Fee not updated` |
| 8 | `PEP` | `PEP Classes-Duty Leaves` |
| 9 | `Placements` | `Drive Registration / Results` |
| 10 | `Residential Services` | `Hostel Allotment` |

---

## 3. Workflow Steps

### Step 1: Install Dependencies
```bash
pip install -r ml_classifier/requirements.txt
```

### Step 2: Place Data
Save your synthetic samples in:
`ml_classifier/data/raw/synthetic_samples.csv`
Required columns: `subject,description,master_category,subcategory`

### Step 3: Clean & Split
```bash
python ml_classifier/preprocessing/clean_and_split.py
```

### Step 4: Fine-tune DeBERTa
```bash
python ml_classifier/training/train.py
```

### Step 5: Evaluate Performance
```bash
python ml_classifier/training/evaluate.py
```

### Step 6: Test Inference
```bash
python ml_classifier/inference/run_sample_inference.py --subject "Hostel Wi-Fi down" --description "Cannot connect to Wi-Fi in Block 34 since morning."
```
