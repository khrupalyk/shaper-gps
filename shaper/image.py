"""Cached full-contour coordinates from the pinned studio-image renderer."""
from collections import OrderedDict
import hashlib
import json
import math
from pathlib import Path
import tempfile
import threading
import time

from shaper.curves import EPS, validate_count, validate_polygon
from shaper.geometry import validate_points
from .common import BackendUnavailable, GenerationError, canonical_text
from shaper.polygon_sampling import TopologyContour
from .raster_outline import extract_contour

GEOMETRY_VERSION='sdxs-full-contour-v1'


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def validate_sampled_polygon(points):
    """Use GEOS for dense subdivided outputs; retain explicit zero-edge checks."""
    from shapely.geometry import Polygon
    if len(points)<3 or any(math.dist(a,points[(i+1)%len(points)])<=EPS for i,a in enumerate(points)):
        raise ValueError('Sampled contour has too few points or a zero-length edge')
    polygon=Polygon(points)
    if not polygon.is_valid or polygon.area<1e-6:
        raise ValueError('Sampled contour is not a simple nonzero polygon')


class ImageShapeModel:
    """Experimental generated-image outlines; never catalogue retrieval or an LLM."""
    backend='image-contour'

    def __init__(self,renderer,cache_dir='.cache/image-candidates/contours'):
        self.renderer=renderer;self.model_key=renderer.model_key;self.cache_dir=Path(cache_dir)
        self._memory=OrderedDict();self._lock=threading.Lock();self.last_run={}
        self.identity={'renderer':renderer.identity,'geometry_version':GEOMETRY_VERSION,
                       'seeds':[42,43],'median_pixels':3,'simplify_pixels':.75,
                       'geometry_code_sha256':{name:digest(Path(__file__).with_name(name)) for name in
                           ('raster_outline.py','polygon_sampling.py','geometry.py','curves.py')}}

    def check_ready(self):self.renderer.check_ready()

    def _key(self,text):
        return hashlib.sha256(json.dumps([text,self.identity],sort_keys=True).encode()).hexdigest()

    def _remember(self,key,value):
        self._memory[key]=value;self._memory.move_to_end(key)
        while len(self._memory)>16:self._memory.popitem(last=False)

    def _load(self,key):
        if key in self._memory:
            self._memory.move_to_end(key);return self._memory[key]
        try:
            path=self.cache_dir/(key+'.json')
            if path.stat().st_size>2_000_000:return None
            data=json.loads(path.read_text())
            if data['key']!=key:return None
            vertices=validate_points(data['vertices'])
            if len(vertices)>16384 or vertices[0]==vertices[-1] or any(abs(v)>1.00000001 for p in vertices for v in p):return None
            if any(abs(min(p[a] for p in vertices)+max(p[a] for p in vertices))>1e-8 for a in (0,1)):return None
            if type(data['seed']) is not int or data['seed'] not in (42,43):return None
            fraction=data['largest_component_fraction']
            if type(fraction) not in (int,float) or not math.isfinite(fraction) or not .95<=fraction<=1:return None
            validate_polygon(vertices)
            value=(TopologyContour(vertices),data['seed'],fraction)
            self._remember(key,value);return value
        except (OSError,ValueError,TypeError,KeyError,AttributeError):return None

    def _save(self,key,contour,seed,fraction):
        self.cache_dir.mkdir(parents=True,exist_ok=True);path=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',dir=self.cache_dir,suffix='.tmp',delete=False) as file:
                path=Path(file.name)
                json.dump({'key':key,'vertices':contour.vertices,'seed':seed,'largest_component_fraction':fraction},file,allow_nan=False)
            path.replace(self.cache_dir/(key+'.json'))
        finally:
            if path is not None:path.unlink(missing_ok=True)

    def generate(self,text,points=128,*,use_cache=True):
        text=canonical_text(text);validate_count(points);key=self._key(text);started=time.perf_counter()
        with self._lock:
            self.last_run={'backend':self.backend,'model':self.model_key,'attempts':0,'cache_hit':False}
            value=self._load(key) if use_cache else None
            if value is not None:self.last_run['cache_hit']=True
            else:
                error=None
                for seed in (42,43):
                    self.last_run['attempts']+=1
                    image=self.renderer.render(text,seed)
                    try:
                        contour,fraction=extract_contour(image,median_pixels=3,simplify_pixels=.75)
                        if len(contour.vertices)>16384:raise ValueError('Generated contour is too complex')
                        value=(contour,seed,fraction);break
                    except ValueError as exc:error=exc
                if value is None:raise GenerationError('No valid outline after two image attempts: '+str(error))
                if use_cache:
                    self._save(key,*value);self._remember(key,value)
            contour,seed,fraction=value
            try:
                result=contour.sample(points);validate_sampled_polygon(result)
            except ValueError as exc:raise GenerationError('Cannot represent this outline at the requested resolution: '+str(exc)) from exc
            self.last_run['provenance']={**self.renderer.provenance,'method':'generated_image_outer_contour',
                'qualified':False,'recognition_verified':False,'attributes_verified':False,
                'seed':seed,'cache_hit':self.last_run['cache_hit'],'image_attempts':self.last_run['attempts'],
                'largest_component_fraction':fraction,'geometry_version':GEOMETRY_VERSION,
                'notice':'Experimental image generation followed by outer-contour tracing. Quality targets are not met.'}
            self.last_run['seconds']=time.perf_counter()-started
            return result
