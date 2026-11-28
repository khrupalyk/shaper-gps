from pathlib import Path

import httpx
import pytest
from shapely.geometry import Polygon

from shaper.hybrid import HybridShapeModel
from shaper.config import ROOT
from shaper.common import BackendUnavailable, GenerationError


@pytest.fixture
def model(tmp_path):
    model = HybridShapeModel(catalog=ROOT/'assets/outlines.json', image_url='http://127.0.0.1:8008',
                             interpreter_url='http://127.0.0.1:18109/v1',cache_dir=tmp_path)
    yield model
    model.close()


def test_exact_names_and_reviewed_features_need_no_inference(model):
    for text, target in [('dog','emoji:1f415'),('dog face','emoji:1f436'),('penguins','emoji:1f427'),
                         ('map of Ukraine','country:UKR'),('closed umbrella','emoji:1f302'),
                         ('body with hands and legs','emoji:1f9cd')]:
        points = model.generate(text,128)
        assert Polygon(points).is_valid
        assert model.last_run['provenance']['asset_id']==target
        assert model.last_run['provenance']['interpreter'] is None


def test_guarded_correction_and_resolution_independent_cache(model,monkeypatch):
    calls=[]
    def correct(token, choices):
        assert len(choices)==1
        calls.append(token)
        return choices[0]
    monkeypatch.setattr(model.interpreter,'correct',correct)
    for typo,name in [('umprella','umbrella'),('pengius','penguin')]:
        for n in [3,128,16384]:
            assert model.generate(typo,n)==model.generate(name,n)
    assert calls==['umprella','pengius']
    with pytest.raises(ValueError,match='Did you mean'):
        model.generate('fot')


def test_rewriter_cannot_discard_pose_or_use_generic_asset(model,monkeypatch):
    monkeypatch.setattr(model.interpreter,'rewrite', lambda text:
                        {'subject':'chair','caption':'a chair','features':['red']})
    text = 'dog kneeling with its tail curled upward'
    intent = model.interpret(text)
    assert intent['entry_id'] is None and intent['visual_prompt'].startswith(text) and 'chair' not in intent['visual_prompt']
    assert intent['requested_features']==[]


def test_reviewed_pose_requires_all_modifiers_and_keeps_full_body(model, monkeypatch):
    def unexpected(*args):
        pytest.fail('A reviewed pose should resolve locally')
    monkeypatch.setattr(model.interpreter, 'rewrite', unexpected)
    for prompt in ('a dog sitting with its tail curled upward', 'a seated dog with a curled up tail'):
        for n in (3, 128, 16384):
            points = model.generate(prompt, n)
            provenance = model.last_run['provenance']
            assert provenance['asset_id'] == 'pose:seated-dog'
            assert provenance['adaptation']['source_asset_id'] == 'emoji:1f415-200d-1f9ba'
            assert provenance['requested_features'] == ['sitting', 'upward-curled tail']
            assert len(points) == n and points[0] != points[-1] and Polygon(points).is_valid
            assert all(abs(v) <= 1 for p in points for v in p)
            assert all(abs(min(p[k] for p in points) + max(p[k] for p in points)) < 1e-8 for k in (0, 1))
    assert model.generate('dog') != model.generate('seated dog')


@pytest.mark.parametrize('text', [
    'dog not sitting with its tail curled upward', 'dog sitting with its tail curled downward',
    'dog sitting with two tails', 'dog sitting beside another dog', 'dog sitting or standing',
    'flamingo standing on both legs', 'camel with three humps', 'an umbrella without a hooked handle',
])
def test_unsupported_pose_is_sent_to_image_generation(model, monkeypatch, text):
    monkeypatch.setattr(model.interpreter, 'rewrite', lambda t: {'subject':t, 'caption':t, 'features':[]})
    assert model.interpret(text)['entry_id'] is None


def test_pose_matching_across_catalogue_families(model):
    for text, expected in [('a bat with outstretched wings','emoji:1f987'),
                           ('two-humped camel','emoji:1f42b'),
                           ('a flamingo with one leg raised','emoji:1f9a9'),
                           ('umbrella with a curved handle','emoji:2602')]:
        assert model.interpret(text)['entry_id'] == expected


def test_image_failure_does_not_cache_a_substitution(model,monkeypatch):
    monkeypatch.setattr(model.interpreter,'rewrite',lambda text:
                        {'subject':'dog','caption':text,'features':['sitting']})
    model.image.close()
    model.image=httpx.Client(base_url='http://test',transport=httpx.MockTransport(
        lambda request:httpx.Response(502,json={'detail':'bad contour'})))
    with pytest.raises(GenerationError,match='valid contour'):
        model.generate('a dog kneeling')
    assert model.db.execute('select count(*) from interpretations').fetchone()[0]==0


def test_unavailable_interpreter_preserves_exact_coverage(model,monkeypatch):
    def offline(*args): raise BackendUnavailable('unavailable')
    monkeypatch.setattr(model.interpreter,'correct',offline)
    with pytest.raises(BackendUnavailable):
        model.generate('pengius')
    assert len(model.generate('Ukraine',16))==16


def test_typo_after_adjective_preserves_the_modifier(model,monkeypatch):
    monkeypatch.setattr(model.interpreter,'correct',lambda token, choices: choices[0])
    monkeypatch.setattr(model.interpreter,'rewrite',lambda text:
                        {'subject':'umbrella','caption':text,'features':['bent handle']})
    intent=model.interpret('a blue umprella with a bent handle')
    assert intent['entry_id'] is None
    assert intent['correction']=='blue umbrella with a bent handle'
    assert 'bent handle' in intent['visual_prompt']


def test_invented_attributes_are_removed_from_the_caption(model,monkeypatch):
    monkeypatch.setattr(model.interpreter,'rewrite',lambda text:
                        {'subject':'dog','caption':text+' with a striped hat','features':['striped hat']})
    intent=model.interpret('dog standing on two legs')
    assert 'two legs' in intent['visual_prompt']
    assert 'hat' not in intent['visual_prompt'] and intent['requested_features']==[]
