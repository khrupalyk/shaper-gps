"""Serve the catalogue and Qwen interpreter in front of a local image worker."""
import argparse
from pathlib import Path

import uvicorn

from .api import managed_app
from .hybrid import HybridShapeModel
from .config import ROOT, IMAGE_PROFILE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--interpreter-url', default='http://127.0.0.1:18109/v1')
    parser.add_argument('--image-url', default='http://127.0.0.1:8009')
    parser.add_argument('--catalog', type=Path, default=ROOT/'assets/outlines.json')
    parser.add_argument('--cache-dir', type=Path, default=ROOT/'.cache/hybrid')
    args = parser.parse_args()
    model = HybridShapeModel(catalog=args.catalog, image_url=args.image_url,
                             interpreter_url=args.interpreter_url,cache_dir=args.cache_dir)
    try:
        config = model.image.get('/config').json()
        if config.get('model') != IMAGE_PROFILE.name:
            parser.error('The image endpoint must serve the pinned studio model.')
    except BaseException:
        model.close()
        raise
    uvicorn.run(managed_app(model, model.close),host='127.0.0.1',port=args.port)


if __name__=='__main__':
    main()
