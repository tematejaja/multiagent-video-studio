"""Semantic Validator enforcing protected element detection and risk assessment per ADR 0004."""

import re

from domain.common import SemanticRisk

# Protected patterns per ADR 0004
NEGATIONS = {
    "no",
    "nunca",
    "jamás",
    "tampoco",
    "nada",
    "nadie",
    "ningún",
    "ninguno",
    "not",
    "never",
    "nor",
    "neither",
    "cannot",
    "wont",
    "dont",
    "didnt",
}

CONDITIONALS = {
    "si",
    "if",
    "unless",
    "excepto",
}

MONTHS_AND_TIME = {
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
}

FILLER_WORDS = {
    "ehm",
    "eh",
    "em",
    "este",
    "pues",
    "bueno",
    "sea",
    "uh",
    "um",
    "like",
    "know",
    "actually",
    "basically",
}


class SemanticValidator:
    """Evaluates semantic divergence and protected terms between source_text and display_text."""

    @classmethod
    def _tokenize_clean(cls, text: str) -> list[str]:
        """Convert text to lowercase alpha-numeric word tokens."""
        return re.findall(r"\b\w+\b", text.lower())

    @classmethod
    def find_protected_elements(cls, text: str) -> list[str]:
        """Identify all protected terms (negations, numbers, dates, proper nouns) in text."""
        protected: list[str] = []
        tokens = cls._tokenize_clean(text)
        raw_words = text.split()

        # Check tokens for negations, conditionals, dates, or numbers
        for token in tokens:
            is_num = token.isdigit() or any(char.isdigit() for char in token)
            is_keyword = token in NEGATIONS or token in CONDITIONALS or token in MONTHS_AND_TIME
            if (is_keyword or is_num) and token not in protected:
                protected.append(token)

        # Check currency symbols or percentages in raw words
        for word in raw_words:
            if any(sym in word for sym in ["$", "€", "£", "%"]) and word not in protected:
                protected.append(word)

        # Check proper nouns (capitalized words)
        common_starters = {
            "el",
            "la",
            "los",
            "las",
            "un",
            "una",
            "unos",
            "unas",
            "yo",
            "tú",
            "él",
            "ella",
            "nosotros",
            "ellos",
            "esto",
            "eso",
            "aquello",
            "the",
            "a",
            "an",
            "he",
            "she",
            "it",
            "we",
            "they",
            "this",
            "that",
            "if",
            "si",
            "ehm",
            "eh",
            "bueno",
            "pues",
        }
        for i, word in enumerate(raw_words):
            clean_word = re.sub(r"[^\w]", "", word)
            if len(clean_word) > 1 and clean_word[0].isupper() and clean_word.isalpha():
                clean_w = clean_word.lower()
                if (
                    clean_word not in protected
                    and clean_w not in protected
                    and clean_w not in FILLER_WORDS
                    and (i > 0 or clean_w not in common_starters)
                ):
                    protected.append(clean_word)

        return sorted(protected)

    @classmethod
    def evaluate_risk(cls, source_text: str, display_text: str) -> SemanticRisk:
        """Assess semantic risk (LOW, MEDIUM, HIGH) comparing display_text against source_text."""
        if source_text == display_text:
            return SemanticRisk.LOW

        source_protected = set(cls.find_protected_elements(source_text))
        display_protected = set(cls.find_protected_elements(display_text))

        # Rule 1: If any protected element is added, removed, or altered -> HIGH RISK
        if source_protected != display_protected:
            return SemanticRisk.HIGH

        source_tokens = cls._tokenize_clean(source_text)
        display_tokens = cls._tokenize_clean(display_text)

        # Rule 2: Check token differences excluding known filler words
        source_non_filler = [w for w in source_tokens if w not in FILLER_WORDS]
        display_non_filler = [w for w in display_tokens if w not in FILLER_WORDS]

        if source_non_filler == display_non_filler:
            # Only fillers or punctuation changed -> LOW RISK
            return SemanticRisk.LOW

        # Rule 3: Check length change ratio
        if source_tokens and display_tokens:
            len_ratio = len(display_tokens) / len(source_tokens)
            if len_ratio < 0.65 or len_ratio > 1.35:
                # Significant expansion or reduction -> MEDIUM RISK
                return SemanticRisk.MEDIUM

        # Otherwise standard sentence reordering or rephrasing -> MEDIUM RISK
        return SemanticRisk.MEDIUM
