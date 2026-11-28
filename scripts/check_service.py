"""Verify real map generation, provenance, and resolution-independent caching."""
import argparse
import json
from pathlib import Path
import time

import httpx
from shapely.geometry import Polygon

from shaper.config import IMAGE_PROFILE, ROOT


def check_points(points, count):
    assert len(points) == count and points[0] != points[-1]
    assert all(len(p) == 2 and all(-1 <= v <= 1 for v in p) for p in points)
    assert all(abs(min(p[k] for p in points) + max(p[k] for p in points)) < 1e-8 for k in (0, 1))
    polygon = Polygon(points)
    assert polygon.is_valid and polygon.area > 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8002')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--full', action='store_true', help='Replay all 20 saved service descriptions.')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    reference_dir = ROOT/'evaluation/service/recorded'
    references = json.loads((reference_dir/'records.json').read_text())
    prompts = [row['prompt'] for row in references] if args.full else ['a boot with a high heel']
    controls = {'dog':'emoji:1f415', 'Ukraine':'country:UKR', 'umprella':'emoji:2602',
                'pengius':'emoji:1f427', 'a dog sitting with its tail curled upward':'pose:seated-dog'}
    rows = []
    with httpx.Client(base_url=args.url, trust_env=False, timeout=125) as client:
        for prompt, asset in controls.items():
            for count in (3, 128, 256, 16384):
                response = client.post('/generate', json={'text':prompt, 'points':count})
                response.raise_for_status()
                data = response.json()
                check_points(data['points'], count)
                assert data['provenance']['asset_id'] == asset
        for i, prompt in enumerate(prompts):
            started = time.monotonic()
            response = client.post('/generate', json={'text':prompt, 'points':128})
            response.raise_for_status()
            data = response.json()
            check_points(data['points'], 128)
            provenance = data['provenance']
            if provenance['method'] == 'generated_image_outer_contour':
                assert provenance['model'] == IMAGE_PROFILE.name and provenance['segmenter'] == 'U2NETP'
            reference = next(row for row in references if row['prompt'] == prompt)
            assert data['points'] == json.loads((reference_dir/reference['points_file']).read_text()), prompt
            (args.output/f'{i:02}.json').write_text(json.dumps(data['points'])+'\n')
            row = {'prompt':prompt, 'seconds':time.monotonic()-started,
                   'matches_recorded_coordinates':True, 'provenance':provenance}
            rows.append(row)
            (args.output/'records.json').write_text(json.dumps(rows,indent=2)+'\n')
            print(prompt, 'matched', round(row['seconds'], 3), flush=True)
        response = client.post('/generate', json={'text':'a boot with a high heel', 'points':16384})
        response.raise_for_status()
        data = response.json()
        check_points(data['points'], 16384)
        assert data['provenance']['cache_hit'] and data['provenance']['image_attempts'] == 0
        (args.output/'summary.json').write_text(json.dumps({
            'control_requests':len(controls)*4, 'recorded_shapes_matched':len(rows),
            'uncached_image_requests':sum(row['provenance'].get('image_attempts',0)>0 for row in rows),
            'cached_resampling_points':16384, 'new_image_attempts_during_resampling':0,
        }, indent=2)+'\n')


if __name__ == '__main__':
    main()
