#!/usr/bin/env python3
"""
Comprehensive training debugging script
Investigates all layers: data, model, forward pass, loss, backprop, optimization, etc.
"""

import sys
import time
import psutil
import logging
from pathlib import Path

# Setup detailed logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger(__name__)

def debug_data_pipeline():
    """Layer 1: Data pipeline investigation"""
    print("\n" + "="*70)
    print("LAYER 1: DATA PIPELINE")
    print("="*70)

    from app.datasets.registry import file_checksum
    from app.use_cases.loader import load_use_case
    from app.documents.dataset import load_document_dataset

    use_case_path = Path("uses_cases/job_description/def.yaml")
    root = Path("uses_cases/job_description")
    lang = "en"

    logger.info("Loading use case...")
    use_case = load_use_case(use_case_path)
    logger.info(f"✓ Use case loaded: {use_case.name}, {len(use_case.labels)} labels")

    logger.info("Loading training data...")
    train_path = root / lang / "train.yaml"
    eval_path = root / lang / "eval.yaml"

    start = time.perf_counter()
    train_ds = load_document_dataset(train_path)
    eval_ds = load_document_dataset(eval_path)
    elapsed = time.perf_counter() - start

    logger.info(f"✓ Datasets loaded in {elapsed:.2f}s")
    logger.info(f"  Training: {len(train_ds.examples)} examples")
    logger.info(f"  Eval: {len(eval_ds.examples)} examples")

    # Check for missing values
    logger.info("Checking for data quality issues...")
    missing_text = sum(1 for e in train_ds.examples if not e.text)
    corrupted = sum(1 for e in train_ds.examples if len(e.text) < 10)
    logger.info(f"  Missing text: {missing_text}")
    logger.info(f"  Suspiciously short (<10 chars): {corrupted}")

    # Check label distribution
    logger.info("Label distribution in training data:")
    for label_def in use_case.labels[:3]:  # First 3 labels
        from app.documents.labels import label_sets
        sets = label_sets(train_ds, use_case)
        texts, values = sets[label_def.name]
        logger.info(f"  {label_def.name}: {len(texts)} labeled examples")

def debug_encoder():
    """Layer 2: Model architecture investigation"""
    print("\n" + "="*70)
    print("LAYER 2: MODEL ARCHITECTURE (Encoder)")
    print("="*70)

    from app.classification.encoder import SentenceEncoder, DEFAULT_ENCODER_DIR
    from settings import Settings

    logger.info(f"Encoder config: {DEFAULT_ENCODER_DIR}")

    settings = Settings()
    encoder_path = settings.encoders['en']
    logger.info(f"Encoder path: {encoder_path}")
    logger.info(f"Encoder exists: {encoder_path.exists()}")

    if encoder_path.exists():
        import os
        size_mb = sum(f.stat().st_size for f in encoder_path.rglob('*') if f.is_file()) / 1024 / 1024
        logger.info(f"Encoder size: {size_mb:.1f} MB")

    logger.info("Loading encoder...")
    start = time.perf_counter()
    encoder = SentenceEncoder(encoder_path)
    elapsed = time.perf_counter() - start
    logger.info(f"✓ Encoder loaded in {elapsed:.2f}s")
    logger.info(f"  Output dims: {encoder.encode(['test'])[0].shape}")

def debug_embedding_pass():
    """Layer 3: Forward pass (embedding) investigation"""
    print("\n" + "="*70)
    print("LAYER 3: EMBEDDING PASS (Forward Pass)")
    print("="*70)

    from app.classification.encoder import SentenceEncoder, CachedEncoder, document_encoder
    from app.use_cases.loader import load_use_case
    from app.documents.dataset import load_document_dataset
    from app.documents.labels import label_sets
    from settings import Settings

    settings = Settings()
    encoder = SentenceEncoder(settings.encoders['en'])
    doc_encoder = document_encoder(encoder)
    cached = CachedEncoder(doc_encoder)

    use_case = load_use_case(Path("uses_cases/job_description/def.yaml"))
    train_ds = load_document_dataset(Path("uses_cases/job_description/en/train.yaml"))

    # Get sample texts
    train_sets = label_sets(train_ds, use_case)
    all_texts = [t for texts, _ in train_sets.values() for t in texts][:100]  # First 100

    logger.info(f"Embedding {len(all_texts)} sample texts...")
    start = time.perf_counter()
    embeddings = cached.encode(all_texts)
    elapsed = time.perf_counter() - start

    logger.info(f"✓ Embeddings computed in {elapsed:.2f}s ({len(all_texts)/elapsed:.1f} texts/sec)")
    logger.info(f"  Shape: {embeddings.shape}")
    logger.info(f"  NaN values: {(embeddings != embeddings).sum()}")
    logger.info(f"  Inf values: {((embeddings == float('inf')) | (embeddings == float('-inf'))).sum()}")

def debug_system_resources():
    """Layer 8: Infrastructure investigation"""
    print("\n" + "="*70)
    print("LAYER 8: INFRASTRUCTURE")
    print("="*70)

    logger.info("System resources:")
    logger.info(f"  CPU cores: {psutil.cpu_count()}")
    logger.info(f"  CPU usage: {psutil.cpu_percent()}%")
    logger.info(f"  Memory available: {psutil.virtual_memory().available / 1024 / 1024:.0f} MB")
    logger.info(f"  Memory percent: {psutil.virtual_memory().percent}%")

    try:
        import torch
        logger.info(f"  PyTorch available: True")
        logger.info(f"  CUDA available: {torch.cuda.is_available()}")
        logger.info(f"  MPS available: {torch.backends.mps.is_available()}")
    except ImportError:
        logger.info("  PyTorch: Not found")

    # Check for other processes
    logger.info("Other Python processes:")
    for proc in psutil.process_iter(['pid', 'name', 'memory_info']):
        if 'python' in proc.info['name'].lower() and proc.info['pid'] != os.getpid():
            mem_mb = proc.info['memory_info'].rss / 1024 / 1024
            logger.info(f"  PID {proc.info['pid']}: {proc.info['name']} ({mem_mb:.0f} MB)")

def debug_full_training_step():
    """Layer 4-7: Full training step with profiling"""
    print("\n" + "="*70)
    print("LAYERS 4-7: FULL TRAINING STEP (Loss, Backprop, Optimization)")
    print("="*70)

    from app.classification.encoder import SentenceEncoder, CachedEncoder, document_encoder, EncoderClassifier
    from app.use_cases.loader import load_use_case
    from app.documents.dataset import load_document_dataset
    from app.documents.labels import label_sets
    from settings import Settings
    import numpy as np

    settings = Settings()
    encoder = SentenceEncoder(settings.encoders['en'])
    doc_encoder = document_encoder(encoder)
    cached = CachedEncoder(doc_encoder)

    use_case = load_use_case(Path("uses_cases/job_description/def.yaml"))
    train_ds = load_document_dataset(Path("uses_cases/job_description/en/train.yaml"))

    # Get sample texts and labels for role_kind
    train_sets = label_sets(train_ds, use_case)
    texts, values = train_sets['role_kind']

    logger.info(f"Training on {len(texts)} role_kind examples...")

    # Encode
    logger.info("Step 1: Encoding texts...")
    start = time.perf_counter()
    embeddings = cached.encode(texts)
    encode_time = time.perf_counter() - start
    logger.info(f"✓ Encoded in {encode_time:.2f}s")

    # Fit classifier (training)
    logger.info("Step 2: Fitting classifier (LogReg)...")
    start = time.perf_counter()
    classifier = EncoderClassifier(cached)
    classifier.fit(texts, values)
    fit_time = time.perf_counter() - start
    logger.info(f"✓ Fit in {fit_time:.2f}s")

    # Predict
    logger.info("Step 3: Making predictions...")
    start = time.perf_counter()
    preds = [classifier.predict_proba(t) for t in texts[:100]]
    pred_time = time.perf_counter() - start
    logger.info(f"✓ Predicted 100 in {pred_time:.2f}s ({100/pred_time:.1f} texts/sec)")

import os

if __name__ == "__main__":
    print("\n" + "🔍 " * 20)
    print("COMPREHENSIVE TRAINING DEBUGGING")
    print("🔍 " * 20)

    try:
        debug_data_pipeline()
        debug_encoder()
        debug_embedding_pass()
        debug_system_resources()
        debug_full_training_step()

        print("\n" + "="*70)
        print("✅ DEBUGGING COMPLETE")
        print("="*70)

    except Exception as e:
        logger.exception(f"❌ Debugging failed: {e}")
        sys.exit(1)
