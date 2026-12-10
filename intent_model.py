"""Small TF-IDF intent model trained on demo auditor questions."""
import math
import re
from collections import Counter

EXAMPLES = {
    "response": ("response sla breaches", "late replies slow acknowledgement", "which first responses missed target"),
    "resolution": ("resolution sla breaches", "slow fixes missed resolution target", "which tickets took too long to resolve"),
    "sla": ("sla compliance and breaches", "missed service levels", "which deadlines were breached"),
    "pause": ("approved pause and stopped clock", "excluded waiting hours", "met sla after pause"),
    "backlog": ("ageing tickets and backlog", "old open incidents", "long running unresolved cases"),
    "quality": ("repeated work note issues", "recurring quality problems", "missing updates and audit findings"),
}
STOP = {"a", "an", "are", "for", "in", "is", "of", "the", "were", "what", "which", "and"}


def terms(text):
    return [word.rstrip("s") for word in re.findall(r"[a-z]+", text.casefold()) if word not in STOP]


def train():
    examples = [(label, Counter(terms(text))) for label, texts in EXAMPLES.items() for text in texts]
    frequency = Counter(word for _, counts in examples for word in counts)
    weights = {word: 1 + math.log((len(examples) + 1) / (count + 1))
               for word, count in frequency.items()}
    return [(label, vector(counts, weights)) for label, counts in examples], weights


def vector(counts, weights):
    values = {word: count * weights[word] for word, count in counts.items() if word in weights}
    norm = math.sqrt(sum(value * value for value in values.values())) or 1
    return {word: value / norm for word, value in values.items()}


VECTORS, WEIGHTS = train()


def query_topics(question):
    query = vector(Counter(terms(question)), WEIGHTS)
    scores = [(sum(query.get(word, 0) * value for word, value in example.items()), label)
              for label, example in VECTORS]
    best = max(score for score, _ in scores)
    return {label for score, label in scores if score >= max(0.33, best * 0.78)}
