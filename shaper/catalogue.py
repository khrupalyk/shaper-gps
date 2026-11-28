"""Load attributed outlines and reviewed annotations without model inference."""
import hashlib
import json
from pathlib import Path
from .common import GenerationError
from .curves import validate_polygon
from .geometry import validate_points


class OutlineCatalogue:
    def __init__(self, catalog):
        self.catalog_path=Path(catalog)
        raw=self.catalog_path.read_bytes()
        self.catalog_sha256=hashlib.sha256(raw).hexdigest()
        data=json.loads(raw)
        if data.get('method')!='sourced_vector_retrieval':
            raise ValueError('Expected a sourced outline catalogue')
        self.entries={e['id']:e for e in data['entries']}
        if len(self.entries)!=len(data['entries']):
            raise ValueError('Duplicate catalogue IDs')
        annotation_path=self.catalog_path.with_name('annotations.json')
        annotation_raw=annotation_path.read_bytes() if annotation_path.exists() else b'{}'
        self.annotation_sha256=hashlib.sha256(annotation_raw).hexdigest()
        for key,annotation in json.loads(annotation_raw).get('entries',{}).items():
            if key in self.entries:
                entry=self.entries[key]
                entry['aliases']=[*entry.get('aliases',[]),*annotation.get('aliases',[])]
                entry['features']=annotation.get('features',[])
                entry['semantic_review']=annotation.get('review')

    def _prepare(self,entry):
        coords=validate_points(entry['coordinates'])
        if len(coords)>16384 or any(abs(v)>1.00000001 for p in coords for v in p):
            raise GenerationError('Invalid catalogue coordinate range or complexity.')
        try:validate_polygon(coords)
        except ValueError as exc:raise GenerationError('Invalid catalogue outline: '+str(exc)) from exc
        from .polygon_sampling import TopologyContour
        return TopologyContour(coords)
