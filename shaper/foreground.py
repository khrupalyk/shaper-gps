"""Produce a dark foreground mask using the pinned U²-Net small saliency model."""
import cv2
import numpy as np
from PIL import Image

from .common import GenerationError


class ForegroundMask:
    def __init__(self, path):
        self.weights = np.fromfile(path, dtype=np.uint8)

    def _network(self):
        net = cv2.dnn.readNetFromONNX(self.weights)
        net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        return net

    def __call__(self, image):
        resized = image.convert('RGB').resize((256, 256), Image.Resampling.LANCZOS)
        pixels = np.array(resized, dtype=np.float32)
        pixels /= max(float(pixels.max()), 1.)
        pixels -= np.array([.485, .456, .406], dtype=np.float32)
        pixels /= np.array([.229, .224, .225], dtype=np.float32)
        # Keep weights loaded, but release OpenCV activations before the next diffusion pass.
        net = self._network()
        net.setInput(np.ascontiguousarray(pixels.transpose(2, 0, 1)[None]))
        # 1959 is the fused saliency output of this exact ONNX export.
        try:
            mask = net.forward('1959')
        except cv2.error as exc:
            raise GenerationError('Foreground inference failed') from exc
        if mask.shape != (1, 1, 256, 256) or not np.isfinite(mask).all():
            raise GenerationError('Invalid foreground model output')
        mask = mask[0, 0]
        lo, hi = float(mask.min()), float(mask.max())
        if hi - lo < .1 or hi < .5:
            # The shared contour validator retries an empty mask with the second seed.
            return Image.new('L', image.size, 255)
        gray = np.rint(255 * (hi-mask) / (hi-lo)).astype(np.uint8)
        return Image.fromarray(gray).resize(image.size, Image.Resampling.LANCZOS)
