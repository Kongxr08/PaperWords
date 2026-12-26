"""Local ranking only. No definitions are generated or sent to a service."""
import re
from collections import Counter

MODES = {'auto':'自动识别', 'stats':'统计与数学', 'cs':'计算机科学', 'bio':'生命科学',
         'med':'医学', 'psych':'心理学', 'physics':'理化与工程', 'social':'人文社科', 'off':'普通模式'}
LABELS = {
    'stats':'statistics|probability|mathematics|econometrics',
    'cs':'computing|programming|machine learning|computer science|artificial intelligence',
    'bio':'biology|genetics|molecular biology|biochemistry|biotechnology',
    'med':'medicine|anatomy|medical',
    'psych':'psychology|psychiatry|psychoanalysis',
    'physics':'physics|chemistry|organic chemistry|engineering|electrical engineering|astronomy',
    'social':'economics|linguistics|philosophy|sociology',
}
CUES = {
    'stats':'statistical statistics statistically distribution probability variance estimate estimates sample covariates coefficient coefficients correlation confidence predictor predictors dependent variables multivariate linear logistic dataset fitted hypothesis residuals p-value bayesian equation theorem matrix random',
    'cs':'algorithm algorithms neural computational computation software bug code network programming training trained compiler database debugging prediction runtime transformer transformers learning architecture benchmark feature gpu optimization syntax',
    'bio':'cell cells cellular dna rna gene genes protein proteins membrane genome tissue tissues organism organisms species enzyme genetic mutation chromosome molecular pathway transcription mice bacterial',
    'med':'clinical medicine diagnosis treatment treatment patients patient disease surgery drug tumor tumour cancer medical therapeutic therapy symptoms hospital blood organ lesion',
    'psych':'psychology psychiatry psychological psychiatric psychoanalysis psychoanalytic cognitive emotion mental behavior behaviour childhood infantile developmental anxiety emotional trauma defense memory behaviour',
    'physics':'force voltage charge frequency particles quantum particle velocity stress strain energy chemical compound reaction molecules atomic temperature magnetic electrical wavelength electron electromagnetic',
    'social':'linguistic language society economic economy market social political policy economics wages phonology grammar vowel pronunciation syllable philosophy philosophical',
}
CUES = {k:set(v.split()) for k,v in CUES.items()}
# Some entries have no topic labels. Use distinctive definition phrases only.
SIGNALS = {
    'psych':r'\b(?:psychotherap\w+|psychiatry|psychoanalysis|defen[cs]e mechanism|psychology|emotional pressure)\b',
    'cs':r'\b(?:trained on data|neural networks?|machine learning|computer program|piece of software|computer science)\b',
    'bio':r'\b(?:living organism|gene expression|genetic material|biological cell|molecular biology)\b',
    'stats':r'\b(?:dependent variable|statistical\w*|probability distribution|random variable|standard deviation)\b',
    'med':r'\b(?:disease|tumou?r|medical treatment)\b',
}
def tokens(t):
    return set(re.findall(r'[a-z]+(?:-[a-z]+)?',t.lower()))

def prioritize(entries, word, context, mode):
    if mode=='off' or not entries:
        return ''
    terms=tokens(context)-tokens(word)
    scores=Counter({k:len(terms & values) for k,values in CUES.items()})
    best=scores.most_common(1)[0]
    field=mode if mode!='auto' else (best[0] if best[1] else '')
    def score(s):
        desc=' '.join(b['text'] for b in s.get('blocks',[]) if b['kind']=='definition').lower()
        label=s.get('label','').lower()
        domains={k for k,names in LABELS.items() if label and label in names.split('|')}
        signals={k for k,pattern in SIGNALS.items() if re.search(pattern,desc)}
        matches=domains | signals
        if not matches or (not field and matches == {'social'}):
            return 0
        if field and field not in matches:
            return 0
        shared=len(terms & tokens(desc) - {'with','from','which','that','this','their','and','the','one','for','was','are','our','has','can','into','its','more','than','not','such','used','using'})
        return 10 + 4*bool(domains) + 2*bool(signals) + min(9, 3*shared)
    def rank(entry):
        senses=entry.get('senses',[])
        senses.sort(key=score,reverse=True)
        return score(senses[0]) if senses else 0
    entries.sort(key=rank, reverse=True)
    if not rank(entries[0]):
        return ''
    return MODES[field] if field else '学术优先'

