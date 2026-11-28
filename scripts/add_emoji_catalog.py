"""Append Twemoji vector silhouettes; preserve CC-BY-4.0 provenance.

The 288px raster is an intermediate contour-extraction grid, never an LLM
output. Interior holes are filled and tiny isolated details may be omitted.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import zipfile
import resvg_py
import cv2
import numpy as np
from shapely.geometry import Polygon

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from shaper.geometry import normalize
REV='b6b55fef1e8636b540a6d016a4729ca8cdf2e60b'


def main():
    source=ROOT/'assets/sources'
    names={}
    for line in (source/'emoji-test.txt').read_text().splitlines():
        if '; fully-qualified' not in line:continue
        codes=line.split(';')[0].split()
        key='-'.join(hex(int(c,16))[2:] for c in codes if c!='FE0F')
        match=re.search(r'#\s+\S+\s+E[\d.]+\s+(.+)',line)
        if match:names[key]=match.group(1)
    path=ROOT/'assets/outlines.json';data=json.loads(path.read_text())
    data['entries']=[e for e in data['entries'] if not e['id'].startswith('emoji:')]
    rejected=[];count=0
    with zipfile.ZipFile(source/'twemoji.zip') as archive:
        license_name=next(n for n in archive.namelist() if n.endswith('/LICENSE-GRAPHICS'))
        (source/'TWEMOJI-LICENSE-GRAPHICS').write_bytes(archive.read(license_name))
        for name in sorted(archive.namelist()):
            if '/assets/svg/' not in name or not name.endswith('.svg'):continue
            stem=Path(name).stem;key=stem.replace('-fe0f','')
            if key not in names:continue
            label=names[key]
            # Flags represent multicolour rectangles, not country outlines.
            if label.startswith('flag:'):continue
            raw=archive.read(name)
            try:
                png=resvg_py.svg_to_bytes(svg_string=raw.decode(),width=288,height=288,skip_system_fonts=True)
                raster=cv2.imdecode(np.frombuffer(png,np.uint8),cv2.IMREAD_UNCHANGED)
                mask=(raster[:,:,3]>127).astype(np.uint8)*255
                # Bridge a maximum 3%-of-canvas gap between decorative pieces.
                mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((9,9),np.uint8))
                contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
                areas=[cv2.contourArea(c) for c in contours]
                largest=contours[int(np.argmax(areas))]
                retained=max(areas)/sum(areas)
                if retained<.95:raise ValueError('Disconnected major parts')
                polygon=Polygon(largest[:,0,:]).simplify(.6,preserve_topology=True)
                if not polygon.is_valid:raise ValueError('Invalid polygon')
                coords=normalize([[float(x),float(-y)] for x,y in list(polygon.exterior.coords)[:-1]])
                data['entries'].append({'id':'emoji:'+stem,'name':label,'kind':'icon','coordinates':coords,
                 'source':{'author':'Twitter, Inc. and other Twemoji contributors','license':'CC-BY-4.0',
                           'license_url':'https://creativecommons.org/licenses/by/4.0/',
                           'url':f'https://github.com/jdecked/twemoji/blob/{REV}/assets/svg/{stem}.svg',
                           'revision':REV,'sha256':hashlib.sha256(raw).hexdigest()},
                 'adaptation':{'interior_details_removed':True,'outline_extraction_grid':288,
                               'gap_closing_kernel_pixels':9,'largest_component_fraction':retained}})
                count+=1
            except Exception as exc:rejected.append({'name':label,'reason':str(exc)})
    data['sources']['twemoji_archive_sha256']=hashlib.sha256((source/'twemoji.zip').read_bytes()).hexdigest()
    data['sources']['unicode_labels_sha256']=hashlib.sha256((source/'emoji-test.txt').read_bytes()).hexdigest()
    path.write_text(json.dumps(data,separators=(',',':'))+'\n')
    path.with_name('emoji-build.json').write_text(json.dumps({'accepted':count,'rejected':rejected},indent=2))
    print(count,'emoji outlines added;',len(data['entries']),'total',flush=True)


if __name__=='__main__':main()
