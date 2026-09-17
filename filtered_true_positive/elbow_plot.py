import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.cluster import KMeans
from pathlib import Path

# === 設定 ===
SAMPLE_DIR = Path(r"D:\janice_unsupervised\zarr_RD\T26w2502092\T26w2502092-A01")
OUTPUT_PNG = Path(r"D:\janice_unsupervised\filtered_true_positive\elbow.png")
K_RANGE = range(2, 11)
SAMPLE_N = 5000  # 抽樣加速，避免全量 35892 超時

# === 載入 ===
emb = pd.read_parquet(SAMPLE_DIR / "embeddings.parquet")
X = emb.drop(columns=["cell_id"]).values
print(f"Original: {X.shape}")

# 抽樣
rng = np.random.default_rng(42)
if len(X) > SAMPLE_N:
    idx = rng.choice(len(X), SAMPLE_N, replace=False)
    X = X[idx]
print(f"Sampled: {X.shape}")

# === 計算 inertia ===
inertias = []
for k in K_RANGE:
    km = KMeans(n_clusters=k, random_state=42, n_init=10)
    km.fit(X)
    inertias.append(km.inertia_)
    print(f"K={k}, inertia={km.inertia_:.0f}")

# === 畫圖 ===
plt.figure(figsize=(6, 4))
plt.plot(list(K_RANGE), inertias, "bo-")
plt.xlabel("K")
plt.ylabel("WCSS")
plt.title(f"Elbow Method - WCSS vs K ({SAMPLE_DIR.name}, n={len(X)})")
plt.xticks(list(K_RANGE))
plt.grid(True, alpha=0.3)
plt.tight_layout()
plt.savefig(OUTPUT_PNG, dpi=150)
print(f"Saved: {OUTPUT_PNG}")
