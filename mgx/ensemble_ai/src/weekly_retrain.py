"""Manual weekly retraining checklist entry point; not a scheduler."""
import argparse


def main():
    parser = argparse.ArgumentParser(
        description="Print the manual MGX model retraining and review checklist."
    )
    parser.parse_args()
    print("1. Freeze a timestamped, single-symbol historical data snapshot.")
    print("2. Run: python -m src.train --csv SNAPSHOT.csv --out artifacts")
    print("3. Run evaluation on an untouched, later holdout snapshot.")
    print("4. Inspect data quality, calibration, drawdown, turnover and costs.")
    print("5. Promote only after independent human review and explicit approval.")
    print("This command does not schedule, train, promote or deploy models.")


if __name__ == "__main__":
    main()
