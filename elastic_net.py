# PRACTICE L1, L2 AND ELASTIC REGULARIZATIONS

# IMPORTING LIBRARIES
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sklearn.datasets import make_classification
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score
)

try:
    get_ipython()
except NameError:
    display = print


# GENERATE SYNTHETIC GENE EXPRESSION DATA
X, y = make_classification(
    n_samples=300,
    n_features=500,
    n_informative=15,
    n_redundant=20,
    n_repeated=0,
    n_classes=2,
    random_state=42
)

gene_names = [f"Gene_{i+1}" for i in range(500)]
df = pd.DataFrame(X, columns=gene_names)
df["Class"] = y
print("Dataset shape:", df.shape)
display(df.head())


# SPLIT DATASET
X = df.drop("Class", axis=1)
y = df["Class"]
X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.2,
    random_state=42,
    stratify=y
)
print("Training samples:", X_train.shape)
print("Testing samples:", X_test.shape)


# TRAIN 3 DIFFERENT MODELS
models = {
    "L1 (Lasso)": LogisticRegression(
        penalty="l1",
        solver="saga",
        C=0.1,
        max_iter=10000,
        random_state=42
    ),
    "L2 (Ridge)": LogisticRegression(
        penalty="l2",
        solver="saga",
        C=0.1,
        max_iter=10000,
        random_state=42
    ),
    "Elastic Net": LogisticRegression(
        penalty="elasticnet",
        solver="saga",
        C=0.1,
        l1_ratio=0.5,
        max_iter=10000,
        random_state=42
    )
}


# ADD FEATURE SCALING AND TRAIN
trained_models = {}
for name, model in models.items():
    pipeline = Pipeline([
        ("scaler", StandardScaler()),
        ("classifier", model)
    ])
    pipeline.fit(X_train, y_train)
    trained_models[name] = pipeline
    print(name, "training completed")


# COMPARE RESULTS
results = []
for name, model in trained_models.items():
    predictions = model.predict(X_test)
    results.append({
        "Model": name,
        "Accuracy": accuracy_score(
            y_test, predictions
        ),
        "Precision": precision_score(
            y_test, predictions
        ),
        "Recall": recall_score(
            y_test, predictions
        ),
        "F1 Score": f1_score(
            y_test, predictions
        )
    })
results_df = pd.DataFrame(results)
display(results_df.round(3))


# VISUALISE FEATURE SELECTION
coefficient_data = {}
for name, model in trained_models.items():
    coefficients = model.named_steps[
        "classifier"
    ].coef_[0]
    coefficient_data[name] = coefficients
    nonzero = np.sum(
        np.abs(coefficients) > 1e-6
    )
    print(
        name,
        "Non-zero features:",
        nonzero,
        "/ 500"
    )


# VISUALISE NUMBER OF RETAINED FEATURES
feature_counts = {}
for name, coefficients in coefficient_data.items():
    feature_counts[name] = np.sum(
        np.abs(coefficients) > 1e-6
    )
plt.figure(figsize=(9, 5))
plt.bar(
    feature_counts.keys(),
    feature_counts.values()
)
plt.ylabel("Number of non-zero coefficients")
plt.title("Feature retention: L1 vs L2 vs Elastic Net")
plt.show()


# DEMONSTRATE EFFECT OF REGULARIZATION STRENGTH
C_values = [0.001, 0.01, 0.1, 1, 10, 100]
nonzero_counts = []
for C_value in C_values:
    model = Pipeline([
        ("scaler", StandardScaler()),
        ("classifier", LogisticRegression(
            penalty="l1",
            solver="saga",
            C=C_value,
            max_iter=10000,
            random_state=42
        ))
    ])
    model.fit(X_train, y_train)
    coefficients = model.named_steps[
        "classifier"
    ].coef_[0]
    nonzero_counts.append(
        np.sum(np.abs(coefficients) > 1e-6)
    )
plt.figure(figsize=(9, 5))
plt.plot(
    C_values,
    nonzero_counts,
    marker="o"
)
plt.xscale("log")
plt.xlabel("C (inverse regularization strength)")
plt.ylabel("Number of non-zero coefficients")
plt.title("Effect of regularization strength on L1")
plt.grid(True)
plt.show()
