"""Extract the dog from the project's pinned Twemoji layers, preserving its seated pose."""
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import cv2
import numpy as np
import resvg_py
from shapely.geometry import Polygon

from shaper.geometry import normalize

ROOT = Path(__file__).resolve().parents[1]
ASSET = 'emoji:1f415-200d-1f9ba'


def main():
    catalog = json.loads((ROOT/'assets/outlines.json').read_text())
    original = next(e for e in catalog['entries'] if e['id'] == ASSET)
    suffix = '/assets/svg/' + ASSET.split(':')[1] + '.svg'
    with ZipFile(ROOT/'assets/sources/twemoji.zip') as archive:
        name, = (n for n in archive.namelist() if n.endswith(suffix))
        raw = archive.read(name)
    assert hashlib.sha256(raw).hexdigest() == original['source']['sha256']
    svg = ElementTree.fromstring(raw)
    # In the reviewed 19-layer original, 14 is the lead and 15–18 are the harness.
    assert len(svg) == 19
    for accessory in list(svg)[14:]:
        svg.remove(accessory)
    raster = resvg_py.svg_to_bytes(svg_string=ElementTree.tostring(svg, encoding='unicode'),
                                   width=512, height=512, skip_system_fonts=True)
    alpha = cv2.imdecode(np.frombuffer(raster, np.uint8), cv2.IMREAD_UNCHANGED)[:, :, 3]
    components, _ = cv2.findContours((alpha > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if len(components) != 1:
        raise ValueError('Expected a single connected body')
    ring = Polygon(components[0][:, 0, :]).simplify(.65, preserve_topology=True)
    coords = normalize([[float(x), -float(y)] for x, y in list(ring.exterior.coords)[:-1]])
    entry = {'id':'pose:seated-dog', 'name':'seated dog', 'kind':'icon', 'coordinates':coords,
             'source':original['source'], 'adaptation':{'source_asset_id':ASSET, 'outline_extraction_grid':512,
                 'interior_details_removed':True, 'omitted_svg_layers_zero_based':list(range(14,19)),
                 'description':'Leash and harness removed from the original seated service dog.'}}
    (ROOT/'assets/seated-dog.json').write_text(json.dumps(entry, separators=(',', ':'))+'\n')


if __name__ == '__main__':
    main()
