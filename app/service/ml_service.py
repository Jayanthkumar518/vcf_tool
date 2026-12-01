from collections import Counter
from pathlib import Path
from typing import BinaryIO
import joblib
import numpy as np
from sklearn.metrics import accuracy_score, precision_score, recall_score
from app.service.feature_engineering import EXACT_FEATURE_COLUMNS, engineer_features_from_vcf

BUNDLE_PATH = Path(__file__).resolve().parents[2] / "models" / "vcf_ml_bundle.joblib"


def predict_on_uploaded_vcf(file_obj: BinaryIO, is_gz: bool = False) -> dict:
    if not BUNDLE_PATH.exists():
        return {
            "status": "model_not_trained",
            "detail": "Trained model bundle not found. Run train_vcf_ml.py on your CSV dataset first.",
        }

    bundle = joblib.load(BUNDLE_PATH)
    trained_cols: list[str] = bundle["feature_columns"]
    class_names: list[str] = bundle["class_names"]

    # Engineer features from uploaded VCF and guarantee exact column match
    X_vcf, vcf_summary, optional_true_labels = engineer_features_from_vcf(file_obj, is_gz=is_gz)
    X_vcf = X_vcf.reindex(columns=trained_cols)
    assert list(X_vcf.columns) == trained_cols == EXACT_FEATURE_COLUMNS

    if X_vcf.empty:
        return {
            "status": "empty_variants",
            "detail": "No variant records were found in the uploaded VCF file.",
        }

    # 1. Supervised Learning Predictions on Uploaded VCF
    sup_pipe = bundle["supervised_pipeline"]
    sup_pred_indices = sup_pipe.predict(X_vcf)
    sup_labels = [class_names[int(idx)] for idx in sup_pred_indices]
    sup_counts = dict(Counter(sup_labels))

    # 2. Unsupervised K-Means Predictions on Uploaded VCF (No label column)
    X_vcf_scaled = bundle["kmeans_prep"].transform(X_vcf)
    cluster_ids = bundle["kmeans_model"].predict(X_vcf_scaled)
    cluster_to_class = bundle["cluster_to_class"]
    kmeans_labels = [class_names[cluster_to_class.get(int(c), 0)] for c in cluster_ids]
    kmeans_counts = dict(Counter(kmeans_labels))

    # Agreement between Supervised and Unsupervised predictions on uploaded VCF
    agreement = round(
        float(np.mean([s == u for s, u in zip(sup_labels, kmeans_labels)])), 4
    )

    # Use held-out test metrics from training; if VCF also contains ground-truth CLNSIG/LABEL tags,
    # compute live VCF metrics as well
    sup_metrics = dict(bundle["supervised_metrics"])
    unsup_metrics = dict(bundle["unsupervised_metrics"])

    if len(optional_true_labels) == len(X_vcf) and len(set(optional_true_labels)) > 1:
        sup_metrics["vcf_live_precision"] = round(
            float(precision_score(optional_true_labels, sup_labels, average="macro", zero_division=0)), 4
        )
        sup_metrics["vcf_live_recall"] = round(
            float(recall_score(optional_true_labels, sup_labels, average="macro", zero_division=0)), 4
        )
        sup_metrics["vcf_live_accuracy"] = round(
            float(accuracy_score(optional_true_labels, sup_labels)), 4
        )
        unsup_metrics["vcf_live_precision"] = round(
            float(precision_score(optional_true_labels, kmeans_labels, average="macro", zero_division=0)), 4
        )
        unsup_metrics["vcf_live_recall"] = round(
            float(recall_score(optional_true_labels, kmeans_labels, average="macro", zero_division=0)), 4
        )
        unsup_metrics["vcf_live_accuracy"] = round(
            float(accuracy_score(optional_true_labels, kmeans_labels)), 4
        )

    return {
        "status": "success",
        "schema_alignment": {
            "exact_match": list(X_vcf.columns) == trained_cols,
            "column_count": len(trained_cols),
            "columns": trained_cols,
        },
        "engineered_features": vcf_summary,
        "model_agreement_rate": agreement,
        "supervised": {
            "model_name": sup_metrics["model_name"],
            "predicted_class_counts": sup_counts,
            "dominant_prediction": max(sup_counts, key=sup_counts.get),
            "metrics": {
                "precision": sup_metrics["precision"],
                "recall": sup_metrics["recall"],
                "accuracy": sup_metrics["accuracy"],
            },
        },
        "unsupervised_kmeans": {
            "model_name": unsup_metrics["model_name"],
            "predicted_class_counts": kmeans_counts,
            "dominant_cluster_label": max(kmeans_counts, key=kmeans_counts.get),
            "silhouette_score": unsup_metrics.get("silhouette_score"),
            "metrics": {
                "precision": unsup_metrics["precision"],
                "recall": unsup_metrics["recall"],
                "accuracy": unsup_metrics["accuracy"],
            },
        },
    }