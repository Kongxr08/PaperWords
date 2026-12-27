"""Conservative, local suggestions for English academic selections.

Never compose an expanded query out of words that aren't adjacent in the
source. These are hints, not definitions, and never trigger I/O beyond the
bundled dictionary. The caller decides whether Smart mode is enabled.
"""
import re
import struct
import zlib
from difflib import SequenceMatcher

import academic
import offline


_GLYPHS = str.maketrans({
    'ﬀ': 'ff', 'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬃ': 'ffi', 'ﬄ': 'ffl', 'ﬅ': 'st', 'ﬆ': 'st',
    '‐': '-', '‑': '-', '\u200b': '', '\ufeff': '',
})
_BREAK = re.compile(r'\b([a-zA-Z]+)-[ \t]*(?:\r\n?|\n)[ \t]*([a-zA-Z]+)')
_TOKEN = re.compile(r"(?<![\w'’])[a-zA-Z0-9]+(?:[-'’][a-zA-Z0-9]+)*(?![\w'’])", re.ASCII)
_LINK = {'of', 'in', 'to', 'for', 'and', 'the', 'on'}
_BREAK_WORDS = set("""
    a an it its they their we i our you your this that these those he she her his
    is are was were has had have can will would may could be been by at with from
    as or than but not so no all each which there here when how what why do does
    did where if such only any then very also used using use show shows results
    find found via based more often thus paper work propose proposed new
""".split())
_STOP = _LINK | _BREAK_WORDS

# Complement dictionary headwords with compounds often missing from general
# English dictionaries. These are recognition patterns, not translation data.
_TERMS = set("""ablation study|ablation studies|3d gaussian splatting|gaussian splatting|
3d reconstruction|neural radiance field|vision transformer|large language model|
multi-view stereo|neural rendering|random forest classifier|support vector machine|
retrieval-augmented generation|graph neural network|deep convolutional neural network|
mean squared error|root mean squared error|mean absolute error|gaussian process|
neural network|convolutional neural network|recurrent neural network|deep neural network|
machine learning|deep learning|transfer learning|supervised learning|unsupervised learning|
self-supervised learning|reinforcement learning|contrastive learning|few-shot learning|
zero-shot learning|natural language processing|computer vision|semantic segmentation|
feature extraction|image segmentation|object detection|point cloud|volume rendering|
attention mechanism|multi-head attention|self-attention mechanism|transformer architecture|
multi-head self-attention|cosine similarity|variational inference|kullback-leibler divergence|
learning rate|loss function|gradient descent|stochastic gradient descent|batch normalization|
word embedding|diffusion model|generative adversarial network|training set|test set|
linear regression|logistic regression|multiple linear regression|ordinary least squares|
nonlinear regression|non-linear regression|generalized linear model|covariance matrix|
random variable|mixed effects model|mixed-effects model|confidence interval|time series|
null hypothesis|statistical significance|standard deviation|effect size|sample size|
likelihood ratio|principal component analysis|tumor regression|tumour regression|
protein binding|gene expression|cell membrane|polymerase chain reaction|clinical trial|
glucose concentration|molecular dynamics|single-cell sequencing|gene regulatory network|
randomized controlled trial|quantum entanglement|magnetic resonance imaging|
finite element method|difference in differences|working memory|cognitive load
""".replace('\n', '').split('|'))
_KNOWN = {token for term in _TERMS for token in term.split()} - _STOP
_CUES = set.union(*academic.CUES.values()) | _KNOWN | set("""
    model models parameter parameters inference sampling pixel pixels
    embedding embeddings reconstruction rendering scene algorithm
    convolution optimization diffusion geometry dataset datasets trained
    training evaluation classification prediction accuracy precision covariance
    hypothesis acoustic uncertainty theorem regression biochemical signal ratio
    spectrum entropy integral equation vector gradient lattice
    laser chromatin polypeptide phase transition transitions beta decay classifier
    neural networks pretraining filtering
""".split())
# Being part of a term (e.g. 'time series') does not make 'good time'
# or 'waste of time' useful expansion candidates.
_CUES.difference_update("""
    time set deep large size study studies test input output standard value
    rate loss effect point cloud effects feature language society policy market
    energy reaction blood attention common image random error sample frequency
    economic social memory working load trial architecture function clinical
""".split())
_LABELS = {s for names in academic.LABELS.values() for s in names.split('|')}
_SPECIAL = re.compile(
    r'^(?:electro|neuro|photom|photogramm|photoc|immuno|chromato|thermo|microbio|opto|spatio|eigen|'
    r'heterosced|multimodal|hyperparam|convolut|backpropaga|transformer|'
    r'self-supervised|self-attention|cross-attention|zero-shot|few-shot|low-rank|'
    r'gaussian|splatting|isotrop|anisotrop)|'
    r'(?:omics|ometry|ometric|scopy|spectrometry|kinase|polymerase|genesis|'
    r'variance|dimensional|embeddings?|regulari[sz]er)$'
)
_ABBREVIATIONS = set('NeRF NeRFs 3DGS LoRA ResNet ViT LLM LLMs GAN CNN RNN GNN SVM BERT'.split())
_AMBIGUOUS = set("""
    regression attention transformer inference encoder decoder representation embedding
    network activation feature loss bias variance kernel prior gradient latent mask
    token normalization regularization projection distribution recall precision
    significance power field alignment resolution strain expression domain
    ablation diffusion rendering reconstruction density sampling residual dropout
    splatting convergence entropy conditioning prompt
""".split())


def _records(key):
    try:
        return offline.records(key)
    except (OSError, ValueError, zlib.error, struct.error):
        return ()


def normalize(text):
    """Undo common PDF artifacts without folding symbols or deleting real hyphens."""
    def repair(match):
        left, right = match.groups()
        joined, hyphenated = left + right, left + '-' + right
        if _records(joined.lower()) and not _records(hyphenated.lower()):
            return joined
        return hyphenated

    text = (text or '').translate(_GLYPHS)
    text = re.sub(r'\u00ad[ \t]*(?:(?:\r\n?|\n)[ \t]*)?', '', text)
    return ' '.join(_BREAK.sub(repair, text).split())


def _acronym(token):
    # Include mixed-case technology names like NeRF, ViT and ResNet50.
    if token in _ABBREVIATIONS:
        return True
    return (2 <= len(token) <= 18 and token.lower() not in _STOP
            and sum(c.isupper() for c in token) >= 2
            and not re.fullmatch(r'[IVXLCDM]+', token)
            and (not token.isupper() or not _records(token.lower())
                 or any(row[1] == token for row in _records(token.lower()))))


def _special(key):
    return len(key) >= 7 and _SPECIAL.search(key) is not None


def _known(key):
    return key in _TERMS or (key.endswith('s') and key[:-1] in _TERMS)


def _score(tokens):
    """Rank exact academic matches, leaving everyday idioms alone."""
    key = ' '.join(tokens).lower()
    if len(key) > 100:
        return 0
    if _known(key):
        return 70 + 2 * len(tokens) + 1
    words = key.split()
    if len(tokens) == 1:
        if _acronym(tokens[0]):
            return 14
        if _special(key):
            return 12
        return 0
    if words[0] in _STOP or words[-1] in _STOP:
        return 0
    evidence = any(w in _CUES or _special(w) or _acronym(t) for w, t in zip(words, tokens))
    rows = _records(key)
    if not rows and '-' in key:
        rows = _records(key.replace('-', ' ')) or _records(key.replace('-', ''))
    for row in rows:
        if row[2] not in ('noun', 'proper noun', 'adjective'):
            continue
        if evidence or any(len(s) > 3 and s[3] in _LABELS for s in row[4]):
            return 70 + 2 * len(tokens)
    return 0


def _best(text, selected=''):
    text = normalize(text[:1500])
    if selected:
        matches = list(re.finditer(r'(?<!\w)' + re.escape(selected) + r'(?!\w)',
                                   text, re.I | re.ASCII))
        # Without an offset we cannot tell which instance was selected.
        if len(matches) != 1:
            return ''
        left, right = matches[0].span()
    best, choice = 0, ''
    # Gaps other than plain spaces, including punctuation, delimit phrases.
    tokens = list(_TOKEN.finditer(text))
    for i, start in enumerate(tokens):
        if selected and start.start() > left:
            break
        if start.group().lower() in _STOP:
            continue
        words = []
        for j in range(i, min(i + 6, len(tokens))):
            token = tokens[j]
            if j > i and text[tokens[j-1].end():token.start()] != ' ':
                break
            value = token.group()
            if value.lower() in _BREAK_WORDS:
                break
            words.append(value)
            if selected and (token.end() < right or token.end() - start.start() <= len(selected)):
                continue
            score = _score(words)
            if score > best:
                best, choice = score, ' '.join(words)
    return choice


def detect(word, context=''):
    """Suggest a longer phrase containing the selection in this sentence."""
    if not word or not context or len(word) > 100:
        return ''
    word = normalize(word).strip('.,;:!?“”"()[]{}')
    if not word or word.lower() in _STOP:
        return ''
    return _best(context, word)


def from_sentence(text):
    """Choose the strongest supported term when a whole sentence was selected."""
    return _best(text or '')


def needs_help(word, context, result):
    """Advisory only: ordinary words, likely typos and lookup failures stay local."""
    if not result or not word or len(word) > 100:
        return False
    word = normalize(word).strip('.,;:!?“”"()[]{}')
    tokens = word.split()
    if not 1 <= len(tokens) <= 6 or any(not _TOKEN.fullmatch(t) for t in tokens):
        return False
    key = word.lower()
    if key in _STOP or not re.search(r'[a-z]', key):
        return False
    context = normalize((context or '')[:1500])
    cues = (academic.tokens(context) - academic.tokens(word)) & _CUES
    acronym = any(_acronym(t) for t in tokens)
    entries = result.get('entries') or []
    if entries:
        if not context or not re.search(r'(?<!\w)' + re.escape(key) + r'(?!\w)', context.lower()):
            return False
        # Multiple sources often repeat the same sense. Require both a
        # technical context and a term known to be ambiguous across fields.
        return bool(cues and (key in _AMBIGUOUS or word in _ABBREVIATIONS or
                              (acronym and sum(len(e.get('senses', [])) for e in entries) > 1)))
    if _known(key) or word in _ABBREVIATIONS:
        return True
    words = key.split()
    if any(w in _STOP for w in words):
        return False
    if any(key != alt.lower() and SequenceMatcher(None, key, alt.lower()).ratio() >= .85
           for alt in (result.get('suggestions') or [])[:6]):
        return False
    if acronym:
        return True
    if len(tokens) == 1:
        return _special(key)
    return (any(w in _CUES or _special(w) for w in words)
            and all(w in _CUES or _special(w) or _records(w) for w in words))
