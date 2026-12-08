"""
FoodSafe AI — Rice Intelligence Test Benchmark Generator

SCIENTIFIC AUDIT NOTICE:
Previous versions of this script generated monochromatic solid-color squares (white vs olive)
labeled as 'Hygienic' and 'Not Hygienic'. Solid RGB squares do not represent real grain morphology,
microbial biology, or food safety. Solid-color synthetic images must NEVER be used for model training
or real-world accuracy claims.

This script now serves strictly as a SYNTHETIC UNIT-TEST GENERATOR for validating computer vision
geometric algorithms (aspect ratio, grain count, and broken grain detection) under controlled mock conditions.
All outputs are explicitly quarantined under 'scratch/synthetic_test_grains/' and marked as non-training mocks.
"""

import os
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np

def generate_mock_grain_benchmark(output_dir="scratch/synthetic_test_grains"):
    """
    Renders controlled geometric rice grain shapes on contrasting background
    for unit-testing morphology segmentation algorithms.
    """
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    
    # 1. Mock Extra-Long Slender (Basmati mock: Aspect Ratio ~3.4)
    img_basmati = Image.new('RGB', (400, 400), color=(30, 30, 30))
    draw = ImageDraw.Draw(img_basmati)
    for i in range(12):
        x = 50 + (i % 4) * 80
        y = 60 + (i // 4) * 100
        # Draw ellipse with length ~55px, width ~16px (aspect ratio ~3.44)
        draw.ellipse([x, y, x + 16, y + 55], fill=(245, 245, 235), outline=(220, 220, 210))
    basmati_file = out_path / "mock_basmati_slender.png"
    img_basmati.save(basmati_file)
    print(f"[Mock Generator] Saved Basmati geometric mock: {basmati_file}")

    # 2. Mock Medium Slender (Sona Masuri candidate mock: Aspect Ratio ~2.7)
    img_medium = Image.new('RGB', (400, 400), color=(30, 30, 30))
    draw = ImageDraw.Draw(img_medium)
    for i in range(12):
        x = 50 + (i % 4) * 80
        y = 60 + (i // 4) * 100
        # Draw ellipse with length ~42px, width ~16px (aspect ratio ~2.63)
        draw.ellipse([x, y, x + 16, y + 42], fill=(245, 245, 235), outline=(220, 220, 210))
    medium_file = out_path / "mock_medium_slender.png"
    img_medium.save(medium_file)
    print(f"[Mock Generator] Saved Medium Slender geometric mock: {medium_file}")

    # 3. Mock Short / Bold Grain (Other rice mock: Aspect Ratio ~1.8)
    img_bold = Image.new('RGB', (400, 400), color=(30, 30, 30))
    draw = ImageDraw.Draw(img_bold)
    for i in range(12):
        x = 50 + (i % 4) * 80
        y = 60 + (i // 4) * 100
        # Draw ellipse with length ~32px, width ~18px (aspect ratio ~1.78)
        draw.ellipse([x, y, x + 18, y + 32], fill=(245, 245, 235), outline=(220, 220, 210))
    bold_file = out_path / "mock_bold_short.png"
    img_bold.save(bold_file)
    print(f"[Mock Generator] Saved Bold/Short geometric mock: {bold_file}")

    return {
        "basmati_mock": str(basmati_file),
        "medium_mock": str(medium_file),
        "bold_mock": str(bold_file)
    }

if __name__ == "__main__":
    generate_mock_grain_benchmark()

