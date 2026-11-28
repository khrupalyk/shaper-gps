"""Catalogue-first silhouette generation with local Qwen interpretation."""
import functools
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
from collections import Counter

import httpx
from .poses import ReviewedPoses
from shaper.curves import validate_count
from .catalogue import OutlineCatalogue
from .config import ROOT, QWEN, IMAGE_PROFILE
from .text import LlamaClient
from .common import BackendTimeout, BackendUnavailable, GenerationError, canonical_text

VERSION = 'map-hybrid-v2'
STRING = {'type': 'string'}
# A rewrite can add composition cues. Novel objects, anatomy, colors and counts
# require evidence in the user's text.
COMPOSITION = set('one single whole full entire complete body subject figure profile side front rear top view viewed facing outline contour visible clearly centered in from the a an of on with and its is are showing seen at to'.split())
STYLE_WORDS = {'a','an','the','with','of','its','is','it','that','and','please','draw','show','me'}
# WordNet covers nouns, verbs, adjectives and adverbs. Preserve relational
# words as well when searching the catalogue for possible misspellings.
RELATION_WORDS = set('above across against along among around behind below beneath beside between beyond during except inside into near opposite outside over through towards underneath upon within without'.split())
REQUEST = re.compile(r'^(?:(?:please )?(?:draw|show me|make) )?(?:a |an |the )?(?:(?:outline|silhouette) of (?:the )?)?', re.I)


def norm(text):
    return ' '.join(re.findall(r"[^\W_]+", text.casefold()))


def singulars(word):
    if word.endswith('ies'):
        yield word[:-3]+'y'
    if word.endswith(('ches','shes','xes','zes','sses')):
        yield word[:-2]
    if word.endswith('s') and not word.endswith(('ss','us','is')):
        yield word[:-1]


def distance(a, b):
    """Optimal string alignment distance, including adjacent transpositions."""
    row = list(range(len(b)+1))
    previous = None
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            cost = min(row[j]+1, current[-1]+1, row[j-1]+(left != right))
            if i>1 and j>1 and left==b[j-2] and a[i-2]==right:
                cost = min(cost, previous[j-2]+1)
            current.append(cost)
        previous, row = row, current
    return row[-1]


class Catalogue:
    def __init__(self, outlines):
        self.outlines = outlines
        self.poses = ReviewedPoses(outlines.catalog_path, outlines.entries)
        self.names = {}
        self.singles = set()
        for entry in outlines.entries.values():
            for name in [entry['name'], *entry.get('aliases', [])]:
                key = norm(name)
                if not key:
                    continue
                # Prefer a named whole object to a variant mentioning it.
                rank = (entry['kind']=='country', bool(entry.get('semantic_review') and 'full body' in entry.get('features', [])),
                        key==norm(entry['name']), entry['id'].startswith('emoji:'), entry['id'])
                if key not in self.names or rank > self.names[key][0]:
                    self.names[key] = (rank, entry)
                if key==norm(entry['name']) and key.isalpha():
                    self.singles.add(key)
        self.prepared = functools.lru_cache(maxsize=24)(
            lambda key: outlines._prepare(outlines.entries[key]))

    def exact(self, text):
        key = norm(text)
        for form in (key, *singulars(key)):
            if form in self.names:
                return self.names[form][1]
        return None

    def match(self, text):
        entry = self.exact(text)
        if entry:
            return entry
        # Only a conjunction of positively reviewed features can select a variant.
        head, sep, tail = text.partition(' with ')
        entry = self.exact(head) if sep else None
        parts = [part.strip() for part in re.split(r',|\band\b', tail) if part.strip()]
        if entry and parts and set(parts) <= set(entry.get('features', [])):
            return entry
        return None

    @functools.lru_cache(maxsize=512)
    def neighbors(self, word):
        if not word.isalpha() or not 3 <= len(word) <= 32:
            return ()
        limit = 2 if len(word)>=6 else 1
        ranked = []
        for name in self.singles:
            if abs(len(name)-len(word))>limit:
                continue
            cost = distance(word, name)
            if cost<=limit:
                ranked.append((cost, name))
        if not ranked:
            return ()
        best = min(cost for cost, _ in ranked)
        return tuple(sorted(name for cost,name in ranked if cost==best))


class Interpreter:
    def __init__(self, client):
        self.client = client
        self.spec = QWEN

    def ask(self, instruction, data, properties):
        schema = {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}
        response = self.client.request('/chat/completions', {
            'model':self.spec['alias'], 'temperature':0, 'seed':42, 'max_tokens':256,
            'messages':[{'role':'system','content':instruction},{'role':'user','content':json.dumps(data)}],
            'chat_template_kwargs':{'enable_thinking':False},
            'response_format':{'type':'json_schema','json_schema':{'name':'interpretation','strict':True,'schema':schema}},
        })
        try:
            if response['model'] != self.spec['alias']:
                raise BackendUnavailable('The configured text interpreter is not loaded.')
            choice = response['choices'][0]
            if choice['finish_reason'] != 'stop':
                raise GenerationError('Text interpreter output was truncated.')
            result = json.loads(choice['message']['content'])
            if not isinstance(result,dict) or set(result)!=set(properties):
                raise ValueError()
            return result
        except (ValueError,TypeError,KeyError,IndexError) as exc:
            raise GenerationError('Text interpreter returned malformed content.') from exc

    def correct(self, word, candidates):
        options = [*candidates, 'unchanged']
        result = self.ask('Choose the likely intended catalogue spelling for this typo. Choose unchanged for an unrelated word.',
                          {'input':word,'candidates':list(candidates)}, {'spelling':{'type':'string','enum':options}})
        if result['spelling'] not in options:
            raise GenerationError('Interpreter returned an unsupported correction.')
        return result['spelling']

    def rewrite(self, text):
        result = self.ask(
            'Write one concise English image caption. Identify the main subject. List its requested visible features. '
            'Use the original subject and pose words in the caption. Make the outer contour clear. '
            'Omit colors, background, drawing style and commentary. Preserve explicit quantities, directions and negation.',
            {'description':text}, {'subject':STRING,'features':{'type':'array','items':STRING},'caption':STRING})
        if not all(isinstance(result[k],str) and result[k].strip() for k in ('subject','caption')) or not isinstance(result['features'],list) or not all(isinstance(v,str) for v in result['features']):
            raise GenerationError('Interpreter returned an incomplete caption.')
        return result


class HybridShapeModel:
    backend = 'hybrid'
    model_key = 'catalogue-qwen3-' + IMAGE_PROFILE.name

    def __init__(self, *, catalog, image_url, interpreter_url, cache_dir):
        outlines = OutlineCatalogue(catalog)
        self.catalog = Catalogue(outlines)
        self.interpreter = Interpreter(LlamaClient(interpreter_url, timeout=90))
        self.image = httpx.Client(base_url=image_url.rstrip('/'), timeout=httpx.Timeout(115, connect=3), trust_env=False)
        self.identity = hashlib.sha256(json.dumps([VERSION,hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            outlines.catalog_sha256,outlines.annotation_sha256,self.catalog.poses.digest,QWEN['sha256']],sort_keys=True).encode()).hexdigest()
        self.lock = threading.Lock()
        cache_dir.mkdir(parents=True,exist_ok=True)
        self.db = sqlite3.connect(cache_dir/'interpretation.sqlite3',check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS interpretations (key TEXT PRIMARY KEY, data TEXT NOT NULL)')
        self.last_run = {}
        # Protect correctly spelled, out-of-catalogue words from near-neighbor corrections.
        dictionary = ROOT/'assets/sources/corpora/wordnet/index.noun'
        self.dictionary = set()
        for suffix in ('noun','adj','verb','adv'):
            with dictionary.with_suffix('.'+suffix).open() as stream:
                for line in stream:
                    if not line.startswith(' '):
                        word = line.partition(' ')[0]
                        if word.isalpha():
                            self.dictionary.add(word)

    def close(self):
        self.image.close()
        self.db.close()

    def check_ready(self):
        models = self.interpreter.client.request('/models',timeout=2)
        if self.interpreter.spec['alias'] not in [m.get('id') for m in models.get('data',[])]:
            raise BackendUnavailable('Qwen interpreter is unavailable.')
        try:
            if self.image.get('/ready',timeout=3).status_code != 200:
                raise BackendUnavailable('Image generator is unavailable.')
        except httpx.HTTPError as exc:
            raise BackendUnavailable('Image generator is unavailable.') from exc

    def interpret(self, text):
        literal = REQUEST.sub('',text,count=1).strip(' .?!') or text
        entry = self.catalog.match(literal.casefold())
        country_query = re.fullmatch(r'map of (?:the )?(.+)', literal, re.I)
        if country_query:
            country = self.catalog.exact(country_query[1])
            if country and country['kind'] == 'country':
                entry = country
        matched_features = []
        if entry is None:
            entry, matched_features = self.catalog.poses.match(literal, self.catalog.exact)
        corrected = None
        used_model = False
        if entry is None:
            # Preserve ordinary vocabulary and repair plausible subject spellings
            # even when an adjective comes first or the noun is inside a clause.
            replacements = {}
            for match in re.finditer(r"[^\W_]+",literal):
                token = match[0].casefold()
                if (token in replacements or self.catalog.exact(token) or token in self.dictionary
                        or token in STYLE_WORDS or token in RELATION_WORDS or (match.start() and len(token)<5)):
                    continue
                stems = list(singulars(token))
                for suffix in ('ed','ing'):
                    if token.endswith(suffix):
                        stem = token[:-len(suffix)]
                        stems.extend((stem,stem+'e',stem[:-1] if len(stem)>2 and stem[-1]==stem[-2] else stem))
                if any(stem in self.dictionary for stem in stems):
                    continue
                choices = self.catalog.neighbors(token)
                if len(choices)>1:
                    raise ValueError('Did you mean '+', '.join(choices[:6])+'? Enter the intended name.')
                if choices:
                    if len(replacements)>=3:
                        raise ValueError('Too many uncertain spellings. Please clarify the description.')
                    chosen = self.interpreter.correct(token,choices)
                    used_model = True
                    if chosen=='unchanged':
                        raise ValueError('Did you mean '+choices[0]+'? Enter the intended name.')
                    replacements[token] = chosen
            if replacements:
                literal = re.sub(r"[^\W_]+",lambda m: replacements.get(m[0].casefold(),m[0]),literal)
                corrected = literal
                entry = self.catalog.match(literal.casefold())
                if entry is None:
                    entry, matched_features = self.catalog.poses.match(literal, self.catalog.exact)
                if country_query:
                    candidate = self.catalog.exact(re.sub(r'^map of (?:the )?', '', literal, flags=re.I))
                    if candidate and candidate['kind']=='country':
                        entry = candidate
        if entry:
            features = matched_features or [feature for feature in entry.get('features',[]) if feature in norm(literal)]
            return {'entry_id':entry['id'],'subject':entry['name'],'requested_features':features,
                    'visual_prompt':None,'correction':corrected,'used_interpreter':used_model}
        rw = self.interpreter.rewrite(literal)
        caption = rw['caption'].strip(' .')
        # The small model sometimes substitutes a different subject or drops a limb.
        # Accept elaboration only when it retains the user's content tokens.
        mandatory = Counter(t for t in norm(literal).split() if t not in STYLE_WORDS)
        caption_words = norm(caption).split()
        invented = set(caption_words) - set(norm(literal).split()) - COMPOSITION
        if mandatory - Counter(caption_words) or invented or len(caption)>250:
            caption = literal + ', whole subject in view'
        subject = rw['subject'].strip()
        if not norm(subject) or not set(norm(subject).split()) <= set(norm(literal).split()):
            subject = literal
        return {'entry_id':None,'subject':subject,
                'requested_features':[v for v in rw['features'] if norm(v) and norm(v) in norm(literal)],
                'visual_prompt':caption,'correction':corrected,'used_interpreter':True}

    def generate(self,text,points=128,*,use_cache=True):
        text = canonical_text(text)
        validate_count(points)
        with self.lock:
            key = hashlib.sha256(json.dumps([self.identity,text]).encode()).hexdigest()
            saved = self.db.execute('SELECT data FROM interpretations WHERE key=?',(key,)).fetchone() if use_cache else None
            intent = json.loads(saved[0]) if saved else self.interpret(text)
            if intent['entry_id']:
                entry = self.catalog.outlines.entries[intent['entry_id']]
                pairs = self.catalog.prepared(entry['id']).sample(points)
                provenance = {'method':'sourced_vector_retrieval','asset_id':entry['id'],'asset_name':entry['name'],
                              'source':entry['source'],'adaptation':entry['adaptation'],'catalog_sha256':self.catalog.outlines.catalog_sha256}
            else:
                try:
                    response = self.image.post('/generate',json={'text':intent['visual_prompt'],'points':points})
                except httpx.TimeoutException as exc:
                    raise BackendTimeout('Image generation timed out.') from exc
                except httpx.HTTPError as exc:
                    raise BackendUnavailable('Image generator is unavailable.') from exc
                if response.status_code==422:
                    raise ValueError('Description exceeds the image model limits. Shorten the description.')
                if response.status_code==504:
                    raise BackendTimeout('Image generation timed out.')
                if response.status_code in (429,503):
                    raise BackendUnavailable('Image generator is busy or unavailable.')
                if response.status_code!=200:
                    raise GenerationError('Image model could not produce a valid contour.')
                try:
                    data = response.json()
                    pairs,provenance = data['points'],data['provenance']
                    if (not isinstance(pairs,list) or len(pairs)!=points or
                            provenance.get('method')!='generated_image_outer_contour'):
                        raise ValueError('Unexpected image generator response.')
                except (TypeError, KeyError, AttributeError, ValueError) as exc:
                    raise GenerationError('Unexpected image generator response.') from exc
            if use_cache and not saved:
                with self.db:
                    self.db.execute('INSERT OR REPLACE INTO interpretations VALUES (?,?)',(key,json.dumps(intent)))
            self.last_run = {'provenance':{**provenance,'requested_description':text,'interpreted_subject':intent['subject'],
                'requested_features':intent['requested_features'],'visual_prompt':intent['visual_prompt'],
                'correction':intent['correction'],'interpreter':self.interpreter.spec['alias'] if intent['used_interpreter'] else None,
                'interpretation_cache_hit':bool(saved),'selector_version':VERSION,'pose_catalog_sha256':self.catalog.poses.digest}}
            return pairs
