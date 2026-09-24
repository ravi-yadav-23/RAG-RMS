import json
import os
import sys
from typing import Any, Dict, List, Optional
import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, DebertaV2Tokenizer

# Preprocessing helper
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

from preprocessing.text_normalizer import format_input_text

DEFAULT_MODEL_DIR = os.path.join(parent_dir, "models", "deberta_rms")

class RMSClassifier:
    """
    Standalone inference engine for RMS ticket category prediction.
    Takes student subject & description and predicts the canonical master category and subcategory.
    """

    def __init__(self, model_dir: str = DEFAULT_MODEL_DIR, device: Optional[str] = None):
        self.model_dir = model_dir
        if not os.path.exists(model_dir):
            raise FileNotFoundError(f"Model directory not found at {model_dir}. Please train the model first.")

        mapping_path = os.path.join(model_dir, "label_mapping.json")
        if not os.path.exists(mapping_path):
            raise FileNotFoundError(f"Label mapping not found at {mapping_path}")

        with open(mapping_path, "r", encoding="utf-8") as f:
            mapping = json.load(f)

        self.id2label = {int(k): v for k, v in mapping["id2label"].items()}
        self.label2id = mapping["label2id"]
        self.label2master = mapping.get("label2master", {})
        self.num_classes = len(self.id2label)

        if device:
            self.device = torch.device(device)
        else:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        print(f"Loading RMSClassifier on {self.device} from: {self.model_dir}")
        self.tokenizer = DebertaV2Tokenizer.from_pretrained(self.model_dir)
        self.model = AutoModelForSequenceClassification.from_pretrained(self.model_dir)
        self.model.to(self.device)
        self.model.eval()

    def predict(self, subject: str, description: str, top_k: int = 3) -> Dict[str, Any]:
        """
        Predict category for a given student ticket.
        """
        input_text = format_input_text(subject, description)
        inputs = self.tokenizer(
            input_text,
            padding=True,
            truncation=True,
            max_length=256,
            return_tensors="pt"
        ).to(self.device)

        with torch.no_grad():
            outputs = self.model(**inputs)
            logits = outputs.logits
            probs = torch.softmax(logits, dim=-1).cpu().numpy()[0]

        top_indices = np.argsort(probs)[::-1][:top_k]
        top_k_results: List[Dict[str, Any]] = []

        for idx in top_indices:
            subcat = self.id2label[int(idx)]
            master = self.label2master.get(subcat, "Unknown")
            top_k_results.append({
                "master_category": master,
                "subcategory": subcat,
                "confidence": round(float(probs[idx]), 4)
            })

        best = top_k_results[0]
        return {
            "master_category": best["master_category"],
            "subcategory": best["subcategory"],
            "confidence": best["confidence"],
            "is_confident": best["confidence"] >= 0.60,
            "top_k": top_k_results
        }
