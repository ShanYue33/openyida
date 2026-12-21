"""General phonetic alternatives for a proposed issue, never error detection.

Dictionary presence/frequency does not establish correctness. Every proposal
still needs source-bound, independent semantic validation in text_evidence.
"""
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path


@lru_cache(maxsize=1)
def index():
    root=Path(__file__).with_name('language_data')
    raw=(root/'phonetic-index.json.gz').read_bytes()
    manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    if hashlib.sha256(raw).hexdigest()!=manifest['sha256']:raise ValueError('Language index integrity mismatch')
    data=json.loads(gzip.decompress(raw));patterns={}
    for word,frequency in data['words'].items():
        for i in range(len(word)):
            patterns.setdefault(word[:i]+'□'+word[i+1:],[]).append((word,frequency))
    return data,patterns


@lru_cache(maxsize=128)
def alternatives(text):
    data,patterns=index();found={}
    for width in (2,3,4):
        for start in range(len(text)-width+1):
            token=text[start:start+width]
            for i,ch in enumerate(token):
                sounds=set(data['characters'].get(ch,[]))
                if not sounds:continue
                for word,frequency in patterns.get(token[:i]+'□'+token[i+1:],[]):
                    if word==token or not sounds.intersection(data['characters'].get(word[i],[])):continue
                    corrected=text[:start]+word+text[start+width:]
                    found[corrected]=max(frequency,found.get(corrected,0))
    # Frequency only orders candidate recall; it never authorizes a change.
    return tuple(sorted(found,key=lambda sentence:(-found[sentence],sentence))[:12])
