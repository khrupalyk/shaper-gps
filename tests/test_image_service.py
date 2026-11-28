import json
from pathlib import Path

import pytest
pytest.importorskip('cv2')
pytest.importorskip('shapely')
from fastapi.testclient import TestClient
from PIL import Image,ImageDraw

from shaper.image import ImageShapeModel,validate_sampled_polygon
from shaper.raster_outline import extract_outline
from shaper.api import create_app
from shaper.common import BackendUnavailable,GenerationError


class Renderer:
    model_key='synthetic-test-renderer'
    def __init__(self,invalid=0,identity='one'):
        self.identity={'checksum':identity};self.provenance={'model':self.model_key,'model_license':'test fixture'}
        self.calls=[];self.invalid=invalid;self.available=True
    def check_ready(self):
        if not self.available:raise BackendUnavailable('Unavailable fixture')
    def render(self,text,seed):
        self.check_ready();self.calls.append((text,seed))
        image=Image.new('RGB',(128,128),'white')
        if len(self.calls)>self.invalid:
            ImageDraw.Draw(image).polygon([(30,25),(90,25),(105,75),(80,100),(45,95),(20,60)],fill='black')
        return image


def contract(points,count):
    assert len(points)==count and points[0]!=points[-1]
    assert all(-1<=v<=1 for point in points for v in point)
    for axis in (0,1):assert min(p[axis] for p in points)+max(p[axis] for p in points)==pytest.approx(0)


def test_full_contour_cache_resamples_without_inference_across_instances(tmp_path):
    renderer=Renderer();model=ImageShapeModel(renderer,tmp_path)
    for count in (3,128,256,1024):contract(model.generate('test shape',count),count)
    assert len(renderer.calls)==1 and model.last_run['cache_hit']
    second=Renderer();restored=ImageShapeModel(second,tmp_path)
    assert restored.generate('test shape',256)==model.generate('test shape',256)
    assert not second.calls and restored.last_run['cache_hit']
    data=json.loads(next(tmp_path.glob('*.json')).read_text())
    assert len(data['vertices'])<128  # Full boundary corners, not an already resampled array.
    image=Renderer().render('test shape',42)
    assert model.generate('test shape',256)==extract_outline(image,median_pixels=3,simplify_pixels=.75)[0]


def test_invalid_contours_retry_once_and_never_fall_back(tmp_path):
    recovered=Renderer(invalid=1);model=ImageShapeModel(recovered,tmp_path/'good')
    contract(model.generate('shape',128),128)
    assert [seed for _,seed in recovered.calls]==[42,43]
    assert model.last_run['provenance']['seed']==43
    failed=Renderer(invalid=2);model=ImageShapeModel(failed,tmp_path/'bad')
    with pytest.raises(GenerationError,match='two image attempts'):model.generate('shape')
    assert len(failed.calls)==2 and not (tmp_path/'bad').exists()


def test_changed_model_and_corrupted_cache_require_new_inference(tmp_path):
    first=ImageShapeModel(Renderer(),tmp_path);first.generate('shape')
    path=next(tmp_path.glob('*.json'));data=json.loads(path.read_text());data['vertices'][0][0]=100
    path.write_text(json.dumps(data))
    renderer=Renderer();ImageShapeModel(renderer,tmp_path).generate('shape');assert len(renderer.calls)==1
    changed=Renderer(identity='different');ImageShapeModel(changed,tmp_path).generate('shape');assert len(changed.calls)==1


def test_internal_api_identifies_method_and_checks_in_process_readiness(tmp_path):
    renderer=Renderer();model=ImageShapeModel(renderer,tmp_path)
    with TestClient(create_app(model)) as client:
        assert client.get('/config').json()['backend']=='image-contour'
        assert client.get('/ready').status_code==200
        response=client.post('/generate',json={'text':'test shape','points':256})
        assert response.status_code==200
        contract(response.json()['points'],256)
        provenance=response.json()['provenance']
        assert provenance['method']=='generated_image_outer_contour' and provenance['qualified'] is False
        assert provenance['recognition_verified'] is False
        renderer.available=False
        assert client.get('/ready').status_code==503
        assert client.post('/generate',json={'text':'test shape','points':64}).json()['provenance']['cache_hit']
        assert client.post('/generate',json={'text':'another shape','points':64}).status_code==503
        assert client.post('/generate',json={'text':'shape','points':2}).status_code==422


def test_dense_output_validation_rejects_crossings_and_zero_length_edges():
    validate_sampled_polygon([[-1,-1],[1,-1],[0,1]])
    with pytest.raises(ValueError,match='simple'):
        validate_sampled_polygon([[-1,-1],[1,1],[-1,1],[1,-1]])
    with pytest.raises(ValueError,match='zero-length'):
        validate_sampled_polygon([[-1,-1],[1,-1],[1,-1],[0,1]])
