"""YOLO 模型加载、推理与四类垃圾结果适配。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from .protocol import WasteType


@dataclass
class Detection:
    waste_type: WasteType
    class_name: str
    confidence: float
    box: Tuple[int, int, int, int]


class Detector(ABC):
    @abstractmethod
    def detect(self, frame: np.ndarray) -> List[Detection]:
        raise NotImplementedError


class YoloDetector(Detector):
    """加载指定权重，并把模型原始类别映射到四类垃圾。"""

    DEFAULT_CLASS_MAP = {
        "bottolad": WasteType.RECYCLABLE,
        "plasticbottle": WasteType.RECYCLABLE,
        "box": WasteType.RECYCLABLE,
        "can": WasteType.RECYCLABLE,
        "papercup": WasteType.RECYCLABLE,
        "yangleduo": WasteType.RECYCLABLE,
        "potato": WasteType.KITCHEN,
        "carrot": WasteType.KITCHEN,
        "qincarrot": WasteType.KITCHEN,
        "redcarrot": WasteType.KITCHEN,
        "whitcarrot": WasteType.KITCHEN,
        "battery": WasteType.HAZARDOUS,
        "drug": WasteType.HAZARDOUS,
        "cobblestone": WasteType.OTHER,
        "porcelain": WasteType.OTHER,
    }

    def __init__(
        self,
        weights: Optional[str] = None,
        model=None,
        confidence: float = 0.50,
        device: Optional[str] = None,
    ) -> None:
        if not 0.0 < confidence <= 1.0:
            raise ValueError("置信度阈值必须在 (0, 1] 范围内")
        if model is None:
            if not weights:
                raise ValueError("必须指定 YOLO 权重文件")
            weight_path = Path(weights)
            if not weight_path.is_file():
                raise FileNotFoundError("YOLO 权重不存在：{}".format(weight_path))
            try:
                import torch
                from ultralytics import YOLO
            except ImportError as exc:
                raise RuntimeError("未安装 YOLO 运行环境") from exc
            self.device = device or ("cuda:0" if torch.cuda.is_available() else "cpu")
            self.model = YOLO(str(weight_path))
        else:
            self.model = model
            self.device = device or "cpu"

        self.confidence = confidence
        model_names = getattr(self.model, "names", {})
        names = model_names.values() if isinstance(model_names, dict) else model_names
        unknown = sorted(set(names) - set(self.DEFAULT_CLASS_MAP))
        if unknown:
            raise ValueError("权重中存在未配置类别：{}".format(", ".join(unknown)))

    def detect(self, frame: np.ndarray) -> List[Detection]:
        """调用真实模型，将有效检测按置信度降序返回。"""
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            raise ValueError("推理输入必须是非空图像")
        detections = []
        results = self.model.predict(source=frame, conf=self.confidence,
                                     device=self.device, verbose=False)
        for result in results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                confidence = float(box.conf.item())
                if not np.isfinite(confidence) or confidence < self.confidence:
                    continue
                index = int(box.cls.item())
                try:
                    name = result.names[index]
                    waste_type = self.DEFAULT_CLASS_MAP[name]
                except (KeyError, IndexError) as exc:
                    raise ValueError("推理结果存在未配置类别：{}".format(index)) from exc
                coordinates = box.xyxy[0].cpu().numpy().reshape(-1)
                if len(coordinates) != 4 or not np.isfinite(coordinates).all():
                    continue
                detections.append(Detection(waste_type, name, confidence,
                                            tuple(int(value) for value in coordinates)))
        return sorted(detections, key=lambda detection: detection.confidence, reverse=True)
