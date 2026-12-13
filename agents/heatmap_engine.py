"""
Agent 4 — Attention Heat Map Engine

Default: OpenCV StaticSaliencySpectralResidual (CPU, no GPU required).
GPU swap: Replace the generate_heatmap() body with the TranSalNet block
shown in the comment at the bottom of this file.
"""

import os
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# Thumbnail Extraction
# ---------------------------------------------------------------------------

def extract_thumbnail(
    clip_path: str,
    timestamp: float = 1.0,
    out_path: Optional[str] = None,
) -> str:
    """
    Extract a single frame from clip_path at `timestamp` seconds.

    Args:
        clip_path: Path to the video clip.
        timestamp: Time in seconds to extract the frame (default 1.0s).
        out_path: Where to save the PNG. If None, saves next to clip_path
                  with suffix _thumb.png.

    Returns:
        Path to the saved thumbnail PNG.

    Raises:
        RuntimeError if the frame cannot be read.
    """
    clip_path = str(clip_path)

    if out_path is None:
        stem = Path(clip_path).stem
        out_path = str(Path(clip_path).parent / f"{stem}_thumb.png")

    cap = cv2.VideoCapture(clip_path)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {clip_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    target_frame = min(int(timestamp * fps), total_frames - 1)

    cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
    ret, frame = cap.read()
    cap.release()

    if not ret or frame is None:
        raise RuntimeError(
            f"Could not read frame at {timestamp}s "
            f"(frame #{target_frame}) from {clip_path}"
        )

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(out_path, frame)
    print(f"[HeatmapEngine] Thumbnail extracted at {timestamp}s → {out_path}")
    return out_path


# ---------------------------------------------------------------------------
# Heatmap Generation — OpenCV Spectral Residual (CPU fallback)
# ---------------------------------------------------------------------------

def generate_heatmap(
    thumbnail_path: str,
    out_path: Optional[str] = None,
    colormap: int = cv2.COLORMAP_JET,
    blend_alpha: float = 0.6,
) -> str:
    """
    Generate a saliency heat map using OpenCV's StaticSaliencySpectralResidual.

    This is a pure-CPU implementation — no GPU, no PyTorch required.
    It identifies visually salient regions (high-contrast, attention-grabbing
    areas) which correlate with where viewers' eyes land first.

    Args:
        thumbnail_path: Path to the input image (PNG/JPG).
        out_path: Where to save the blended heatmap PNG.
                  If None, saves as <stem>_heatmap.png next to input.
        colormap: OpenCV colormap for the saliency overlay (default JET).
        blend_alpha: Blend weight for saliency overlay (0=original, 1=pure heatmap).

    Returns:
        Path to the saved heatmap PNG.

    Raises:
        RuntimeError if saliency computation fails.
    """
    if out_path is None:
        stem = Path(thumbnail_path).stem
        out_path = str(Path(thumbnail_path).parent / f"{stem}_heatmap.png")

    img = cv2.imread(thumbnail_path)
    if img is None:
        raise RuntimeError(f"Cannot load image: {thumbnail_path}")

    # Create saliency detector
    saliency = cv2.saliency.StaticSaliencySpectralResidual_create()

    # Compute saliency map — returns float32 map in [0, 1]
    success, saliency_map = saliency.computeSaliency(img)
    if not success:
        raise RuntimeError(
            f"Saliency computation failed for {thumbnail_path}. "
            "Ensure opencv-contrib-python is installed."
        )

    # Normalize to uint8
    saliency_uint8 = (saliency_map * 255).clip(0, 255).astype(np.uint8)

    # Apply colormap to create visual heatmap
    heatmap_colored = cv2.applyColorMap(saliency_uint8, colormap)

    # Resize heatmap to match original image if needed
    if heatmap_colored.shape[:2] != img.shape[:2]:
        heatmap_colored = cv2.resize(
            heatmap_colored, (img.shape[1], img.shape[0]),
            interpolation=cv2.INTER_LINEAR
        )

    # Blend original image with heatmap
    blended = cv2.addWeighted(
        img, 1.0 - blend_alpha,
        heatmap_colored, blend_alpha,
        0,
    )

    # Save result
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(out_path, blended)

    # Compute attention metrics
    metrics = _compute_attention_metrics(saliency_uint8)
    print(
        f"[HeatmapEngine] Heatmap → {out_path} | "
        f"peak={metrics['peak_saliency']:.3f} | "
        f"spread={metrics['attention_spread']:.3f} | "
        f"hotspot={metrics['hotspot_quadrant']}"
    )

    return out_path


# ---------------------------------------------------------------------------
# Attention Metrics
# ---------------------------------------------------------------------------

def _compute_attention_metrics(saliency_uint8: np.ndarray) -> dict:
    """
    Derive simple attention metrics from the saliency map.

    Returns:
        {
            peak_saliency: float 0-1,
            attention_spread: float 0-1 (higher = attention more distributed),
            hotspot_quadrant: str "top-left" | "top-right" | "bottom-left" | "bottom-right"
        }
    """
    h, w = saliency_uint8.shape[:2]
    sal_float = saliency_uint8.astype(np.float32) / 255.0

    peak = float(sal_float.max())

    # Spread: ratio of pixels above 50% saliency to total
    spread = float((sal_float > 0.5).sum()) / (h * w)

    # Hotspot quadrant: find centroid of high-saliency pixels
    threshold = 0.7
    high_mask = (sal_float > threshold).astype(np.uint8)

    if high_mask.sum() == 0:
        quadrant = "center"
    else:
        ys, xs = np.where(high_mask)
        cy = float(ys.mean()) / h
        cx = float(xs.mean()) / w
        vert = "top" if cy < 0.5 else "bottom"
        horiz = "left" if cx < 0.5 else "right"
        quadrant = f"{vert}-{horiz}"

    return {
        "peak_saliency": peak,
        "attention_spread": spread,
        "hotspot_quadrant": quadrant,
    }


def analyze_thumbnail(clip_path: str, output_dir: str, timestamp: float = 1.0) -> dict:
    """
    Convenience wrapper: extract thumbnail + generate heatmap + return metrics.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(clip_path).stem
    thumb_path = str(output_dir / f"{stem}_thumb.png")
    heatmap_path = str(output_dir / f"{stem}_heatmap.png")

    extract_thumbnail(clip_path, timestamp=timestamp, out_path=thumb_path)
    generate_heatmap(thumb_path, out_path=heatmap_path)

    # Read the saliency map for metrics
    saliency = cv2.saliency.StaticSaliencySpectralResidual_create()
    img = cv2.imread(thumb_path)
    _, saliency_map = saliency.computeSaliency(img)
    saliency_uint8 = (saliency_map * 255).clip(0, 255).astype(np.uint8)
    metrics = _compute_attention_metrics(saliency_uint8)

    return {
        "clip": clip_path,
        "thumbnail": thumb_path,
        "heatmap": heatmap_path,
        **metrics,
    }


# ---------------------------------------------------------------------------
# TranSalNet GPU Swap — uncomment and replace generate_heatmap() body
# ---------------------------------------------------------------------------
#
# HOW TO SWAP IN TranSalNet (requires CUDA GPU + PyTorch):
#
#   1. Install: pip install torch torchvision
#   2. Clone: git clone https://github.com/YaMeiLiu/TranSalNet
#   3. Download weights: TranSalNet_Dense.pth → place in TRANSALNET_WEIGHTS_PATH
#
#   def generate_heatmap(thumbnail_path, out_path=None, ...):
#       import torch
#       from torchvision import transforms
#       from TranSalNet.TranSalNet_Dense import TranSalNet  # adjust import
#
#       TRANSALNET_WEIGHTS_PATH = "/path/to/TranSalNet_Dense.pth"
#       device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
#
#       model = TranSalNet()
#       model.load_state_dict(torch.load(TRANSALNET_WEIGHTS_PATH, map_location=device))
#       model.to(device).eval()
#
#       transform = transforms.Compose([
#           transforms.ToPILImage(),
#           transforms.Resize((288, 384)),          # TranSalNet input size
#           transforms.ToTensor(),
#           transforms.Normalize(mean=[0.485, 0.456, 0.406],
#                                std=[0.229, 0.224, 0.225]),
#       ])
#
#       img_bgr = cv2.imread(thumbnail_path)
#       img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
#       inp = transform(img_rgb).unsqueeze(0).to(device)
#
#       with torch.no_grad():
#           sal_map = model(inp).squeeze().cpu().numpy()
#
#       sal_map = cv2.resize(sal_map, (img_bgr.shape[1], img_bgr.shape[0]))
#       sal_norm = ((sal_map - sal_map.min()) / (sal_map.max() - sal_map.min() + 1e-8) * 255).astype(np.uint8)
#       heatmap_colored = cv2.applyColorMap(sal_norm, cv2.COLORMAP_JET)
#       blended = cv2.addWeighted(img_bgr, 0.4, heatmap_colored, 0.6, 0)
#       cv2.imwrite(out_path, blended)
#       return out_path
#
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python heatmap_engine.py <video_or_image_path> <output_dir>")
        sys.exit(1)

    src = sys.argv[1]
    out_dir = sys.argv[2]

    if src.lower().endswith((".mp4", ".mov", ".avi", ".mkv", ".webm")):
        result = analyze_thumbnail(src, out_dir)
    else:
        heatmap = generate_heatmap(src, str(Path(out_dir) / (Path(src).stem + "_heatmap.png")))
        result = {"heatmap": heatmap}

    print(result)
