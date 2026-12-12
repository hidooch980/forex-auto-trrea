import numpy as np

def build_mlp():
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import Pipeline
    from sklearn.neural_network import MLPClassifier

    return Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
        ("model", MLPClassifier(hidden_layer_sizes=(128,64,32,16),
          activation="relu", alpha=1e-4, learning_rate_init=3e-4,
          early_stopping=False,
          max_iter=250, random_state=42))
    ])

def build_xgb():
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from xgboost import XGBClassifier

    return Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("model", XGBClassifier(
            n_estimators=500, max_depth=4, learning_rate=0.025,
            subsample=0.8, colsample_bytree=0.8,
            objective="multi:softprob", num_class=3,
            eval_metric="mlogloss", reg_lambda=3,
            random_state=42, n_jobs=4))
    ])

def build_lstm(sequence_length, n_features):
    if (isinstance(sequence_length, bool) or not isinstance(sequence_length, int)
            or sequence_length < 1):
        raise ValueError("sequence_length must be a positive integer")
    if isinstance(n_features, bool) or not isinstance(n_features, int) or n_features < 1:
        raise ValueError("n_features must be a positive integer")
    import tensorflow as tf
    from tensorflow import keras

    tf.keras.utils.set_random_seed(42)
    model = keras.Sequential([
        keras.layers.Input(shape=(sequence_length, n_features)),
        keras.layers.LSTM(64, return_sequences=True),
        keras.layers.Dropout(0.25),
        keras.layers.LSTM(32),
        keras.layers.Dense(24, activation="relu"),
        keras.layers.Dropout(0.2),
        keras.layers.Dense(3, activation="softmax")
    ])
    model.compile(optimizer=keras.optimizers.Adam(learning_rate=3e-4),
                  loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    return model

def sequences(x, y, length=64):
    if isinstance(length, bool) or not isinstance(length, int) or length < 1:
        raise ValueError("sequence length must be a positive integer")
    a = np.asarray(x, dtype="float32")
    raw_y = np.asarray(y)
    if a.ndim != 2 or raw_y.ndim != 1 or len(a) != len(raw_y):
        raise ValueError("sequence features and labels must be aligned 2D/1D arrays")
    if (not np.issubdtype(raw_y.dtype, np.number)
            or not np.isfinite(raw_y).all()
            or not np.isin(raw_y, [0, 1, 2]).all()):
        raise ValueError("sequence labels must be finite classes 0, 1, 2")
    b = raw_y.astype("int64")
    xs, ys, end_idx = [], [], []
    for i in range(length - 1, len(a)):
        if np.isfinite(a[i-length+1:i+1]).all():
            xs.append(a[i-length+1:i+1])
            ys.append(b[i])
            end_idx.append(i)
    if not xs:
        return (np.empty((0, length, a.shape[1]), dtype="float32"),
                np.empty((0,), dtype="int64"),
                np.empty((0,), dtype="int64"))
    return np.asarray(xs), np.asarray(ys), np.asarray(end_idx)
