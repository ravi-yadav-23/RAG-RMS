import argparse
import json
import os
import sys

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

from predictor import RMSClassifier

def main():
    parser = argparse.ArgumentParser(description="Run quick sample inference using trained RMSClassifier.")
    parser.add_argument("--subject", type=str, required=True, help="Ticket subject")
    parser.add_argument("--description", type=str, required=True, help="Ticket description")
    parser.add_argument("--top_k", type=int, default=3, help="Number of top predictions to display")
    args = parser.parse_args()

    classifier = RMSClassifier()
    result = classifier.predict(args.subject, args.description, top_k=args.top_k)

    print("\n=======================================================")
    print("                RMS PREDICTION RESULT")
    print("=======================================================")
    print(f"Subject:        {args.subject}")
    print(f"Description:    {args.description}")
    print("-------------------------------------------------------")
    print(f"Master Category: {result['master_category']}")
    print(f"Subcategory:     {result['subcategory']}")
    print(f"Confidence:      {result['confidence'] * 100:.1f}%")
    print(f"Is Confident:    {result['is_confident']}")
    print("-------------------------------------------------------")
    print("Top Alternative Predictions:")
    for rank, alt in enumerate(result["top_k"], start=1):
        print(f"  {rank}. [{alt['master_category']}] {alt['subcategory']} ({alt['confidence'] * 100:.1f}%)")
    print("=======================================================\n")

if __name__ == "__main__":
    main()
