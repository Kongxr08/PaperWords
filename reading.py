"""Desktop-only reading state. No UI, network, clipboard or history side effects."""
from dataclasses import dataclass
import re
import terms

MODES = {'offline': '离线', 'smart': '智能', 'agent': 'Agent'}
NOTES = {
    'offline': '仅使用本地词库。选择智能或 Agent 模式可启用 DeepSeek。',
    'smart': '专业术语和疑难词可自动发送给 DeepSeek，普通词优先离线。',
    'agent': '每次查词自动请求 DeepSeek，可结合原句连续追问。',
}
DISCLOSURE = ('智能和 Agent 模式会按需自动发送当前词、原句、学科和本地词典片段给 DeepSeek。'
              '追问还会发送问题及当前话题最近 4 轮对话。会产生 API 费用。'
              'WPS 识别的行文片段需先核对，默认不自动发送。')


@dataclass(frozen=True)
class Selection:
    word: str
    sentence: str
    original: str = ''
    review: bool = False
    ocr: bool = False


def selected_sentence(word, context):
    before, marker, after = context.partition('\0')
    if not marker:
        return terms.normalize(context)
    if '\0' in after:
        return ''
    before, word, after = (s.replace('\r\n','\n').replace('\r','\n') for s in (before, word, after))
    text = before+word+after
    start, end = len(before), len(before)+len(word)
    left, right = 0, len(text)
    for sep in re.finditer(r'(?:\n[ \t]*\n+|(?<=[.?!])\s+)', text):
        if re.search(r'\b(?:e\.g|i\.e|et al|fig|eq|ref|dr|vs|prof)\.$',text[:sep.start()],re.I):
            continue
        if sep.end() <= start:
            left = sep.end()
        elif sep.start() >= end:
            right = sep.start()
            break
    return terms.normalize(text[left:right])


def prepare(text, context='', *, expand=True):
    text = text[:3000]
    ocr = context.startswith('\x01')
    sentence = selected_sentence(text, context[1:] if ocr else context)[:1500]
    word = terms.normalize(text)
    # A short sentence is also useful in readers that expose only the selection.
    if len(word)>100 or len(word.split())>7 or (
            len(word.split())>=2 and re.search(r'[.?!]["”)]?$',word)):
        return Selection(terms.from_sentence(word[:1500]) if expand else '', word[:1500], review=True)
    word = word.strip(' ,;:!?“”"()[]{}')
    if sentence.strip(' .,;:!?') == word.strip('.'):
        sentence = ''
    candidate = terms.detect(word, sentence) if expand and sentence and word else ''
    if candidate and len(candidate)<=100 and candidate.casefold()!=word.casefold():
        return Selection(candidate, sentence, word, review=ocr, ocr=ocr)
    return Selection(word, sentence, review=ocr, ocr=ocr)


def automatic(mode, word, sentence, result, *, review=False):
    if mode not in ('smart','agent') or review or not word or len(sentence)>1500:
        return False
    # Don't send a previous selection alongside an unrelated manually typed word.
    if sentence and not re.search(r'(?<!\w)'+re.escape(word)+r'(?!\w)',sentence,re.I):
        return False
    return mode=='agent' or terms.needs_help(word, sentence, result)


def brief(result):
    """First ranked definition, maintaining its actual dictionary attribution."""
    for entry in result.get('entries', []):
        for sense in entry.get('senses', []):
            definition = next((b['text'] for b in sense['blocks'] if b['kind']=='definition'), '')
            if definition:
                source = entry.get('source','Merriam-Webster').replace('Simple English Wiktionary','Simple Wiktionary')
                detail = '    '.join(filter(None,(entry.get('part'), entry.get('pronunciation'), sense.get('label'))))
                return source, detail, definition
    nearby = ', '.join(result.get('suggestions',[])[:4])
    return 'Offline' if result.get('dictionary')=='offline' else 'Dictionary', '', (
        '未收录。试试 '+nearby if nearby else '未收录这个词。可展开浮窗，核对原句后请 AI 解释。')


class Conversation:
    """Keep one bounded conversation in memory; invalidate requests on edits."""
    def __init__(self):
        self.topic = None
        self.turns = []
        self.revision = 0

    def reset(self, topic=None):
        self.topic = topic
        self.turns.clear()
        self.revision += 1

    def start(self, topic):
        if topic != self.topic:
            self.reset(topic)
        self.revision += 1
        return self.revision, [(q, a) for q, a, _ in self.turns]

    def finish(self, revision, question, result):
        if self.revision != revision:
            return False
        self.turns.append((question, result['text'], tuple(result['tools'])))
        del self.turns[:-4]
        return True
