"""Match complete descriptions to reviewed features of a single sourced outline."""
import hashlib
import json
import re
from pathlib import Path


def words(text):
    return ' '.join(re.findall(r'[^\W_]+', text.casefold()))


class ReviewedPoses:
    def __init__(self, catalog_path, entries):
        path = catalog_path.with_name('outline-poses.json')
        raw = path.read_bytes() if path.is_file() else b'{}'
        manifest = json.loads(raw)
        fingerprint = hashlib.sha256(raw)
        fingerprint.update(Path(__file__).read_bytes())
        for name in manifest.get('additional_outlines', []):
            if '/' in name or '\\' in name or not name.endswith('.json'):
                raise ValueError('Expected a sibling outline file')
            data = path.with_name(name).read_bytes()
            fingerprint.update(data)
            entry = json.loads(data)
            if entry['id'] in entries:
                raise ValueError('Duplicate outline variant')
            entries[entry['id']] = entry
        self.digest = fingerprint.hexdigest()
        self.phrases = {}
        for feature, aliases in manifest.get('features', {}).items():
            for alias in [feature, *aliases]:
                phrase = words(alias)
                if self.phrases.setdefault(phrase, feature) != feature:
                    raise ValueError('Ambiguous feature phrase in pose manifest')
        self.by_subject = {}
        for row in manifest.get('variants', []):
            entry = entries[row['asset']]
            features = frozenset(row['features'])
            if not features.issubset(self.phrases.values()):
                raise ValueError('Undefined feature in pose manifest')
            for subject in row['subjects']:
                self.by_subject.setdefault(words(subject), []).append((entry, features))
        # Longer phrases carry more specific semantics (e.g. "standing on one leg").
        phrases = sorted(self.phrases, key=len, reverse=True)
        self.pattern = re.compile('(?:' + '|'.join(map(re.escape, phrases)) + r')(?= |$)') if phrases else None

    def _parse(self, text):
        features = []
        while text:
            # Only grammatical connectors may occur between reviewed phrases.
            text = re.sub(r'^(?:(?:that is|which is|with|has|is|and|its|a|an|the) )+', '', text)
            match = self.pattern.match(text)
            if not match:
                return None
            features.append(self.phrases[match[0]])
            text = text[match.end():].lstrip()
        return features

    def match(self, text, exact):
        if not self.pattern:
            return None, []
        tokens = words(text).split()
        for i, subject in enumerate(tokens):
            if subject not in self.by_subject:
                continue
            before = self._parse(' '.join(tokens[:i]))
            after = self._parse(' '.join(tokens[i+1:]))
            if before is None or after is None or not (before or after):
                continue
            features = list(dict.fromkeys(before + after))
            candidates = [entry for entry, known in self.by_subject[subject] if known.issuperset(features)]
            if len(candidates) == 1:
                return candidates[0], features
            default = exact(subject)
            if default and any(entry['id'] == default['id'] for entry in candidates):
                return default, features
        return None, []

