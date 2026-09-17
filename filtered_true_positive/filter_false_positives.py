"""
False Positive Filtering using K-Means + μ+2σ threshold(95% confidence interval)
Processes all samples in zarr_RD, outputs filtered data to filtered_true_positive/
"""

import os
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from pathlib import Path
import warnings
warnings.filterwarnings('ignore')


# ============================================
# CONFIGURATION
# ============================================
ZARR_RD_ROOT = Path(r"D:\janice_unsupervised\zarr_RD")
OUTPUT_ROOT = Path(r"D:\janice_unsupervised\filtered_true_positive")
K_CLUSTERS = 3  # 可根據 elbow method 調整
RANDOM_STATE = 42
N_INIT = 10


# ============================================
# HELPER FUNCTIONS
# ============================================
def find_sample_dirs(root: Path):
    """找出所有包含 embeddings.parquet 的樣本資料夾"""
    sample_dirs = []
    for exp_dir in root.iterdir():
        if not exp_dir.is_dir():
            continue
        for sub_dir in exp_dir.iterdir():
            if sub_dir.is_dir() and (sub_dir / "embeddings.parquet").exists():
                sample_dirs.append(sub_dir)
    return sample_dirs


def load_sample_data(sample_dir: Path):
    """載入單一樣本的所有資料"""
    emb = pd.read_parquet(sample_dir / "embeddings.parquet")
    crops = np.load(sample_dir / "crops.npy")
    crops_g = np.load(sample_dir / "crops_minmax_gaussian.npy")
    masks = np.load(sample_dir / "masks.npy")
    cell_ids = np.load(sample_dir / "cell_ids.npy")

    # 檢查形狀一致
    n = len(cell_ids)
    assert len(emb) == n == len(crops) == len(crops_g) == len(masks), \
        f"Shape mismatch in {sample_dir}"

    X = emb.drop(columns=["cell_id"]).values
    return X, emb, crops, crops_g, masks, cell_ids


def filter_sample(X, emb, crops, crops_g, masks, cell_ids, k=K_CLUSTERS):
    """對單一樣本做 K-Means + μ+2σ 過濾"""
    # K-Means
    kmeans = KMeans(n_clusters=k, random_state=RANDOM_STATE, n_init=N_INIT)
    kmeans.fit(X)

    # 距離到最近中心
    distances = np.min(kmeans.transform(X), axis=1)

    # μ + 2σ 閾值
    threshold = distances.mean() + 2 * distances.std()
    is_good = distances <= threshold

    # 過濾所有資料
    filtered = {
        "cell_ids": cell_ids[is_good],
        "crops": crops[is_good],
        "crops_g": crops_g[is_good],
        "masks": masks[is_good],
        "embeddings": emb[is_good].copy(),
        "distances": distances[is_good],
        "labels": kmeans.labels_[is_good],
        "threshold": threshold,
        "n_original": len(cell_ids),
        "n_filtered": is_good.sum(),
        "n_removed": (~is_good).sum(),
    }
    filtered["embeddings"]["cluster_label"] = filtered["labels"]
    filtered["embeddings"]["distance_to_center"] = filtered["distances"]

    return filtered


def save_filtered(sample_dir: Path, filtered: dict, output_root: Path):
    """儲存過濾結果，保持原始資料夾結構"""
    # 保持相對路徑：如 T26w2502092/T26w2502092-A01
    rel_path = sample_dir.relative_to(ZARR_RD_ROOT)
    out_dir = output_root / rel_path
    out_dir.mkdir(parents=True, exist_ok=True)

    np.save(out_dir / "cell_ids_filtered.npy", filtered["cell_ids"])
    np.save(out_dir / "crops_filtered.npy", filtered["crops"])
    np.save(out_dir / "crops_minmax_gaussian_filtered.npy", filtered["crops_g"])
    np.save(out_dir / "masks_filtered.npy", filtered["masks"])
    filtered["embeddings"].to_parquet(out_dir / "embeddings_filtered.parquet")

    # 記錄統計
    stats_file = out_dir / "filter_stats.txt"
    with open(stats_file, "w") as f:
        f.write(f"Sample: {rel_path}\n")
        f.write(f"Original cells: {filtered['n_original']}\n")
        f.write(f"Filtered cells: {filtered['n_filtered']}\n")
        f.write(f"Removed (false positives): {filtered['n_removed']}\n")
        f.write(f"Threshold (μ+2σ): {filtered['threshold']:.4f}\n")
        f.write(f"K clusters: {K_CLUSTERS}\n")

    print(f"  ✓ {rel_path}: {filtered['n_original']} → {filtered['n_filtered']} "
          f"(removed {filtered['n_removed']}, threshold={filtered['threshold']:.2f})")


# ============================================
# MAIN
# ============================================
def main():
    print("=" * 60)
    print("False Positive Filtering: K-Means + μ+2σ")
    print("=" * 60)
    print(f"Input:  {ZARR_RD_ROOT}")
    print(f"Output: {OUTPUT_ROOT}")
    print(f"K clusters: {K_CLUSTERS}")
    print()

    sample_dirs = find_sample_dirs(ZARR_RD_ROOT)
    print(f"Found {len(sample_dirs)} samples to process\n")

    total_original = 0
    total_filtered = 0

    for i, sample_dir in enumerate(sample_dirs, 1):
        print(f"[{i}/{len(sample_dirs)}] Processing {sample_dir.relative_to(ZARR_RD_ROOT)}...")
        try:
            X, emb, crops, crops_g, masks, cell_ids = load_sample_data(sample_dir)
            filtered = filter_sample(X, emb, crops, crops_g, masks, cell_ids)
            save_filtered(sample_dir, filtered, OUTPUT_ROOT)

            total_original += filtered["n_original"]
            total_filtered += filtered["n_filtered"]

        except Exception as e:
            print(f"  ✗ Error: {e}")

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Total samples processed: {len(sample_dirs)}")
    print(f"Total original cells:    {total_original:,}")
    print(f"Total filtered cells:    {total_filtered:,}")
    print(f"Total removed:           {total_original - total_filtered:,}")
    print(f"Output directory:        {OUTPUT_ROOT}")


if __name__ == "__main__":
    main()