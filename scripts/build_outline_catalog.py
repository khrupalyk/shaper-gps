"""Compile licensed vector assets into an explicit, offline retrieval catalogue.

This is preprocessing of sourced artwork, not model generation. Every entry
retains attribution and the geometry edits applied to its source.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shaper.geometry import normalize

ICON_REV = '82d948812bfe3f269ef8f731dcdb07b08160edc4'
COUNTRY_REV = 'ca96624a56bd078437bca8184e78163e5039ad19'


def country_outline(feature):
    from shapely.geometry import shape
    from shapely.ops import transform
    from pyproj import Transformer
    geographic = shape(feature['geometry'])
    # Choose the mainland before choosing projection; overseas territories must
    # not determine the aspect ratio of the mainland figure.
    components = list(geographic.geoms) if geographic.geom_type == 'MultiPolygon' else [geographic]
    mainland = max(components, key=lambda g: g.area)
    x,y,X,Y = mainland.bounds
    projection = f'+proj=eqc +lat_ts={(y+Y)/2} +lon_0={(x+X)/2} +datum=WGS84 +units=m'
    projected = transform(Transformer.from_crs('EPSG:4326', projection, always_xy=True).transform, mainland)
    coords = normalize(list(projected.exterior.coords)[:-1])
    return coords, projection


def icon_outline(raw):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    from svgpathtools import parse_path
    root = ET.fromstring(raw)
    if any('transform' in node.attrib for node in root.iter()):
        raise ValueError('Transformed SVG not supported by this compiler')
    polygons = []
    for node in root.iter():
        if node.tag.rsplit('}',1)[-1] != 'path' or node.get('fill','').lower() not in ('#fff','#ffffff','white'):
            continue
        for path in parse_path(node.get('d','')).continuous_subpaths():
            if not path.isclosed():
                continue
            vertices = []
            for segment in path:
                n = max(1, min(256, math.ceil(segment.length(error=1e-3)/2)))
                vertices.extend((segment.point(i/n).real, segment.point(i/n).imag) for i in range(n))
            if len(vertices)<3:
                continue
            polygon = Polygon(vertices)
            # Source artwork can contain intersecting paths. Explicit offline
            # repair is recorded in provenance; model predictions never get it.
            if not polygon.is_valid:
                polygon = polygon.buffer(0)
            if not polygon.is_empty and polygon.area > 4:
                polygons.append(polygon)
    if not polygons:
        raise ValueError('No foreground geometry')
    merged = unary_union(polygons)
    # Fill artwork's interior detail. Close small decorative gaps up to 18px
    # (3.5% of its original 512px canvas), keeping the boundary recognizable.
    closed = merged.buffer(9, quad_segs=4).buffer(-9, quad_segs=4)
    parts = list(closed.geoms) if closed.geom_type == 'MultiPolygon' else [closed]
    largest = max(parts,key=lambda p:p.area)
    retained = largest.area/closed.area
    if retained < .95:
        raise ValueError('Significant disconnected components')
    exterior = Polygon(largest.exterior).simplify(.6,preserve_topology=True)
    if not exterior.is_valid or exterior.area < 50:
        raise ValueError('Invalid foreground')
    return normalize([[x,-y] for x,y in list(exterior.exterior.coords)[:-1]]), retained


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'assets/outlines.json')
    args=parser.parse_args()
    from shapely.geometry import Polygon
    archive=ROOT/'assets/sources/game-icons.zip'
    countries=ROOT/'evaluation/sources/countries/natural-earth-ukr-worldview.geojson'
    entries=[]; rejected=[]
    with zipfile.ZipFile(archive) as z:
        names=sorted(n for n in z.namelist() if n.endswith('.svg') and len(n.split('/'))==3)
        for idx,name in enumerate(names):
            _,author,filename=name.split('/')
            stem=filename[:-4]
            try:
                coords,retained=icon_outline(z.read(name))
                entry={'id':f'icon:{author}/{stem}','name':stem.replace('-',' '),'kind':'icon',
                       'coordinates':[[round(x,7),round(y,7)] for x,y in coords],
                       'source':{'author':author,'license':'CC-BY-3.0','license_url':'https://creativecommons.org/licenses/by/3.0/',
                                 'url':f'https://game-icons.net/1x1/{author}/{stem}.html',
                                 'revision':ICON_REV,'sha256':hashlib.sha256(z.read(name)).hexdigest()},
                       'adaptation':{'interior_details_removed':True,'gap_closing_radius_pixels':9,
                                     'canvas_pixels':512,'largest_component_fraction':retained}}
                if not Polygon(entry['coordinates']).is_valid:
                    raise ValueError('Rounding changed topology')
                entries.append(entry)
            except Exception as exc:
                rejected.append({'path':name,'reason':str(exc)})
            if idx%500==0:print(idx,len(entries),'accepted',flush=True)
    for feature in json.loads(countries.read_text())['features']:
        props=feature['properties'];code=props['ADM0_A3']
        try:
            coords,projection=country_outline(feature)
            polygon=Polygon(coords).simplify(.001,preserve_topology=True)
            coords=normalize(list(polygon.exterior.coords)[:-1])
            entries.append({'id':'country:'+code,'name':props['NAME_LONG'],'kind':'country',
                            'aliases':list(set(str(props[k]) for k in ['NAME','ADMIN','NAME_EN','ISO_A3','ADM0_A3'] if props.get(k) and props[k]!='-99')),
                            'coordinates':coords,'source':{'author':'Natural Earth','license':'Public domain',
                            'license_url':'https://www.naturalearthdata.com/about/terms-of-use/',
                            'url':f'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{COUNTRY_REV}/geojson/ne_10m_admin_0_countries_ukr.geojson',
                            'revision':COUNTRY_REV,'sha256':hashlib.sha256(countries.read_bytes()).hexdigest()},
                            'adaptation':{'largest_landmass_only':True,'interior_details_removed':True,'worldview':'Ukraine','projection':projection}})
        except Exception as exc:
            rejected.append({'path':code,'reason':str(exc)})
    result={'version':1,'method':'sourced_vector_retrieval','sources':{'game_icons_archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest()},'entries':entries}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,separators=(',',':'))+'\n')
    args.output.with_suffix('.build.json').write_text(json.dumps({'accepted':len(entries),'rejected':rejected},indent=2))
    print('Finished',len(entries),'entries',args.output.stat().st_size,'bytes',flush=True)


if __name__=='__main__':main()
