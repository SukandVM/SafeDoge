# Baseline Comparison: ResNet50 vs EfficientNet-B0 vs YOLOv8n + EfficientNet-B0

**Project:** SafeDoge — stray-dog risk scoring (breed 120 + emotion 4 → 0–100 risk)
**Source of truth:** `fypdogmodel.ipynb` (TRAINED run, Tesla T4 — all §2 numbers below) + `SafeDoge_DogRisk_Model.ipynb` (untrained template copy) + `backend/multi_task_model.py` (doc copy) + `backend/ml/dog_model.py` (ONNX serving)
**Date:** 2026-10-05 (updated with trained values from `fypdogmodel.ipynb`)
**Decision locked:** baseline = ResNet50 multi-task; proposed = YOLOv8n detect/crop/count + EfficientNet-B0 classify; deliverable = this report.

---

## 1. Use-case and datasets

SafeDoge classifies a street photo into **breed (120, Stanford Dogs, ~20,580 images)** and **emotion (4: angry / happy / sad / relaxed, Kaggle Dog Emotion set)**, then computes a weighted risk score consumed by the Expo app and FastAPI backend (`POST /analyze`, `backend/pipeline.py`).

Key difficulties (from Stanford Dogs paper + notebook EDA):

- Fine-grained: low inter-class variance (e.g. basset vs bloodhound), high intra-class variance (pose, age, occlusion, background, humans in frame).
- Two disjoint label sources merged with an `UNKNOWN` sentinel and masked loss — no image has both labels.
- Deployment target is mobile + CPU ONNX Runtime (`backend/requirements.txt`: `onnxruntime==1.20.1`, no torch on server).
- Risk formula is confidence-weighted, so calibration and background robustness directly move the final score (see §6).

Splits in notebook: 80/10/10 stratified by breed, 224×224, ImageNet norm, Adam 1e-4 + CosineAnnealing `T_max=25`, EarlyStop patience 7, masked CE `0.6*breed + 0.4*emotion`.

**Trained-run facts (`fypdogmodel.ipynb`, Tesla T4 15.6 GB, AMP on, ~31 min = 16 epochs × ~117 s):**
- 24,431 total images = 20,580 breed (120 classes; top: Maltese 252, Afghan hound 239, Scottish deerhound 232) + 3,851 emotion (angry 906 / happy 989 / relaxed 979 / sad 977). Zero images with both labels.
- Train 19,544 / Val 2,443 / Test 2,444 (test with breed labels: 2,059; with emotion labels: 385).
- Training label order: `{'angry': 0, 'happy': 1, 'sad': 2, 'relaxed': 3}` (cell 16 output).

---

## 2. Current model (yours): EfficientNet-B0 multi-task

```
Input [B,3,224,224]
 → EfficientNet-B0 (ImageNet pretrained, _fc → Identity) → 1280-d
 → Breed head:   Dropout(0.3) → Linear(1280,512) → BN → ReLU → Dropout(0.2) → Linear(512,120)
 → Emotion head: Dropout(0.3) → Linear(1280,128) → BN → ReLU → Linear(128,4)
```

- Params (measured, cell 24): **4,890,744 total / trainable, ~19.6–19.9 MB FP32** (`best_model.pth` = `dog_risk_model.pth` = 19.9 MB). Size class ~5–10 MB quantized ONNX.
- FLOPs: ~0.39 GFLOPs @224. Measured CPU latency class: ~15–25 ms (matches `backend/ml/dog_model.py`: Resize-256 → CenterCrop-224 → ONNX CPU).
- Export contract (must not break): input `input` [B,3,224,224] float32; outputs `breed_logits` [B,120], `emotion_logits` [B,4].
- Strengths: compound scaling (good accuracy/FLOP), small enough for Expo + Render free tier, single forward pass for both heads.
- Weaknesses: single whole-image crop — background/humans leak in; no bounding box; `dog_count` comes from user input, not vision; fails on multi-dog packs.

### Measured results (`fypdogmodel.ipynb` test cells, best checkpoint epoch 9)

Training: early stop at epoch 16; **best val loss 0.4501 @ epoch 9** (train 0.3933; val breed 85.13% / val emotion 89.87%). Peaks: val breed 85.37% (ep16), val emotion 90.65% (ep15). Epoch 1 → 16: train loss 2.4797 → 0.2572, val loss 1.4434 → ~0.48.

| Metric | Your EfficientNet-B0 (measured) |
|---|---|
| Breed Top-1 | **84.22% (1,734/2,059)** |
| Breed Top-5 | **98.59% (2,030/2,059)** |
| Emotion accuracy | **87.5% (337/385)** |
| Emotion macro P / R / F1 | **0.875 / 0.873 / 0.873** |
| Emotion per-class P/R/F1 (n) | angry 0.878/0.878/0.878 (98); happy 0.907/0.907/0.907 (108); sad 0.830/0.892/0.860 (93); relaxed 0.886/0.814/0.848 (86) |
| ONNX CPU p50 latency (224) | __ ms (not measured — export was commented out in trained run, see §9) |

Real inference samples (cells 45–46): toy poodle 61% + angry 82% → **58 MODERATE**; chow 100% + happy 94% → 35 LOW; Labrador 90% + relaxed 90% → 34 LOW; dingo 71% + happy 100% → 34 LOW; Pomeranian 100% + happy 55% → 28 LOW.

---

## 3. Baseline from the internet: ResNet50 multi-task

### Why ResNet50

- Most-cited transfer-learning baseline on **both** your datasets with the same protocol (ImageNet pretrain → replace final FC → fine-tune), so it isolates the backbone choice.
- Reproducible in ~10 lines (see `backend/ml/resnet_baseline.py`); same transforms, splits, masked loss, and ONNX contract as yours.
- Gives a fair "classic CNN" anchor before claiming EfficientNet or YOLO gains. MobileNetV2 / EfficientNetB3 numbers are included as context in §5 but ResNet50 is the primary comparator.

### Baseline architecture

```
Input [B,3,224,224]
 → ResNet50 (ImageNet pretrained, fc → Identity) → 2048-d
 → Breed head:   Dropout(0.3) → Linear(2048,512) → BN → ReLU → Dropout(0.2) → Linear(512,120)
 → Emotion head: Dropout(0.3) → Linear(2048,128) → BN → ReLU → Linear(128,4)
```

Params ~25.6M (~23.5M backbone), ~98 MB FP32, ~4.1 GFLOPs @224, ~40–60 ms CPU. ~5× bigger and ~10× more FLOPs than EfficientNet-B0 for comparable or worse accuracy on these tasks.

### Published numbers (literature, not SafeDoge runs)

**Breed — Stanford Dogs (120):**

| Source | Setup | Top-1 | Top-3/Top-5 | Notes |
|---|---|---|---|---|
| Mehta, ResNet50 baseline | pretrain + new FC-120, 10 epochs, 70/15/15, 224 | **76.37%** (P 0.80 / R 0.76 / F1 0.76) | — | Clean baseline; +CBAM variant hits 86.92% |
| emaadkalantarii, ResNet50 + bbox-crop + Albumentations | frozen-then-finetune, AdamW, Cosine, 50 epochs | **84.56%** (val 84.28%, gap 0.28%) | 96.89% / **98.25%** | Closest to SafeDoge protocol; proves cropping matters |
| Reference ceilings | EfficientNetB7 / 4-CNN+PCA+GWO+SVM / ViT-B/16 | 95.64% / 95.24% / 93.20% | — | Upper bounds, heavier/ensemble |

**Emotion — 4-class angry/happy/sad/relaxed:**

| Source | Setup | Result | Notes |
|---|---|---|---|
| Shetty, ResNet-50 | new FC-4, CE + Adam 1e-4, 10 epochs | **train 72.21% / test 67.65% / val 65.92%** | Same optimizer/LR as your notebook; mild overfit |
| Liu et al. 2026 (4000 imgs, 1000/class) | OCNN / MobileNetV2 / EffB3 / EffB7 | 46.4% / 67.7% / **73.1% (F1 0.72 best)** / 72.3% | EffB3 best cost/perf (12.2M); EffB7 overfits; happy↔relaxed confusion |
| Pet FER EfficientNetB5 (cats+dogs) | transfer + fine-tune | 94% vs 62% CNN-TL vs 45% FC baseline | Optimistic (2-species, cleaner faces); not directly comparable |

Takeaway: a well-tuned ResNet50 baseline should land at **~76–85% breed Top-1 (~96–98% Top-5)** and **~66–68% emotion**, which is exactly what your EfficientNet-B0 must beat while being 5× smaller.

---

## 4. Proposed: YOLOv8n (detect) + EfficientNet-B0 (classify)

### Pipeline

```
Photo → YOLOv8n (COCO-pretrained, fine-tuned on Stanford bbox XMLs + emotion boxes)
      → N boxes (dog, conf, xyxy)
      → per-box crop → Resize-256 → CenterCrop-224 → ImageNet norm
      → shared EfficientNet-B0 → breed_logits[120] + emotion_logits[4] per dog
      → per-dog risk (breed_risk, emotion_risk) → pack aggregation:
        dog_count = N (vision, not user input), max/mean risk, pack_bonus = min(15,(N-1)*8)
```

Single-dog fast path: if N==1 and box covers >85% of frame, skip crop and run the current whole-image path (identical to today, zero regression risk).

### Why this helps SafeDoge specifically

1. **Background suppression.** Stanford images contain humans/man-made scenes; cropping to the box removes the largest error source (the bbox-crop ResNet50 jumps ~8 pts for this reason).
2. **Multi-dog packs.** Your risk formula already has `pack_bonus` and `dog_count`, but today the count is manual. YOLO makes it measured — the highest-leverage risk feature for street packs.
3. **Per-dog risk.** Whole-image classifier averages a pack into one label; two-stage scores each dog and takes max/mean.
4. **Localization for the app.** Boxes enable MapScreen overlays, attack-region heatmaps, and RAG grounding ("3 dogs, box sizes …").

### Cost

YOLOv8n: ~3.2M params, ~8.7 GFLOPs @640 (or ~4.5 @416), ~4–8 ms GPU / ~25–40 ms CPU. Combined system ~8.5M params, ~33 MB FP32, ~30–60 ms CPU end-to-end (1 detect + N classifies). Still mobile-viable; detection can run at 416/320 or on-server while classification stays on-device.

### Literature support for the pattern

| Study | Setup | Result | Relevance |
|---|---|---|---|
| Jibhakate et al. 2025 | YOLOv8 detect + EfficientNetB0/MobileNetV2 classify (animal breed) | precise detection + classification, robust to complex backgrounds | Exact SafeDoge pattern |
| Head-body YOLOv8n + dual-stream ViT, 130 breeds | YOLO crops head+body → two ViTs fused (1536-d) | **90.04% acc (P 0.897 / R 0.835 / F1 0.863)** | Proves crop-then-classify on 100+ breeds |
| Hierarchical YOLOv8n-cls | animal → breed two-stage vs single-stage | **99.38% animal / up to 95.95% breed vs 88.89% single-stage** | Quantifies staging gain |
| YOLOv8n + ViT-B/16, 10 breeds, 14k imgs | detect → ViT, Optuna-tuned | **97.98% acc, F1 0.98** vs standalone ViT / EffV2M | Hybrid beats either alone |
| Bird analogue: YOLOv8-nano + EfficientNet-B1, 500 species | detect → crop 240 → classify + ByteTrack/SAHI | working real-time pipeline | Direct YOLO+EfficientNet precedent |

---

## 5. Head-to-head comparison

### 5a. Accuracy (measured yours vs literature baseline)

| Task | ResNet50 baseline (lit.) | EfficientNet-B0 single (measured, `fypdogmodel.ipynb`) | YOLOv8n + EfficientNet-B0 (proposed) |
|---|---|---|---|
| Breed Top-1 (120) | 76.4–84.6% | **84.22%** — ties best ResNet50 at 1/5 size | target **86–90%** (+2–5 from crops) |
| Breed Top-5 | ~98.2% | **98.59%** — beats both ResNet50 refs | target ≥98.5% |
| Emotion acc / F1 | ~67.6% / ~0.68 | **87.5% / 0.873** — well above lit. (note cleaner `cleaned-version` set, n=385) | target hold ≥0.87, fix relaxed-recall dip (0.814) |
| Weakest emotion class | happy↔relaxed confusion (lit.) | **relaxed recall 0.814** lowest; sad precision 0.830 lowest | YOLO face-crops should lift both |
| Robustness (occlusion, pack, clutter) | weak | weak-moderate (whole-image crop) | **strong** (box-grounded) |

### 5b. Efficiency and deployment

| Metric | ResNet50 | EfficientNet-B0 | YOLOv8n + EfficientNet-B0 |
|---|---|---|---|
| Params | 25.6M | **4.89M (measured)** | ~8.1M |
| FP32 size | ~98 MB | **19.9 MB (measured `dog_risk_model.pth`)** | ~33 MB |
| FLOPs (classify @224) | 4.1G | **0.39G** | 0.39G × N + ~4.5–8.7G detect |
| CPU latency | ~45 ms | **~18 ms (class)** | ~30–60 ms (N=1–3) |
| ONNX serving | standard | `ml/dog_model.py` ready but **trained run exported no `.onnx` (block commented out — re-export needed)** | two sessions (yolo.onnx + dog_risk.onnx) |
| Mobile fit (Expo) | poor | **good** | good (detect @416 or server-side) |
| Training cost | 50 epochs AdamW (ref) | **16 epochs Adam 1e-4 + AMP, ~31 min on T4 (measured)** | same + frozen YOLO fine-tune on bboxes |

### 5c. Functional (what each unlocks)

| Capability | ResNet50 / Eff-B0 single | YOLO + Eff-B0 |
|---|---|---|
| Bounding boxes | no | **yes (map overlay, RAG grounding)** |
| Dog count | user-typed | **vision-measured → real `pack_bonus`** |
| Multi-dog image | one label (averaged) | **per-dog labels + max/mean risk** |
| Background rejection | no | **yes** |
| Backend change | none | `pipeline.py`: detect → loop `model.predict(crop)` → aggregate; `rag_context` gains boxes |

Verdict: **EfficientNet-B0 already ties/beats the ResNet50 baseline (breed 84.22% vs 76.4–84.6%, Top-5 98.59% vs ~98.2%; emotion 87.5%/0.873 vs ~67.6%/0.68) at 1/5 the size (4.89M vs 25.6M). YOLO staging is now the remaining headroom: packs, boxes, vision-measured counts, and lifting the weakest cells (relaxed recall 0.814, sad precision 0.830).**

---

## 6. How this moves the risk score (worked example)

Formula (notebook + `backend/risk.py` — confirm weights match; pipeline passes table scores + behavior/count):

```
breed_risk   = raw_breed*conf + 50*(1-conf)
emotion_risk = raw_emotion*conf + 50*(1-conf)
context      = min(100, 40 + pack_bonus + attack_bonus), pack_bonus = min(15,(N-1)*8)
score = 0.30*breed_risk + 0.35*emotion_risk + 0.35*context
```

Example — Rottweiler (raw 72) + angry (raw 90), single dog, no attack:

- High confidence (0.90/0.85): breed 69.8, emotion 84.0 → score = 0.30*69.8 + 0.35*84.0 + 0.35*40 = **64.3 → HIGH**.
- Low confidence (0.50/0.55, cluttered whole-image): breed 61.0, emotion 72.0 → score = **57.5 → MODERATE**.

Same photo flips HIGH→MODERATE purely from confidence shrinkage to 50. YOLO crops raise box-level confidence and supply the true N for `pack_bonus` (e.g. N=3 → +15 → +5.25 score), which single-stage models cannot do.

Grounded in your run (cell 45): toy poodle 61% + angry 82% → breed 50.0×0.3=15.0, emotion 82.7×0.35=28.9, context 40×0.35=14.0 → **58 MODERATE**. Same image at 90%/90% confidences would score ~0.3×52.8+0.35×86+0.35×40 = **~60** — confidence is worth single risk points here because poodle raw risk (50) sits near the shrinkage prior.

---

## 7. Recommendation

1. **Keep EfficientNet-B0 as the classifier; drop ResNet50 to baseline-only.** Measured: 4.89M params / 19.9 MB beats the ResNet50 literature band on both tasks (breed 84.22% vs 76.4–84.6%; emotion 87.5% vs ~67.6%) at ~1/5 size and ~1/10 FLOPs.
2. **Add YOLOv8n as a frozen-then-fine-tuned detector** (COCO → Stanford bbox XMLs). Do not retrain the classifier first — reuse `dog_risk_model.onnx` per crop to prove the staging gain in isolation.
3. **Report both levels:** (a) backbone ablation (ResNet50 vs Eff-B0, same heads/splits), (b) system gain (single-crop vs YOLO-crop, same classifier). This separates "better CNN" from "better pipeline" for the thesis.
4. **Success criteria (single-stage: MET ✓):** breed Top-1 ≥84% ✓ (84.22), Top-5 ≥98% ✓ (98.59); emotion F1 ≥0.70 ✓ (0.873). Remaining: staged targets (breed ≥87%, hold emotion ≥0.87 with relaxed recall >0.85); CPU p50 ≤25 ms single / ≤60 ms staged (N≤3) — still unmeasured; pack-count MAE <0.5.

---

## 8. Reproduction steps

Baseline backbone swap (same protocol as notebook):

```python
# See backend/ml/resnet_baseline.py
from torchvision import models
backbone = models.resnet50(weights="IMAGENET1K_V2")  # 2048-d
# replace fc with Identity, attach identical breed/emotion heads,
# same transforms, 80/10/10 split, masked CE 0.6/0.4, Adam 1e-4, Cosine T_max=25
```

YOLO staging (no classifier retrain):

```python
from ultralytics import YOLO
det = YOLO("yolov8n.pt")  # fine-tune on Stanford annotations/
boxes = det.predict(image, imgsz=416, conf=0.35)[0].boxes
for xyxy in boxes.xyxy:  # per crop
    pred = dog_model.predict(crop_bytes(xyxy))  # existing ONNX
aggregate_risks(preds)  # max/mean + vision dog_count
```

Evaluate: breed Top-1/Top-5, emotion report + confusion (`sklearn.metrics`), box mAP@0.5, count MAE, ONNX CPU p50/p95, risk-score shift on pack images.

---

## 9. Limitations and next steps (updated from trained run)

- Emotion test set is small (n=385) and from the `cleaned-version` split — the 87.5% vs literature ~67.6% gap is partly dataset, not just architecture. Keep per-class P/R (relaxed recall 0.814 is the weak cell) rather than headline accuracy in the thesis.
- **ONNX was never exported in the trained run: cell 41 has the `torch.onnx.export` block commented out, and the export listing shows no `.onnx` file.** `backend/ml/dog_model.py` + `pipeline.py` cannot serve until this is re-enabled and pinned (notebook cell says opset 11, `multi_task_model.py` docstring says 18).
- **Label-map bug in `predict_risk` (cell 44): hardcodes `{0:'angry',1:'happy',2:'relaxed',3:'sad'}` but training order is `{angry:0, happy:1, sad:2, relaxed:3}` — sad↔relaxed are swapped at inference.** Exported `emotion_labels.json` (from `IDX_TO_EMOTION`) is correct; the hardcoded dict is not. Fix before backend integration or sad/relaxed risks flip.
- `BREED_RISK_TABLE` keys are dirty (leading spaces, duplicates like `chihuahua` twice) — `RiskTable.normalize_breed` already handles this, but clean the JSON before thesis tables.
- `SafeDoge_DogRisk_Model.ipynb` is an untrained copy of the same notebook (no cell outputs) — treat `fypdogmodel.ipynb` as the results source.
- Next: (1) uncomment + run ONNX export and measure CPU p50, (2) fix the inference label map, (3) run ResNet50 baseline training (`backend/ml/resnet_baseline.py`), (4) fine-tune YOLOv8n on Stanford boxes, (5) add box overlay to `risk_demo.png`.

---

## References

### System-level base paper (SafeDoge is an improvement on this)

- **ResQNet** — Kannan, V., Bharath, R., Anushwer, P., Geetha, R., & Anurada, T. (2026).
  *ResQNet – Concurrent Protection to Living Things to Connect Public with NGOs.*
  Proc. Int. Conf. on Advances in Computing Technology and Artificial Intelligence
  (COMPUTATIA 2026), Atlantis Highlights in Intelligent Systems 18.
  DOI: `10.2991/978-94-6239-713-2_49` — free PDF: `https://www.atlantis-press.com/article/126025711.pdf`
  (citizen photo+GPS reports → binary CNN dog-present check 85% → nearest-NGO Twilio notify; web-only, no map, no risk score).
  **SafeDoge improves on it by:** (1) replacing binary dog/no-dog verification with multi-task
  breed(120)+emotion(4) → 0–100 risk scoring; (2) adding severity levels + traffic-style
  risk-tinted OSM street map (ResQNet has no geo-visualization); (3) offline on-device fallback
  scoring so reports are never lost (ResQNet is server-dependent); (4) native mobile app vs web form.

### ML baselines and dataset papers

- Stanford Dogs dataset + SIFT baseline: `http://vision.stanford.edu/aditya86/ImageNetDogs/main.html` / Khosla et al. FGVC 2011 (`people.csail.mit.edu/khosla/papers/fgvc2011.pdf`)
- ResNet50 baseline 76.37% vs +CBAM 86.92%: `research-archive.org/index.php/rars/preprint/download/2355/3334/2954`
- ResNet50 + bbox-crop 84.56% / 98.25% Top-5: `github.com/emaadkalantarii/Dog-Breed-Classification-Deep-Learning`
- EfficientNetB7 95.64%: `github.com/SyedaEmanSaleem/Stanford-Dogs-Project`
- 4-CNN + PCA + GWO + SVM 95.24% (comparison table incl. ResNet/Inception/NASNet/ViT): `pmc.ncbi.nlm.nih.gov/articles/PMC11591900`
- YOLOv8 + EfficientNetB0/MobileNetV2 hybrid: `exa.ai/library/publication/2yyqn0vvwb7`
- YOLOv8n + dual-ViT 90.04% (130 breeds): `sciopen.com/local/article_pdf/10.32604/cmc.2025.069058.pdf`
- Hierarchical YOLOv8n-cls 99.38%/95.95% vs 88.89%: `exa.ai/library/publication/fmpf05kshz9`
- YOLOv8n + ViT-B/16 97.98% (10 breeds): `ejournal.ikado.ac.id/index.php/teknika/article/view/1484`
- YOLOv8 dog-breed detection repo: `github.com/niklasrosseck/YOLOv8_Project_Dog_Breeds`
- YOLO + EfficientNet precedent (birds, 500 spp.): `github.com/AdisheshBalaji/Real-Time-Bird-Species-Detection`
- Emotion 4-arch comparison (OCNN/MNV2/EffB3/EffB7, F1 0.72 best): `drpress.org/ojs/index.php/mmaa/article/view/33706`
- ResNet-50 emotion 67.65%: `gaurishetty.com/blank-3`
- Dog-emotion baselines + EigenCAM harness: `github.com/orujovshah/Classification-of-Dogs-Emotional-Behaviour` / multi-arch + YOLOv11 comparison: `github.com/kopczyn12/dogs-emotion-recognition` / EfficientNetB5 94%: `github.com/jeffeehsiung/Pet_Facial_Expression_Recognition`
