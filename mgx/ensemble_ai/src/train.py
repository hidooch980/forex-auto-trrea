import argparse, json, os, shutil, tempfile
from pathlib import Path
import joblib, numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from .data import load_frame, make_features, make_labels, purged_temporal_boundaries
from .models import build_mlp, build_xgb, build_lstm, sequences
from .ensemble import choose_weights, soft_vote
from .metrics import report
from .registry import write_manifest

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--csv",required=True); ap.add_argument("--out",default="artifacts")
    args=ap.parse_args()
    df=load_frame(args.csv); X=make_features(df); y=make_labels(df)
    valid=y.notna() & X.notna().all(axis=1)
    X=X.loc[valid].reset_index(drop=True); y=y.loc[valid].astype("int64").to_numpy()
    if len(X)<1500: raise ValueError("Need >=1500 clean rows for this starter workflow")
    # Purge horizon rows at split boundaries so labels cannot read into the next partition.
    n=len(X); train_end, validation_start, validation_end, test_start, test_end = (
        purged_temporal_boundaries(n, horizon=5)
    )
    xtr=X.iloc[:train_end]
    ytr=y[:train_end]
    y_validation=y[validation_start:validation_end]
    y_test=y[test_start:test_end]
    for partition_name, labels in (
        ("train", ytr), ("validation", y_validation), ("test", y_test)
    ):
        if set(np.unique(labels).tolist()) != {0, 1, 2}:
            raise ValueError(f"{partition_name} partition must contain all three target classes")
    mlp=build_mlp().fit(xtr,ytr)
    xgb=build_xgb().fit(xtr,ytr)
    # LSTM uses train-only imputer/scaler; validation/holdout transformed with same fit.
    imp=SimpleImputer(strategy="median"); sc=StandardScaler()
    ztr=sc.fit_transform(imp.fit_transform(xtr))
    zall=sc.transform(imp.transform(X))
    seq_x,seq_y,idx=sequences(zall,y,64)
    trmask=idx<train_end
    vmask=(idx>=validation_start)&(idx<validation_end)
    temask=(idx>=test_start)&(idx<test_end)
    if not trmask.any() or not vmask.any() or not temask.any():
        raise ValueError("Insufficient sequence samples after purged temporal splits")
    lstm=build_lstm(64,ztr.shape[1])
    lstm.fit(seq_x[trmask],seq_y[trmask],epochs=25,batch_size=64,
             validation_data=(seq_x[vmask],seq_y[vmask]),callbacks=[
                 __import__("tensorflow").keras.callbacks.EarlyStopping(
                   patience=4,restore_best_weights=True)],verbose=0)
    # Align tree/MLP validation predictions to sequence end indices.
    val_idx=idx[vmask]; test_idx=idx[temask]
    p_val=[mlp.predict_proba(X.iloc[val_idx]), lstm.predict(seq_x[vmask],verbose=0),
           xgb.predict_proba(X.iloc[val_idx])]
    weights=choose_weights(y[val_idx],p_val)
    p_test=[mlp.predict_proba(X.iloc[test_idx]),lstm.predict(seq_x[temask],verbose=0),
            xgb.predict_proba(X.iloc[test_idx])]
    p=soft_vote(p_test,weights); metrics=report(y[test_idx],p)
    output_root=Path(args.out)
    output_root.mkdir(parents=True,exist_ok=True)
    out=Path(tempfile.mkdtemp(prefix=".candidate-",dir=output_root))
    candidate=output_root/"candidate"
    backup=output_root/".candidate.previous"
    try:
        joblib.dump(mlp,out/"mlp.joblib"); joblib.dump(xgb,out/"xgb.joblib")
        joblib.dump(imp,out/"imputer.joblib"); joblib.dump(sc,out/"scaler.joblib")
        lstm.save(out/"lstm.keras")
        write_manifest(out,metrics,X.columns.tolist(),weights)
        if backup.exists():
            shutil.rmtree(backup)
        if candidate.exists():
            os.replace(candidate,backup)
        try:
            os.replace(out,candidate)
        except Exception:
            if backup.exists() and not candidate.exists():
                os.replace(backup,candidate)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        if out.exists():
            shutil.rmtree(out,ignore_errors=True)
    print(json.dumps(metrics,indent=2))
if __name__=="__main__": main()
