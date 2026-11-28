from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from shaper.config import IMAGE_PROFILE
from shaper.foreground import ForegroundMask
from shaper.raster_outline import extract_contour
from shaper.common import GenerationError


def mask_with(prediction):
    model = ForegroundMask.__new__(ForegroundMask)
    def set_input(tensor):
        assert tensor.shape == (1, 3, 256, 256)
        assert tensor.dtype == np.float32 and np.isfinite(tensor).all()
    model._network = lambda: SimpleNamespace(setInput=set_input, forward=lambda name: prediction)
    return model


def test_studio_mask_preserves_foreground_and_geometry():
    probabilities = np.full((1, 1, 256, 256), .01, dtype=np.float32)
    probabilities[0, 0, 40:200, 60:200] = .99
    image = Image.new('RGB', (512, 512), 'white')
    mask = mask_with(probabilities)(image)
    assert mask.getpixel((256, 256)) == 0 and mask.getpixel((0, 0)) == 255
    contour, fraction = extract_contour(mask, median_pixels=3, simplify_pixels=.75)
    assert fraction == 1 and len(contour.sample(128)) == 128
    assert IMAGE_PROFILE.segment_foreground


def test_unconfident_mask_is_an_empty_outline():
    weak = np.full((1, 1, 256, 256), .3, dtype=np.float32)
    mask = mask_with(weak)(Image.new('RGB', (128, 128)))
    with pytest.raises(ValueError, match='Empty'):
        extract_contour(mask)


def test_invalid_segmentation_output_is_an_error():
    invalid = np.full((1, 1, 256, 256), np.nan, dtype=np.float32)
    with pytest.raises(GenerationError, match='Invalid foreground'):
        mask_with(invalid)(Image.new('RGB', (128, 128)))


def test_bounded_renderer_releases_diffusion_before_mask_and_on_error():
    import base64
    import io
    from shaper.image_server import StudioRenderer
    from shaper.common import BackendTimeout

    renderer = StudioRenderer.__new__(StudioRenderer)
    renderer.profile = IMAGE_PROFILE
    renderer.closed = False
    renderer.process = None
    renderer.tokenizer = SimpleNamespace(encode=lambda text: SimpleNamespace(ids=[1, 2, 3]))
    renderer._start_worker = lambda: setattr(renderer, 'process', object())
    renderer._stop_worker = lambda: setattr(renderer, 'process', None)
    stream = io.BytesIO()
    Image.new('RGB', (512, 512), 'white').save(stream, format='PNG')
    renderer._request = lambda *a, **k: {'images':[base64.b64encode(stream.getvalue()).decode()]}
    def foreground(image):
        assert renderer.process is None
        return image.convert('L')
    renderer.foreground = foreground
    assert renderer.render('a heron in profile', 42).mode == 'L'
    def timeout(*args, **kwargs):
        raise BackendTimeout('timed out')
    renderer._request = timeout
    with pytest.raises(BackendTimeout):
        renderer.render('a heron in profile', 43)
    assert renderer.process is None
    renderer.check_ready()
