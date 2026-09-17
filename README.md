# janice_unsupervised dataset

Per-cell crops + frozen cellDINO (dinobocV1) embeddings for unsupervised analysis.
One directory per well: <line>/<plate>/<well>/, lines are zarr_RD (mostly healthy
donors + patients) and LTC_zarr (long-term-culture cancer lines).

Files per well (all row-aligned: row i everywhere = the same cell, sorted by cell_id):

- crops.npy       (N, 3, 40, 40) uint16 raw intensities, channels = [DAPI, CD45, EpCAM]
- crops_minmax_gaussian.npy  (N, 3, 40, 40) uint16, same cells/order/channels as crops.npy
                  but cut from the minmax_gaussian image layer (per-well min-max + Gaussian
                  smoothed display layer used by the in-house CEC CNN); added 2026-08-21
- masks.npy       (N, 40, 40) uint8, 1 = pixels of the focal cell
- cell_ids.npy    (N,) int64 segmentation label ids
- embeddings.parquet  columns: cell_id, dim_0..dim_3071 (float32), same row order

RGB display convention used in-house: R = EpCAM (channel 2), G = CD45 (channel 1),
B = DAPI (channel 0). Intensities are raw camera counts; normalize as you see fit
(the embeddings were computed with per-cell SelfNormalize over focal-mask pixels).

manifest.csv lists every well with its experimental condition
({sampleID}-{cultureTime}-{panel}-{marker}), sample_id (ISO codes already
translated), and n_cells. Wells with an empty condition had no platemap entry.
