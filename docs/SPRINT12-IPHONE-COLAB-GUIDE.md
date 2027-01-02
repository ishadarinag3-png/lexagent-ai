# iPhone Guide — Running LexAgent Sprint 12 GPU Notebook on Google Colab

This guide lets you run **BGE-M3** (dense + sparse + multi-vector) and **E5-Large** side-by-side on a **free Google Colab Tesla T4 GPU** directly from **Safari on your iPhone**, with **zero ₹ cost** and automatic recovery after resets.

## Before You Start (Safety)
- **Do NOT upload confidential client files, case notes, or API keys** to Colab or Google Drive.
- Keep `publication_allowed=False` (built into every notebook cell and manifest).
- This notebook **never deletes** your existing Google Drive files or folders.

## Step-by-Step on iPhone Safari

1. **Download or open the notebook**
   - In GitHub (Draft PR #54), open:
     `notebooks/LexAgent_Sprint12_Colab_GPU_RAG.ipynb`
   - Tap **Raw** → Share → **Save to Files**, or upload to Google Drive and tap **Open with Google Colaboratory**.

2. **Turn on the free T4 GPU**
   - In Colab, tap the **menu (≡)** or **Runtime** → **Change runtime type** → choose **T4 GPU** → **Save**.

3. **Run Step 1 (Drive + GPU Check)**
   - Tap the **▶ Play** button on **Step 1**.
   - It automatically checks **both `/content/drive` and `/content/gdrive`** so you never hit a mount conflict.
   - Confirm the output prints:
     - `Google Drive detected at: ...`
     - `GPU: Tesla T4, ...`

4. **Run Step 2 (Repo + Dependencies) and Step 3 (Recovery Audit)**
   - Step 2 clones the pinned `lexagent-ai` branch into `/content/lexagent-ai` only if missing (reuses it otherwise) and installs only missing libraries.
   - Step 3 checks for existing complete model caches (skipping incomplete stub folders so you don't waste bandwidth) and lists any verified SQLite checkpoints on Drive.

5. **Run Step 4 (Resumable Embedding Checkpoints)**
   - Encodes **BGE-M3** (dense + native sparse + ColBERT multi-vector) and **E5-Large** (dense) into **separate SQLite tables** so vectors never mix.
   - After every batch, it atomically saves a WAL-safe SQLite backup and a `.manifest.json` with a **SHA-256 hash** to `MyDrive/lexagent_rag_checkpoints/`.
   - **If Colab disconnects or your iPhone locks:** reopen the notebook and tap **Run Step 1 → Step 2 → Step 4**. It automatically restores your verified checkpoint and skips already-embedded chunks!

6. **Run Step 5 (Side-by-Side Sprint 12 Benchmark) & Step 6 (Verify)**
   - Compares **BGE-M3** (dense, native sparse, multi-vector, hybrid RRF, rerank, selective 2-hop GraphRAG) vs **E5-Large** on the exact same frozen 180-query `data/sprint12_challenge/`.
   - Frees BGE-M3 VRAM before loading E5-Large so T4 GPU memory stays safe.
   - Saves `sprint12_colab_gpu_results.json` to `MyDrive/lexagent_rag_checkpoints/`.

## Common iPhone / Colab Fixes

| Problem | Fix |
| --- | --- |
| Drive mount conflict (`/content/drive` vs `/content/gdrive`) | Re-run Step 1 — it auto-detects whichever root is already mounted and writable without deleting anything. |
| Runtime disconnected mid-run | Reconnect to T4 GPU and run Steps 1, 2, 4 — verified checkpoints resume from the exact next chunk. |
| Model downloaded twice | Keep Step 1's `HF_HOME` on `MyDrive/lexagent_model_caches`; Step 3 detects complete cached folders automatically. |
| Corrupt backup warning | The notebook refuses corrupt/tampered backups and never overwrites your live database. Keep older intact `.sqlite` files untouched. |
| Want to import vectors back into LexAgent | Use `import_embeddings_from_checkpoint()` — it copies **only** verified embedding tables and never touches `tasks`, `system_control`, `approvals`, or `execution_events`. |
