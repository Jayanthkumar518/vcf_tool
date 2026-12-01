from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import KMeans
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_score,
    recall_score,
    silhouette_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler
from app.service.feature_engineering import EXACT_FEATURE_COLUMNS, engineer_features_from_csv

MODEL_DIR = Path("models")
MODEL_DIR.mkdir(exist_ok=True)
BUNDLE_PATH = MODEL_DIR / "vcf_ml_bundle.joblib"


def map_clusters_to_classes(y_true: np.ndarray, clusters: np.ndarray, n_classes: int) -> dict[int, int]:
    """Maps unsupervised cluster IDs to true class indices via Hungarian matching for metric evaluation."""
    cm = confusion_matrix(y_true, clusters, labels=list(range(n_classes)))
    row_ind, col_ind = linear_sum_assignment(-cm)
    return {int(c): int(r) for r, c in zip(row_ind, col_ind)}


def train_pipeline(csv_path: str) -> None:
    df = pd.read_csv(csv_path)
    df.columns = [c.strip() for c in df.columns]

    if "label" not in df.columns:
        raise ValueError(f"Expected 'label' column in CSV, found: {list(df.columns)}")

    # 1. Feature Engineering (Produces exact 17 columns shared with VCF inference)
    X, csv_summary = engineer_features_from_csv(df)
    assert list(X.columns) == EXACT_FEATURE_COLUMNS

    label_encoder = LabelEncoder()
    y = label_encoder.fit_transform(df["label"].astype(str).str.strip())
    class_names = [str(c) for c in label_encoder.classes_]
    n_classes = len(class_names)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42, stratify=y
    )

    # ------------------------------------------------------------------
    # 2. SUPERVISED LEARNING
    # ------------------------------------------------------------------
    candidates = {
        "Random Forest": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestClassifier(n_estimators=200, random_state=42)),
        ]),
        "Gradient Boosting": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", GradientBoostingClassifier(random_state=42)),
        ]),
        "Logistic Regression": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=2000, random_state=42)),
        ]),
    }

    best_pipe = None
    best_acc = -1.0
    supervised_metrics = {}

    for name, pipe in candidates.items():
        pipe.fit(X_train, y_train)
        preds = pipe.predict(X_test)
        acc = float(accuracy_score(y_test, preds))
        if acc > best_acc:
            best_acc = acc
            best_pipe = pipe
            supervised_metrics = {
                "model_name": name,
                "precision": round(float(precision_score(y_test, preds, average="macro", zero_division=0)), 4),
                "recall": round(float(recall_score(y_test, preds, average="macro", zero_division=0)), 4),
                "accuracy": round(acc, 4),
            }

    print("\n=== SUPERVISED LEARNING EVALUATION ===")
    print(supervised_metrics)
    print(classification_report(y_test, best_pipe.predict(X_test), target_names=class_names))

    # ------------------------------------------------------------------
    # 3. UNSUPERVISED LEARNING: K-MEANS CLUSTERING (Label column removed)
    # ------------------------------------------------------------------
    X_train_unlabeled = X_train.copy()  # Strictly no label column
    X_test_unlabeled = X_test.copy()

    kmeans_prep = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    X_train_scaled = kmeans_prep.fit_transform(X_train_unlabeled)
    X_test_scaled = kmeans_prep.transform(X_test_unlabeled)

    kmeans = KMeans(n_clusters=n_classes, n_init=20, random_state=42)
    train_clusters = kmeans.fit_predict(X_train_scaled)
    test_clusters = kmeans.predict(X_test_scaled)

    cluster_to_class = map_clusters_to_classes(y_train, train_clusters, n_classes)
    test_mapped = np.array([cluster_to_class.get(int(c), 0) for c in test_clusters])

    sil = round(float(silhouette_score(X_train_scaled, train_clusters)), 4) if len(set(train_clusters)) > 1 else None
    unsupervised_metrics = {
        "model_name": f"K-Means Clustering (k={n_classes})",
        "precision": round(float(precision_score(y_test, test_mapped, average="macro", zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, test_mapped, average="macro", zero_division=0)), 4),
        "accuracy": round(float(accuracy_score(y_test, test_mapped)), 4),
        "silhouette_score": sil,
    }

    print("\n=== UNSUPERVISED K-MEANS EVALUATION (LABEL REMOVED) ===")
    print(unsupervised_metrics)

    bundle = {
        "feature_columns": EXACT_FEATURE_COLUMNS,
        "class_names": class_names,
        "csv_summary": csv_summary,
        "supervised_pipeline": best_pipe,
        "supervised_metrics": supervised_metrics,
        "kmeans_prep": kmeans_prep,
        "kmeans_model": kmeans,
        "cluster_to_class": cluster_to_class,
        "unsupervised_metrics": unsupervised_metrics,
    }
    joblib.dump(bundle, BUNDLE_PATH)
    print(f"\nSaved trained models to {BUNDLE_PATH}")


if __name__ == "__main__":
    # Replace with the exact filename of your attached CSV dataset:
    train_pipeline("synthetic_genomic_variant_training_dataset.csv")