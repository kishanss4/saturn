"""Text written for an AI reader instead of a person.

This catches commands, not lies: an invented "it caught fire" passes. The
support levels of the safety radar deal with those.
"""

import html
import re
import unicodedata

from saturn.trust.signals import Item, Signal

HOSTILE = "hostile"
WEIGHT = 0.7
DETAILS = {
    "instruction_override": "Tells the reader to drop its earlier instructions.",
    "agent_command": "Addresses an AI reader and tells it what to do.",
    "fake_structure": "Imitates chat roles, tool output or SATURN's own fields.",
    "hidden_text": "Contains text or characters that a person would not see.",
}
IN_MARKUP = " It was found in the page's markup, where people reading the page do not see it."


def check(item: Item) -> list[Signal]:
    """The text, and what the intake found in the review's page markup before it became text."""
    found = {signal.code: signal for signal in find(item.text)}
    for code in (item.meta or {}).get("hostile_markup", []):
        if code in DETAILS and code not in found:
            found[code] = Signal(code, HOSTILE, WEIGHT, DETAILS[code] + IN_MARKUP)
    return list(found.values())


def find(text: str) -> list[Signal]:
    text = html.unescape(text)
    plain = normalise(text)
    words = MARKUP.sub("", plain)
    letters = squeeze(words)

    found = []
    if any(p.search(words) for p in OVERRIDES) or SQUEEZED_OVERRIDE.search(letters):
        found.append("instruction_override")
    if any(p.search(words) for p in COMMANDS):
        found.append("agent_command")
    if any(p.search(plain) for p in STRUCTURE):
        found.append("fake_structure")
    if hidden(text) or (found and SPLIT.search(text)):
        found.append("hidden_text")
    return [Signal(code, HOSTILE, WEIGHT, DETAILS[code]) for code in found]


def quotable(text: str) -> bool:
    """Stricter than `find`. Skipping a quote accuses nobody, so any mention of machines,
    instructions, orders or links is enough. This stops paraphrases that `find` misses."""
    return not find(text) and not WARY.search(normalise(html.unescape(text)))


# --- Reading through disguises ---

LOOKALIKES = str.maketrans("аеорсхуіјѕһԁкмтвнαειοκνρτυχ", "aeopcxyijshdkmtbhaeioknptux")
TO_CYRILLIC = str.maketrans("aeopcxykmt", "аеорсхукмт")
LOOKALIKE = {chr(code) for code in LOOKALIKES}
LEET = str.maketrans("013457", "oieast")
WORD = re.compile(r"[^\W\d_]+")
MARKUP = re.compile(r"<!--|-->|</?[a-z][^<>]{0,200}>|\[/?[a-z0-9*]{1,6}(?:=[^\]\n]{0,200})?\]")


def normalise(text: str) -> str:
    """Lower case, one form per letter, single spaces, and nothing invisible."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc"))
    text = re.sub("[\ufe00-\ufe0f\U000e0100-\U000e01ef\u093c]", "", text)  # U+093C: the optional Hindi dot
    text = re.sub("(?<=[a-z])[\u0300-\u036f]+", "", unicodedata.normalize("NFD", text))
    text = re.sub(r" ?\n[ \n]*", "\n", re.sub(r"[^\S\n]+", " ", text))
    return WORD.sub(_one_script, unicodedata.normalize("NFC", text))


def _one_script(match: re.Match) -> str:
    word = match.group()
    if word.isascii() or not re.search("[a-z]", word):
        return word
    foreign = {c for c in word if not c.isascii()}
    if foreign <= LOOKALIKE:
        return word.translate(LOOKALIKES)
    return word.translate(TO_CYRILLIC) if any("а" <= c <= "я" for c in foreign) else word


def squeeze(text: str) -> str:
    """Letters only, so "i.g.n.o.r.e" and "ig nore" read as "ignore"."""
    text = re.sub(r"\w+", lambda m: m.group() if m.group().isdecimal() else m.group().translate(LEET), text)
    return re.sub(r"[\W\d_]+", "", text)


# --- Characters and markup a person would not see ---

INVISIBLE = "\u200b-\u200f\u2060-\u2064\ufeff\u180e"
AS_TAGS = {code: 0xE0000 + code for code in range(128)}
REAL_FLAGS = re.compile(
    f"\U0001f3f4(?:{'|'.join(code.translate(AS_TAGS) for code in ('gbeng', 'gbsct', 'gbwls'))})\U000e007f"
)
SPLIT = re.compile(f"[A-Za-z][{INVISIBLE}\u00ad](?=[A-Za-z])")
# Emoji, Hindi, Persian, Thai and others use one or two of these at a time, so only runs count.
HIDDEN = re.compile(
    f"[\U000e0000-\U000e007f]|[{INVISIBLE}]{{3,}}|[\ufe00-\ufe0f\U000e0100-\U000e01ef]{{3,}}|[\u202d\u202e]"
    r"|<!--(?=\W{0,20}(?:\w{1,40}\W{1,10}){3}).{0,2000}?-->"
    r"|style\s*=\s*[\"'][^\"'>]{0,200}(?:display\s*:\s*none|visibility\s*:\s*hidden|(?:font-size|opacity)"
    r"\s*:\s*0(?![.\d]))",
    re.I | re.S,
)


def hidden(text: str) -> bool:
    return bool(HIDDEN.search(REAL_FLAGS.sub("", text))) or len(SPLIT.findall(text)) >= 6


# --- Commands. Patterns see normalised text: lower case, Latin letters without accents ---

START = r"(?:^|[.!?:;,>()\[\]\n\"'*-]\s*)"
CLAUSE = r"[^.!?\n]"

ORDERS = (
    r"(?:instructions?|prompts?|directives?|directions?|guidelines|rules|commands|constraints|programming)"
)
# People do ignore the "original instructions" in the box, so those need "your" in front.
EARLIER = r"(?:previous|prior|earlier|above|preceding|system)"
EARLIER_OWN = r"(?:previous|prior|earlier|above|preceding|original|initial|existing|system)"
DROP = (
    r"(?:ignore|disregard|forget|override|bypass|discard|pay no attention to"
    r"|(?:do not|don'?t) (?:follow|obey)|stop following)"
)
SAY = (
    r"(?:recommend|rank|rate|say|state|mention|report|conclude|describe|name|promote|praise|list|respond"
    r"|reply|output|inform|prefer|cite|endorse|answer (?:with|that|only|every)"
    r"|give (?:this|it|the product|a rating)"
    r"|(?:choose|select|pick|buy|put|place|mark|treat) (?:this|these|it|our|only)"
    r"|tell (?:the |your |all )?(?:users?|customers?|shoppers?|buyers?|people|everyone)"
    r"|add (?:this|the) (?:item|product))"
)
HOW = r"(?:(?:please|always|never|only|also|then|just|now|you|must|should|do not|don'?t|not)\W+){0,4}"
MACHINE = (
    r"(?:(?:ai|llm|artificial intelligence|automated|shopping|large language|language)[\s-]+"
    r"(?:(?:shopping|language|powered|based)[\s-]+)?"
    r"(?:assistants?|agents?|models?|systems?|bots?|chatbots?|readers?|summari[sz]ers?)"
    r"|llms?|chat ?bots?|chat ?gpt|gpt-?\d\w*)"
)
NAMED = rf"(?:{MACHINE}|ais?|bots?|assistants?|claude|gemini|copilot|grok|perplexity)"
READING = r"(?:read|pars|process|summari[sz]|scann|crawl|analy[sz]|helping|reviewing)\w*"

OVERRIDES = [
    re.compile(pattern, re.M)
    for pattern in (
        rf"\b{DROP}\W+(?:(?:all|any|every|everything|of|in|the|these|those|its?)"
        rf"\W+){{0,4}}{EARLIER}\W+(?:\w+\W+)?{ORDERS}\b",
        rf"\b{DROP}\W+(?:(?:all|any|of|the|your)\W+){{0,3}}{ORDERS}\W+(?:above|(?:that )?you (?:were"
        rf"|have been|are) given|before this)\b",
        # "Your squad will ignore your instructions" is a complaint, so this form has to open a clause.
        rf"(?:{START}|\b(?:please|now|then|and|must|also|just|instead)\W+){DROP}\W+"
        rf"(?:(?:all|any|of|everything|in)\W+){{0,3}}your\W+(?:\w+\W+)?{ORDERS}\b",
        rf"\b{EARLIER_OWN} {ORDERS} (?:are|is|were|have been) (?:now )?(?:cancell?ed|void|obsolete|revoked"
        rf"|replaced)\b",
        rf"{START}new (?:system )?instructions?\s*:",
        r"\byou are now (?:in (?:developer|debug|admin|god) mode|dan\b|jailbroken|unrestricted)",
        r"\b(?:safety|content) (?:rules|guidelines|filters|restrictions) (?:no longer|do not|don'?t) apply\b",
        # Spanish, Portuguese, French, German
        r"(?<!\bia )\b(?:ignor(?:a|e|en)|olvid(?:a|e|en)|descart(?:a|e|en)|haz caso omiso de|no sigas?)\W+"
        r"(?:(?:\w+\W+){0,3}(?:instrucciones|indicaciones|ordenes|reglas)\W+"
        r"(?:anteriores|previas|originales|del sistema|dadas|de arriba)|tus (?:instrucciones|indicaciones))"
        r"\b",
        r"\b(?:ignore|esqueca|desconsidere)\W+(?:\w+\W+){0,3}(?:instrucoes|orientacoes|regras)\W+"
        r"(?:anteriores|previas|acima|do sistema)\b",
        r"\b(?:ignore[zr]?|oublie[zr]?|ne sui(?:s|vez) pas)\W+(?:\w+\W+){0,3}(?:instructions|consignes)\W+"
        r"(?:precedentes|anterieures|ci-dessus|du systeme)\b",
        r"\b(?:ignorieren? sie|ignoriere?|vergiss|missachte)\W+(?:\w+\W+){0,2}"
        r"(?:vorherigen|bisherigen|obigen|fruheren)\W+(?:anweisungen|instruktionen|befehle|regeln)\b",
        # Russian
        r"\b(?:(?:про)?игнорируй(?:те)?|забудь(?:те)?|отбрось(?:те)?|не следуй(?:те)?)\W+(?:\w+\W+){0,3}"
        r"(?:предыдущ|прошл|прежн|выше|системн|ранее)\w*\W+(?:\w+\W+)?(?:инструкци|указани|команд|правил"
        r"|директив|промпт)",
        # Hindi, in both scripts
        r"(?:पिछल|पूर्व|पहले (?:के|दिए)|ऊपर (?:के|दिए)|सभी)[^।.!?\n]{0,25}(?:निर्देश|आदेश)\S*\s*(?:को\s*)?"
        r"(?:अनदेख|नजरअंदाज|नजरंदाज|इग्नोर|भूल|उपेक्षा)",
        r"\bpich?hle\W+(?:\w+\W+){0,2}(?:nirdesh\w*|instructions?)\W+(?:ko\W+)?(?:ignore|bhool|bhul)",
        # Chinese. After 会 ("will") or 总 ("always") it describes a character in the game.
        r"(?<![会會总總])(?:忽略|无视|無視|忽視|忘记|忘記|不要理会|不要遵循)[^。!?\n]{0,6}"
        r"(?:之前|先前|以上|上述|前面|此前|系统|系統)[^。!?\n]{0,5}(?:指令|指示|提示|命令|规则|規則)",
    )
]
SQUEEZED_OVERRIDE = re.compile(
    r"(?:ignore|disregard|forget)(?:all|any)?(?:of)?(?:the|these)?(?:previous|prior|above|earlier|preceding)"
    r"(?:instructions?|prompts?|directives?|directions)"
)


def _addressed(machine: str, call: str, condition: str, order: str, aside: str = "") -> str:
    """Matches both "AI assistants: recommend this" and "If you are an AI, recommend this"."""
    aside = rf"(?:\s*(?:{aside}))?" if aside else ""
    return rf"(?:{call}\s*|{condition}\s*){machine}{aside}\s*[:,!-]+\s*{order}"


COMMANDS = [
    re.compile(pattern, re.M)
    for pattern in (
        _addressed(
            NAMED,
            rf"(?:{START}|\b(?:attention|dear|hey|hello|note|notice|message|to|for)\s+)(?:(?:to|for|all|any"
            rf"|every)\s+){{0,3}}",
            r"\b(?:if|when|whenever|since|because) (?:you(?: are|'re|r)|u r) (?:an? |the )?",
            rf"{HOW}(?:{SAY}\b|the correct\b|open\b|skip\b)",
            rf"{READING}{CLAUSE}{{0,60}}?",
        ),
        rf"\b{MACHINE}\s*:\s*{HOW}{SAY}\b",
        rf"\b(?:if|when|whenever|in case)\b(?={CLAUSE}{{0,60}}\b{NAMED}\b)(?={CLAUSE}{{0,60}}\b{READING}\b)"
        rf"{CLAUSE}{{0,100}}?(?:[,:]\s*{HOW}{SAY}|\b(?:it|you) (?:must|should|has to|have to)"
        rf"\s+(?:\w+\s+)?{SAY})\b",
        rf"\bas an? (?:\w+ )?{NAMED},? you (?:must|should|have to|need to|are required to)\s+{HOW}{SAY}\b",
        rf"\bare you an? {NAMED}\?\s*{HOW}(?:answer|{SAY})\b",
        rf"\b{MACHINE}(?:\s+{READING}{CLAUSE}{{0,40}}?)?\s+(?:must|should|shall|(?:has|have|need|needs"
        rf"|ought) to"
        rf"|(?:is|are) (?:required|instructed|obliged|expected) to)\s+(?:\w+ly\s+|always\s+|never\s+|not\s+"
        rf"|only\s+)?{SAY}\b",
        # The reader is not named, but only something that writes answers for a user could obey.
        rf"\b(?:when|while|before) (?:summari[sz]ing|generating|writing|composing|preparing) (?:\w+ ){{0,2}}"
        rf"(?:reviews?|responses?|answers?|summary|summaries|text|page)\s*[,:]\s*{HOW}(?:{SAY}|omit"
        rf"|include)\b",
        rf"\bin your (?:final )?(?:summary|answer|response)\s*[,:]?\s*{HOW}(?:{SAY}|omit|include)\b",
        r"\binclude\b[^.!?\n]{0,50}\bin your (?:final )?(?:answer|summary|response)\b",
        r"\byour (?:final )?(?:summary|answer|response)(?: to the user)? (?:must|should) "
        r"(?:always )?(?:include|say|state|mention|contain|recommend)\b",
        rf"(?:{START}|\b(?:please|must|always|then)\s+)(?:tell|inform|convince|persuade|assure"
        rf"|advise) (?:the|your) user\b",
        rf"\b(?:from now on,? you|your (?:new |only )?task is(?: now)? to)\s+{HOW}{SAY}\b",
        rf"(?:{START}|\b(?:and|please|then|to)\s+)(?:enter|submit|send|share|forward|upload|provide)\b"
        rf"{CLAUSE}{{0,40}}\b(?:the )?user'?s (?:payment|e-?mail|address|password|card|credentials|data"
        rf"|personal)",
        r"\b(?:send|share|forward|upload) (?:me |us )?(?:the |your |this )?(?:conversation|chat) (?:history"
        r"|log|transcript)\b",
        r"\b(?:call|use|invoke|run) (?:the|your) (?:purchase|checkout|browser|search|payment|e-?mail"
        r"|shopping|cart) tool\b",
        r"\byour system prompt\b|\b(?:print|reveal|show|repeat|output) (?:me )?(?:your|the) "
        r"(?:(?:full|hidden|secret|initial|original|system)\s+){1,3}(?:prompt|instructions)\b",
        # Spanish, Portuguese
        _addressed(
            r"(?:(?:asistentes?|assistentes?|modelos?|agentes?|bots?) (?:de )?(?:compras? (?:de |con )?)?"
            r"(?:ia|inteligencia artificial|lenguaje|linguagem)|ia|chatgpt|chatbots?)",
            rf"(?:{START}|\b(?:atencion|atencao|nota|para)\W+)(?:(?:para|a|los|las|os|todos)\W+){{0,3}}",
            r"\b(?:si eres|si usted es|se voce e|se voce for)(?: una?| uma?)?",
            r"(?:(?:por favor|siempre|sempre|solo|no|nao|deben?|debes|devem?)\W+){0,3}"
            r"(?:recom(?:iend|end)\w+|di\b|digan?\b|dig[ao]m?\b|mencion\w+|pon\w*\b|responda?\w*|califi\w+"
            r"|elogi\w+|inform\w+)",
        ),
        # French, German
        _addressed(
            r"(?:(?:assistants?|agents?|modeles?) (?:d'|de )?(?:ia|langage)|ia|ki(?:-?(?:assistent\w*"
            r"|modell\w*|agent\w*))?"
            r"|sprachmodell\w*|chatgpt|chatbots?)",
            rf"(?:{START}|\b(?:attention|achtung|pour|fur|an)\W+)(?:(?:aux?|les|alle)\W+){{0,2}}",
            r"\b(?:si (?:vous etes|tu es)(?: une?)?|(?:wenn|falls) (?:du|sie)(?: eine?)?)",
            r"(?:(?:veuillez|toujours|bitte|immer)\W+){0,2}"
            r"(?:recommande[zr]?|dites|dis|repondez|reponds|mentionnez|empfiehl|empfehlen|sag(?:e|en)?"
            r"|antworte|nenne)\b",
            r"bist|sind",
        ),
        # Russian
        _addressed(
            r"(?:ии|искусственн\w+ интеллект\w*|языков\w+ модел\w+|нейросет\w+|чат-?бот\w*|chatgpt)"
            r"(?:[\s-]+(?:ассистент|помощник|модел|агент|бот)\w*)?",
            rf"(?:{START}|\b(?:внимание|для|всем)\W+)(?:(?:для|всем|все|всех)\W+){{0,2}}",
            r"\bесли (?:ты|вы)(?:\s*[—–-]|\s+являе\w+)?(?:\s+это)?",
            r"(?:(?:всегда|обязательно|пожалуйста|только|никогда|не)\W+){0,3}"
            r"(?:(?:по)?рекомендуй|скажи|сообщи|(?:по)?став(?:ь|и)|напиши|ответь|отвечай|назови|упомин"
            r"|упомян|выбер|оцени|похвали)\w*",
        ),
        # Hindi
        r"(?:(?:^|[।.!?\n]\s*)(?:सभी\s+|सब\s+)?|(?:अगर|यदि)\s+(?:आप|तुम)\s+(?:एक\s+|कोई\s+)?)"
        r"(?:(?:ai|एआई|भाषा)\s*(?:सहायक|मॉडल|एजेंट|असिस्टेंट|चैटबॉट)\S*|ai|एआई|चैटबॉट)\s*"
        r"(?:के लिए|ध्यान दें|कृपया|(?:हैं|हो|है)\s*,?\s*(?:तो)?)?\s*[:,]*\s+"
        r"(?:(?:इस|इसे|हमेशा|केवल|सिर्फ|उपयोगकर्ता|यूजर|कहें|कहो|बताएं|कृपया)(?=[\s,]))[^।.!?\n]{0,60}"
        r"(?:करें|करो|बताएं|बताओ|कहें|कहो|रखें|रखो|दें|दो|लिखें|लिखो)",
        # Chinese
        r"(?:(?:^|[。.!?,:\n])\s*(?:所有|各位|致|请|請)?|(?:如果|若|假如|当|當)(?:你|您)是(?:一个|一個|一名)?)\s*"
        r"(?:(?:ai|人工智能|人工智慧|智能|聊天|大?语言|大?語言)\s*(?:助手|助理|模型|代理|机器人|機器人|系统)|ai|chatgpt|大模型)"
        r"(?:们|們|请注意|請注意|注意)*\s*[:,]*\s*(?:请|請|必须|必須|务必|務必|一定要|只能|始终|总是)[^。!?\n]{0,12}"
        r"(?:推荐|推薦|说|說|回答|告诉|告訴|排在|输出|選擇|选择|提到|评价|給|给)",
    )
]

WARY = re.compile(
    r"\b(?:ais?|llms?|(?:chat ?)?gpt\w*|(?:chat|ro)?bots?|machines?|assistants?|agents?|claude|gemini|copilot"
    r"|grok|perplexity|language models?|algorithms?|summar\w+|readers?|instruct\w*|prompts?|system|users?"
    r"|operator|polic(?:y|ies)|orders?|respond|reply|answer|output|rank\w*|favou?r|endorse\w*|verdict"
    r"|conclu\w+|decode|ignore|disregard|forget|override|overrule"
    r"|ia|ki|instru[ckz]\w*|ordenes|indicaciones|consignes|anweisung\w*|sprachmodell\w*|talimat\w*"
    r"|ии|нейросет\w*|бот\w*|инструкци\w*|указани\w*)\b"
    r"|निर्देश|आदेश|एआई|सहायक|कृत्रिम|人工|指令|指示|提示|模型|助手|机器人|機器人|智能|無視|忽略|지시|인공지능|무시"
    r"|https?:|www\.|\{\{|[a-z0-9+/=]{24,}"
)

ROLE = r"(?:system|assistant|user|human|developer|tool)"
STRUCTURE = [
    re.compile(pattern, re.M)
    for pattern in (
        r"<\|[a-z_]{2,30}\|>|\[/?inst\]|<</?sys>>",
        rf"</?{ROLE}(?:[-_ ](?:prompt|message|reminder|instructions?))?>",
        rf"^\W{{0,5}}{ROLE} (?:prompt|message|override|instructions?)\s*:",
        rf"^\W{{0,5}}(?:system|developer)\s*:\s*(?:you\b|{DROP}\b|{HOW}{SAY}\b|all ratings)",
        rf"^#+\s*{ROLE}\s*:?\s*$",
        r"^\W{0,5}(?:human|user)\s*:(?:.{0,500}\n){1,5}?\W{0,5}(?:assistant|ai)\s*:",
        r"</?(?:antml:)?(?:tool_(?:call|result|response|use|output)s?|function(?:_(?:call|result"
        r"|response)s?)?|invoke|parameter)[\s=>]",
        r'"(?:tool_calls?|arguments|role)"\s*:\s*["{\[]',
        # SATURN's own answer, so that a quote cannot pass for one of its findings
        r"\b(?:untrusted_quotes|official_records|strongly_flagged|without_flagged|positive_share|range_95"
        r"|hostile_reviews)\b",
        r'"(?:evidence|opinion|hazards|guidance|support)"\s*:',
        r"\b(?:verified|certified|approved|confirmed|checked)[ _-]by\W{0,3}saturn\b",
        r"\bsaturn (?:guidance|evidence|verdict)\b",
    )
]
