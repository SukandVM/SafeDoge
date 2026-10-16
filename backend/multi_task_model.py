"""Reference copy of the Kaggle training architecture (SafeDoge_DogRisk_Model.ipynb).

This module is DOCUMENTATION ONLY — it is never imported at runtime.
Inference is served from ``models/dog_risk_model.onnx`` via ``ml/dog_model.py``
(ONNX Runtime, no torch dependency on the server).

Keep this in sync with the notebook's ``MultiTaskDogModel`` cell. If the
training architecture changes, re-export the ONNX file and update this copy.

Architecture summary:
    Input (3, 224, 224)
    -> EfficientNet-B0 backbone (ImageNet pretrained, _fc replaced by Identity)
    -> Global Average Pooling -> 1280-d feature vector
    -> Breed Head:   Dropout(0.3) -> Linear(1280, 512) -> BatchNorm1d
                     -> ReLU -> Dropout(0.2) -> Linear(512, num_breeds=120)
    -> Emotion Head: Dropout(0.3) -> Linear(1280, 128) -> BatchNorm1d
                     -> ReLU -> Linear(128, num_emotions=4)

ONNX export contract (must match):
    input_names  = ['input']                        # float32 [B, 3, 224, 224]
    output_names = ['breed_logits', 'emotion_logits']
    opset_version = 18
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from efficientnet_pytorch import EfficientNet

NUM_BREEDS = 120
NUM_EMOTIONS = 4


class MultiTaskDogModel(nn.Module):
    """
    Multi-task model: EfficientNet-B0 backbone with breed + emotion heads.

    Architecture:
        Input (3, 224, 224)
        -> EfficientNet-B0 backbone (pretrained on ImageNet)
        -> Global Average Pooling -> 1280-d feature vector
        -> Breed Head: Dropout(0.3) -> Linear(1280, 512) -> ReLU -> Dropout(0.2) -> Linear(512, num_breeds)
        -> Emotion Head: Dropout(0.3) -> Linear(1280, 128) -> ReLU -> Linear(128, num_emotions)
    """

    def __init__(self, num_breeds=NUM_BREEDS, num_emotions=NUM_EMOTIONS):
        super().__init__()

        # Backbone: EfficientNet-B0 (ImageNet pretrained)
        self.backbone = EfficientNet.from_pretrained('efficientnet-b0')
        backbone_out_features = 1280  # EfficientNet-B0 output features

        # Remove the original classifier
        self.backbone._fc = nn.Identity()

        # Breed classification head (120 classes)
        self.breed_head = nn.Sequential(
            nn.Dropout(0.3),
            nn.Linear(backbone_out_features, 512),
            nn.BatchNorm1d(512),
            nn.ReLU(inplace=True),
            nn.Dropout(0.2),
            nn.Linear(512, num_breeds),
        )

        # Emotion classification head (4 classes)
        self.emotion_head = nn.Sequential(
            nn.Dropout(0.3),
            nn.Linear(backbone_out_features, 128),
            nn.BatchNorm1d(128),
            nn.ReLU(inplace=True),
            nn.Linear(128, num_emotions),
        )

    def forward(self, x):
        features = self.backbone(x)  # [B, 1280]
        breed_logits = self.breed_head(features)    # [B, num_breeds]
        emotion_logits = self.emotion_head(features)  # [B, num_emotions]
        return breed_logits, emotion_logits

    def predict(self, x):
        """Returns predicted class indices and probabilities."""
        self.eval()
        with torch.no_grad():
            breed_logits, emotion_logits = self.forward(x)
            breed_probs = F.softmax(breed_logits, dim=-1)
            emotion_probs = F.softmax(emotion_logits, dim=-1)
            breed_pred = torch.argmax(breed_probs, dim=-1)
            emotion_pred = torch.argmax(emotion_probs, dim=-1)
        return breed_pred, emotion_pred, breed_probs, emotion_probs
