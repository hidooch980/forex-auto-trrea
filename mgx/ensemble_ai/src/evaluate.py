import argparse, json
from pathlib import Path
import joblib
from tensorflow import keras
from .data import load_frame,make_features,make_labels
from .models import sequences
from .ensemble import soft_vote
from .metrics import report
from .registry import _validate_candidate

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--csv",required=True)
    ap.add_argument("--model-dir",required=True); a=ap.parse_args()
    d=Path(a.model_dir)
    _validate_candidate(d)
    m=json.loads((d/"manifest.json").read_text(encoding="utf-8"))
    df=load_frame(a.csv)
    all_features=make_features(df)
    feature_names=m["feature_names"]
    missing=[name for name in feature_names if name not in all_features.columns]
    if missing:
        raise ValueError(f"Holdout data is missing model features: {missing}")
    X=all_features[feature_names]
    y=make_labels(df)
    valid=y.notna() & X.notna().all(axis=1); X=X.loc[valid].reset_index(drop=True); y=y.loc[valid].to_numpy()
    n=len(X); start=int(n*.85)
    # This evaluates the final 15% only when model was trained on an earlier snapshot.
    if start >= n: raise ValueError("No holdout rows")
    mlp=joblib.load(d/"mlp.joblib"); xgb=joblib.load(d/"xgb.joblib")
    imp=joblib.load(d/"imputer.joblib"); sc=joblib.load(d/"scaler.joblib")
    z=sc.transform(imp.transform(X))
    sx,sy,idx=sequences(z,y,64); mask=idx>=start
    if not mask.any():
        raise ValueError("No complete sequence windows in the later holdout")
    lstm=keras.models.load_model(d/"lstm.keras")
    p=soft_vote([mlp.predict_proba(X.iloc[idx[mask]]),
                 lstm.predict(sx[mask],verbose=0),
                 xgb.predict_proba(X.iloc[idx[mask]])],m["ensemble_weights"])
    print(json.dumps(report(y[idx[mask]],p),indent=2))
if __name__=="__main__": main()
