"""
Description: This module contains the SUSTAIN class that interacts with the 
OpenAI API to generate responses to user queries. The SUSTAIN class optimizes 
user input by removing unnecessary phrases and converting words to contractions 
before sending the input to the OpenAI API.
"""

import logging
import os
import re
import string
from fractions import Fraction

from openai import OpenAI, APIError, APIConnectionError, RateLimitError, AuthenticationError
import tiktoken

# Configure logging
logging.basicConfig(
    filename=os.path.abspath(os.path.join(
        os.path.dirname(__file__), '..', 'sustain.log')),
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)


class OpenAIClient:
    '''Client to interact with the OpenAI API.'''

    def __init__(self, api_key):
        self.client = OpenAI(api_key=api_key)

    def get_openai_response(self, user_input):
        '''Get a response from the OpenAI API.'''
        try:
            response = self.client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "user", "content": f"{user_input} in <20 words."}
                ],
                max_tokens=50
            )
            return response.choices[0].message.content
        except (APIError, APIConnectionError, RateLimitError, AuthenticationError) as e:
            logging.error("OpenAIError: %s", str(e))
            return self.handle_api_error(e)

    @staticmethod
    def handle_api_error(error):
        '''Handle errors from the OpenAI API.'''
        if error.code == 'insufficient_quota':
            return "Error: The API quota has been exceeded. Please contact SUSTAIN."
        elif error.code == 'model_not_found':
            return (
                "Error: The specified model does not exist or you do not have access to it."
            )
        return f"Error: {str(error)}"


class MathOptimizer:
    """Answer simple arithmetic locally, so it doesn't cost an API call.

    A question is read in three steps:
      1. clean_input drops "what is", punctuation and sign-offs ("thanks x").
      2. _tokenize turns the rest into numbers, operators and brackets.
         Digits and number words ("twenty-five", "three point five") both
         become exact fractions.
      3. _Parser works out the value with those fractions, so 0.1 + 0.2 is
         exactly 0.3 and 1.1 ** 3 is exactly 1.331. The answer is rounded
         once, at the end, for display.
    Anything that doesn't fit, such as "2x + 3" or "box plus 2", or that has
    no exact answer, such as 2 ** 0.5, gives INVALID, and SUSTAIN.answer_math
    asks the API instead: a wrong answer would be shown as fact, while an API
    call only costs a few tokens.
    """

    INVALID = "Error: Invalid math expression"
    TOO_LARGE = "Error: number too large to compute"
    # Not shown to the user: a value that can't be shown exactly goes to the API
    NEEDS_MORE_DIGITS = 'Needs more digits than can be shown'

    # Whole-number answers are shown digit for digit up to this many digits:
    # "9^9^9" has ~370 million digits and would freeze the app for hours.
    MAX_RESULT_DIGITS = 1000
    MAX_BITS = 20000  # in a numerator and denominator along the way
    MAX_TOKENS = 200  # longer questions go to the API
    MAX_NUMBER_WORDS = 40  # the most words one number is looked for in

    # Number words by role, for checking that a run of words names one number
    UNITS = {'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
             'six': 6, 'seven': 7, 'eight': 8, 'nine': 9}
    TEENS = {'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13,
             'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17,
             'eighteen': 18, 'nineteen': 19}
    TENS = {'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60,
            'seventy': 70, 'eighty': 80, 'ninety': 90}
    SCALES = {'hundred': 100, 'thousand': 10 ** 3, 'million': 10 ** 6,
              'billion': 10 ** 9}
    # A number splits into groups at these, largest first
    LARGE_SCALES = ('billion', 'million', 'thousand')

    # Operator words, and the operator each one means
    OPERATOR_WORDS = {'plus': '+', 'minus': '-', 'times': '*', 'over': '/',
                      'x': '*'}
    # Operators of more than one word, tried where their first word starts
    OPERATOR_PHRASES = (
        (re.compile(r'multiplied by\b', re.IGNORECASE | re.ASCII), '*'),
        (re.compile(r'divided by\b', re.IGNORECASE | re.ASCII), '/'),
        (re.compile(r'to the power of\b', re.IGNORECASE | re.ASCII), '^'),
    )
    DECIMAL = re.compile(r'\d+(?:\.\d+)?|\.\d+', re.ASCII)
    WORD = re.compile(r'[a-z]+', re.IGNORECASE | re.ASCII)

    # Sign-offs at the end of a message: "what's 6 x 7? ta luv x" asks 6 x 7
    SIGN_OFF_WORDS = frozenset({'thanks', 'thx', 'ty', 'ta', 'cheers', 'please', 'pls', 'plz',
                                'luv', 'love', 'mate', 'hun', 'babe'})
    KISSES = re.compile(r'x+|(?:xo)+x?', re.IGNORECASE)
    QUESTION_START = re.compile(r"^(what is|what['\u2019]s|whats|please|can you|please tell me)\s*",
                                re.IGNORECASE)
    # ×, ÷ and the minus sign (−), as typed on phones or pasted, read as * / -.
    # A typed minus sign is always a minus, never a hyphen, so it gets a space
    # before it: "twenty−five" is 20 - 5, and "2^−1" stays 2^ -1
    TYPED_OPERATORS = str.maketrans({'\u2212': ' -', '\u00d7': ' * ', '\u00f7': ' / '})
    # A comma before a space or the end ("1,000" and "1,5" are left for the API)
    QUESTION_PUNCTUATION = re.compile(r',(?=\s|$)')
    # A digit or a word, to find where the last number in a question ends
    DIGIT_OR_WORD = re.compile(r'\d|[a-z]+', re.IGNORECASE | re.ASCII)

    @classmethod
    def _drop_final_question_marks(cls, text):
        """Drop "?" after the last number: it ends the question ("6 x 7? ta
        luv x", "2 + 2 = ?"). One before it may stand for a number ("2+?+3"),
        so it is kept, and the question goes to the API."""
        end = 0
        for match in cls.DIGIT_OR_WORD.finditer(text):
            token = match.group()
            if token.isdigit() or cls._word_value(token.lower()) is not None:
                end = match.end()
        return text[:end] + text[end:].replace('?', ' , ')

    @classmethod
    def _drop_exclamations(cls, text):
        """Drop "!" after a word that is not a number ("thanks!").

        After a number, in digits or words, or after "x", it may be a
        factorial ("3!", "four!", "2 x! 3"), which is kept so the question
        goes to the API. Each piece is read
        once, so a long message takes linear time.
        """
        pieces = text.split('!')
        kept = [pieces[0]]
        for before, piece in zip(pieces, pieces[1:]):
            word = before[len(before.rstrip(string.ascii_letters)):]
            factorial = not word or word.lower() == 'x' or cls._word_value(word.lower()) is not None
            kept.append(('!' if factorial else ' ') + piece)
        return ''.join(kept)

    # --------------------------------------------------------- number words

    @classmethod
    def _word_value(cls, word):
        for table in (cls.UNITS, cls.TEENS, cls.TENS, cls.SCALES):
            if word in table:
                return table[word]
        return None

    @classmethod
    def _is_number_word(cls, word):
        return cls._word_value(word) is not None or word in ('point', 'and')

    @classmethod
    def _below_hundred(cls, words):
        """"five", "nineteen", "twenty", "twenty five"; None for anything else."""
        if len(words) == 1:
            word = words[0]
            return cls.UNITS.get(word, cls.TEENS.get(word, cls.TENS.get(word)))
        if len(words) == 2 and words[0] in cls.TENS and words[1] in cls.UNITS:
            return cls.TENS[words[0]] + cls.UNITS[words[1]]
        return None

    @classmethod
    def _below_thousand(cls, words):
        """"five", "nineteen hundred five": one word before "hundred", and at
        most a number below 100 after it, so "twenty five hundred" is not read
        as 2500."""
        if 'hundred' not in words:
            return cls._below_hundred(words)
        i = words.index('hundred')
        head = cls._below_hundred(words[:1]) if i == 1 else None
        tail = 0 if i == len(words) - 1 else cls._below_hundred(words[i + 1:])
        if head is None or tail is None:
            return None
        return head * 100 + tail

    @classmethod
    def _decimal_words_to_number(cls, words):
        """"three point one four", "point five"; None for anything else."""
        point = words.index('point')
        decimals = words[point + 1:]
        if not decimals or not all(w in cls.UNITS for w in decimals):
            return None
        whole = Fraction(0) if point == 0 else cls.words_to_number(words[:point])
        if whole is None:
            return None
        digits = ''.join(str(cls.UNITS[w]) for w in decimals)
        return whole + Fraction(int(digits), 10 ** len(digits))

    @classmethod
    def _well_placed(cls, words):
        """"and" only after a scale word, and zero only on its own: "twenty
        zero" and "zero hundred" are not numbers."""
        if 'zero' in words and len(words) > 1:
            return False
        return not any(w == 'and' and (i == 0 or words[i - 1] not in cls.SCALES)
                       for i, w in enumerate(words))

    @classmethod
    def words_to_number(cls, words):
        """The value of number words that name a single number, or None.

        "five two" and "nineteen eighty four" are not one number, so they give
        None rather than a sum: groups below a thousand, each followed by a
        smaller scale word than the one before, "and" only after a scale word,
        and only units after "point".

        :param words: Lowercase number words, "and" included.
        :returns: A Fraction, or None.
        """
        if not words or words[-1] == 'and':
            return None
        if 'point' in words:
            return cls._decimal_words_to_number(words)
        if not cls._well_placed(words):
            return None
        words = [w for w in words if w != 'and']
        if len(words) == 1:
            return Fraction(cls._word_value(words[0]))  # "thousand" too
        total = 0
        for scale in cls.LARGE_SCALES:
            if scale in words:
                i = words.index(scale)
                group = cls._below_thousand(words[:i])
                if group is None:
                    return None
                total += group * cls.SCALES[scale]
                words = words[i + 1:]
        if not words:
            return Fraction(total)
        rest = cls._below_thousand(words)
        return None if rest is None else Fraction(total + rest)

    # --------------------------------------------------------------- tokens

    def _collect_number_words(self, text, start):
        """The run of number words from start, what joins them (' ' or '-'),
        and where the run ends."""
        words, separators = [], []  # separators[i] comes after words[i]
        i = start
        while True:
            match = self.WORD.match(text, i)
            if not match or not self._is_number_word(match.group().lower()):
                break
            words.append(match.group().lower())
            i = match.end()
            if text[i:i + 1] not in (' ', '-') or not self.WORD.match(text, i + 1):
                break
            separators.append(text[i])
            i += 1
        # The loop may have stepped past a separator into a word that isn't a number
        return words, separators, i - 1 if len(separators) == len(words) else i

    @classmethod
    def _hyphen_joins(cls, left, right):
        """A hyphen joins tens to a unit ("twenty-five"), comes before a scale
        ("one-hundred") or next to "and" or "point" ("one-hundred-and-five").
        Anywhere else it can be read two ways: "one hundred-two" is 102, or
        100 - 2."""
        return ((left in cls.TENS and cls.UNITS.get(right, 0) > 0) or right in cls.SCALES
                or left in ('and', 'point') or right in ('and', 'point'))

    def _read_number_words(self, text, start, tokens):
        """Read a run of number words from start, adding its numbers to tokens.

        The longest number at the start of the run is taken, then the next.
        Words joined by a hyphen must make one number, in a way hyphens are
        written ("twenty-five", "one-hundred-and-five"): "twenty-five-hundred"
        (2500, or 25 - 100?), "one hundred-two" (102, or 100 - 2?) and
        "ten-two" (8, or a score?) give up. Two numbers with only a space between them ("five
        two") are left side by side, which the parser rejects.

        :returns: Where the run ends.
        """
        words, separators, run_end = self._collect_number_words(text, start)
        for k in range(len(words) - 1):
            if separators[k] == '-' and not self._hyphen_joins(words[k], words[k + 1]):
                raise SyntaxError('A hyphen between number words can be read two ways')
        at = 0
        while at < len(words):
            end = min(len(words), at + self.MAX_NUMBER_WORDS)
            while end > at and self.words_to_number(words[at:end]) is None:
                end -= 1
            if end == at:
                raise SyntaxError(f'Not a number: {words[at]}')
            if end < len(words) and separators[end - 1] == '-':
                raise SyntaxError('A hyphen between number words can be read two ways')
            tokens.append(('number', self.words_to_number(words[at:end])))
            if len(tokens) > self.MAX_TOKENS:
                raise SyntaxError('Too long to answer here')
            at = end
        return run_end

    def _read_word(self, text, start, tokens):
        """An operator word, an operator phrase, or a run of number words."""
        for phrase, op in self.OPERATOR_PHRASES:
            match = phrase.match(text, start)
            if match:
                tokens.append((op, False))
                return match.end()
        match = self.WORD.match(text, start)
        word = match.group().lower()
        if word in self.OPERATOR_WORDS:
            tokens.append((self.OPERATOR_WORDS[word], word == 'x'))
            return match.end()
        if self._is_number_word(word):
            return self._read_number_words(text, start, tokens)
        raise SyntaxError(f'Not a math word: {word}')

    def _read_digits(self, text, number, tokens):
        """A number written in digits; number is its match."""
        # A lone 0 before an x is a hex number ("0x10"), not 0 times 10
        if number.group() == '0' and text[number.end():number.end() + 1] in ('x', 'X'):
            raise SyntaxError('Hex number')
        if len(number.group()) > self.MAX_RESULT_DIGITS:
            raise SyntaxError('Number too long to answer here')
        tokens.append(('number', Fraction(number.group())))
        return number.end()

    def _read_token(self, text, i, tokens):
        """Read a token, or a run of number words, from i; return where it ends."""
        char = text[i]
        number = self.DECIMAL.match(text, i)
        if char == ' ':
            return i + 1
        if number:
            return self._read_digits(text, number, tokens)
        if text.startswith('**', i):
            tokens.append(('^', False))
            return i + 2
        if char in '+-*/^()':
            tokens.append((char, False))
            return i + 1
        if self.WORD.match(char):
            return self._read_word(text, i, tokens)
        raise SyntaxError(f'Unexpected {char!r}')

    def _tokenize(self, text):
        tokens = []
        i = 0
        while i < len(text):
            i = self._read_token(text, i, tokens)
            if len(tokens) > self.MAX_TOKENS:
                raise SyntaxError('Too long to answer here')
        return tokens

    # ---------------------------------------------------------------- input

    def clean_input(self, user_input):
        """Drop question words, question punctuation and sign-offs.

        A comma, or a "?" after the last number, becomes a "," word. At the
        end _remove_sign_offs drops it ("2 plus 2, thanks") and can tell a
        kiss after it ("6 x 7? x") from algebra ("10 - 2 x"). Anywhere else
        it stays, as does every other symbol, for the tokenizer, which sends
        the question to the API: "2 * (3, -4)", "6 over 3%", "[2+3]*4",
        "√9 plus 1" and "1 + 2x = 7" mean something else without it.
        """
        user_input = self.QUESTION_START.sub('', user_input)
        user_input = user_input.translate(self.TYPED_OPERATORS)
        user_input = self._drop_final_question_marks(self.QUESTION_PUNCTUATION.sub(' , ', user_input))
        user_input = self._drop_exclamations(user_input)
        user_input = ' '.join(user_input.split())  # Remove excessive spaces
        # Drop sign-offs and a sentence-ending period ("2 plus 2. thanks x").
        # Any other period stays, so "1..2" and "0.999..." go to the API.
        user_input = self._remove_sign_offs(user_input)
        # An "=" at the end asks for the answer: "2 + 2 =" and "2+2=?"
        return re.sub(r' ?=$', '', user_input)

    @classmethod
    def _ends_in_number(cls, word):
        """Whether a word ends in a number: "7", "(2+3)", "two", "twenty-five"."""
        if word[-1:] in set(string.digits + ')'):
            return True
        letters = word[len(word.rstrip(string.ascii_letters)):]
        return cls._word_value(letters.lower()) is not None

    def _is_sign_off(self, words, bare):
        """A lone "x" right after a number may be algebra ("10 - 2 x"), so it
        is a kiss only after punctuation or another sign-off ("6 x 7? x")."""
        if bare.lower() == 'x':
            return len(words) < 2 or not self._ends_in_number(words[-2])
        return bare.lower() in self.SIGN_OFF_WORDS or bool(self.KISSES.fullmatch(bare))

    def _remove_sign_offs(self, text):
        """Drop sign-offs, question punctuation (the "," words clean_input
        makes) and a sentence-ending period from the end, a word at a time."""
        words = text.split(' ')
        while words:
            word = words[-1]
            bare = word.rstrip('.!')  # "thanks...", and a kiss "x!" not after a number
            if word in (',', '.') or (bare and self._is_sign_off(words, bare)):
                words.pop()
            elif len(words) > 1 and f'{words[-2]} {bare}'.lower() == 'thank you':
                del words[-2:]
            else:
                # One period ends the sentence. More may mark a repeating
                # decimal ("0 + 0.999..." is 1), so they stay and the question
                # goes to the API.
                if word.endswith('.') and not word.endswith('..'):
                    words[-1] = word[:-1]
                break
        return ' '.join(words)

    # One character on each side of the operator; the right operand may
    # start with a sign, "(" or "." ("2 plus -3", "2 times ( 3 )", "2 + .5")
    MATH_PATTERN = re.compile(
        r'[\w).]\s*'
        r'(\*\*|[+\-*/^]'
        r'|\bplus\b|\bminus\b|\btimes\b|\bmultiplied\s+by\b|\bdivided\b|\bover\b'
        r'|\bto\s+the\s+power\s+of\b'
        r'|(?<![a-z])x(?![a-z]))'  # "3 x 4" and "3x4", but not the x in "box"
        r'\s*(?:[-+(.]\s?){0,3}\w',
        re.IGNORECASE,
    )

    def recognize_math(self, user_input):
        """Whether the input looks like a sum at all; solve_math decides if it is one.

        It reads the cleaned input, as solve_math does, so "6×7" counts.
        """
        return bool(self.MATH_PATTERN.search(self.clean_input(user_input)))

    def solve_math(self, user_input):
        """Solve the mathematical expression in the user input.

        :returns: The answer as an int or a float; "Error: division by zero" or
            TOO_LARGE, which are shown as they are; or INVALID when the input
            can't be answered exactly here and should go to the API.
        """
        user_input = self.clean_input(user_input)
        # What a sign-off leaves must still be a sum: "what's 6 x thanks" is not 6
        if not self.MATH_PATTERN.search(user_input):
            return self.INVALID
        try:
            value = _Parser(self._tokenize(user_input), self).evaluate()
            return self._answer(value)
        except ZeroDivisionError:
            return "Error: division by zero"
        except OverflowError:
            return self.TOO_LARGE
        except (SyntaxError, ValueError, RecursionError):
            # The deepest question within MAX_TOKENS needs about 500 frames,
            # under Python's default limit of 1000, but a caller that is
            # already deep could still hit it; that goes to the API too
            return self.INVALID

    # ---------------------------------------------------------- arithmetic

    def _check_size(self, value):
        if value.numerator.bit_length() + value.denominator.bit_length() > self.MAX_BITS:
            raise OverflowError(self.TOO_LARGE)
        return value

    @staticmethod
    def _integer_root(n, k):
        """The k-th root of n >= 0 when it is a whole number, else None."""
        if n < 2:
            return n
        if k > n.bit_length():
            return None  # the root is between 1 and 2
        x = 1 << -(-n.bit_length() // k)  # at least the root; Newton's method from above
        while True:
            y = ((k - 1) * x + n // x ** (k - 1)) // k
            if y >= x:
                break
            x = y
        return x if x ** k == n else None

    def _power(self, base, exponent):
        """base ** exponent, exact for a whole exponent, and for a fraction p/q
        when the q-th root is whole, as in 4 ** 0.5 or 27 ** (2/3). Anything
        else, such as 2 ** 0.5, has no exact answer and gives up."""
        if exponent.denominator != 1:
            k = exponent.denominator
            n = None if base < 0 else self._integer_root(base.numerator, k)
            d = self._integer_root(base.denominator, k)
            if n is None or d is None:
                raise ValueError('No exact answer')
            base = Fraction(n, d)
        k = abs(exponent.numerator)
        # n ** k has at least k * (bit_length(n) - 1) bits; 0, 1 and -1 stay small
        size = max(base.numerator.bit_length(), base.denominator.bit_length()) - 1
        if size * k > self.MAX_BITS:
            raise OverflowError(self.TOO_LARGE)
        return base ** exponent.numerator  # ZeroDivisionError for 0 ** -1

    def combine(self, left, op, right):
        """left op right, worked out exactly."""
        if op == '+':
            result = left + right
        elif op == '-':
            result = left - right
        elif op == '*':
            result = left * right
        elif op == '/':
            result = left / right  # ZeroDivisionError for a zero divisor
        else:
            result = self._power(left, right)
        return self._check_size(result)

    def _answer(self, value):
        """The number to show for a value.

        A whole number is shown digit for digit. Any other value is rounded
        once, to the nearest float, so 0.1 + 0.2 shows 0.3 and 1 / 3 shows
        0.3333333333333333. A result that would look like a whole number
        without being one (1 + 2 ** -60, anything past 2 ** 53, or 10 ** -400
        rounded to 0), that would end in a made-up ".5" (past 2 ** 51), or
        that is past the float range goes to the API.
        """
        if value.denominator == 1:
            if abs(value.numerator) >= 10 ** self.MAX_RESULT_DIGITS:
                raise OverflowError(self.TOO_LARGE)
            return value.numerator
        try:
            shown = float(value)  # rounds once
        except OverflowError:  # not whole, and past the float range
            raise ValueError(self.NEEDS_MORE_DIGITS) from None
        if shown.is_integer():
            raise ValueError(self.NEEDS_MORE_DIGITS)
        # From 2 ** 51 up a float holds nothing finer than a half, so
        # 9007199254740991 over 3 would show as 3002399751580330.5. Only an
        # exact half is shown there.
        if abs(shown) >= 2 ** 51 and value.denominator != 2:
            raise ValueError(self.NEEDS_MORE_DIGITS)
        return shown


class _Parser:
    """Reads tokens by the usual rules, then works the question out:

        expression = term (("+" | "-") term)*
        term       = unary (("*" | "/") unary)*
        unary      = ("+" | "-") unary | power
        power      = primary ("^" unary)?      2^3^2 is 2^9
        primary    = number | "(" expression ")"

    Two readings that people disagree on are refused, so the API answers: a
    sign before a power ("-2^2": -4 or 4?), and a sign after an "x" ("2x - 3"
    is algebra, not 2 * -3).

    The whole question is read before any arithmetic, so one that only partly
    makes sense ("1 divided by 0 plus") goes to the API instead of showing an
    error. Reading builds a small tree: a Fraction, ("neg", node) or
    (op, left, right).
    """

    def __init__(self, tokens, optimizer):
        self.tokens = tokens
        self.at = 0
        self.optimizer = optimizer

    def peek(self):
        return self.tokens[self.at][0] if self.at < len(self.tokens) else None

    def next(self):
        if self.at >= len(self.tokens):
            raise SyntaxError('Expected a number')
        self.at += 1
        return self.tokens[self.at - 1]

    def evaluate(self):
        tree = self.expression()
        if self.at < len(self.tokens):
            raise SyntaxError('Unexpected token')
        return self.value(tree)

    def value(self, node):
        if isinstance(node, Fraction):
            return node
        if node[0] == 'neg':
            return -self.value(node[1])
        op, left, right = node
        return self.optimizer.combine(self.value(left), op, self.value(right))

    def expression(self):
        node = self.term()
        while self.peek() in ('+', '-'):
            op, _ = self.next()
            node = (op, node, self.term())
        return node

    def term(self):
        node = self.unary()
        while self.peek() in ('*', '/'):
            op, is_x = self.next()
            if is_x and self.peek() in ('+', '-'):
                raise SyntaxError('"x" before a sign reads as algebra')
            node = (op, node, self.unary())
        return node

    def unary(self, signed=False):
        if self.peek() in ('+', '-'):
            op, _ = self.next()
            node = self.unary(signed=True)
            return ('neg', node) if op == '-' else node
        return self.power(signed)

    def power(self, signed):
        base = self.primary()
        if self.peek() != '^':
            return base
        if signed:
            raise SyntaxError('A sign before a power can be read two ways')
        self.next()
        return ('^', base, self.unary())

    def primary(self):
        kind, value = self.next()
        if kind == 'number':
            return value
        if kind == '(':
            node = self.expression()
            if self.next()[0] != ')':
                raise SyntaxError('Unbalanced parentheses')
            return node
        raise SyntaxError('Expected a number')


class TextOptimizer:
    '''Optimize text for better readability and conciseness.'''

    def __init__(self):
        self.contractions = self.load_contractions()
        self.phrases_to_remove = self.load_phrases_to_remove()

    @staticmethod
    def load_contractions():
        """Load common contractions for text optimization."""
        return {
            "I am": "I'm", "can not": "can't", "and": "&", "will not": "won't",
            "do not": "don't", "does not": "doesn't", "is not": "isn't",
            "are not": "aren't", "was not": "wasn't", "were not": "weren't",
            "have not": "haven't", "has not": "hasn't", "had not": "hadn't",
            "would not": "wouldn't", "should not": "shouldn't", "could not": "couldn't",
            "it is": "it's", "that is": "that's", "what is": "what's", "where is": "where's",
            "who is": "who's", "how is": "how's", "let us": "let's", "you are": "you're",
            "we are": "we're", "they are": "they're", "cannot": "can't"
        }

    @staticmethod
    def load_phrases_to_remove():
        """Load phrases to remove from text."""
        try:
            with open(os.path.join(os.path.dirname(__file__),
                                   'phrases_to_remove.txt'), 'r', encoding='utf-8') as file:
                return [line.strip() for line in file.readlines()]
        except FileNotFoundError:
            return []

    def optimize_text(self, text):
        """Optimize text by removing unnecessary phrases and converting to contractions."""
        for phrase in self.phrases_to_remove:
            text = re.sub(r'\b' + re.escape(phrase) + r'\b',
                          '', text, flags=re.IGNORECASE)
        text = self.convert_to_contractions(text)
        return ' '.join(text.split()).strip()

    def convert_to_contractions(self, text):
        """Convert phrases to contractions."""
        for phrase, contraction in self.contractions.items():
            text = re.sub(r'\b' + re.escape(phrase) + r'\b',
                          contraction, text, flags=re.IGNORECASE)
        return text

    @staticmethod
    def trim_response(response_text):
        """Trim response text to a maximum of 20 words."""
        words = response_text.split()
        return ' '.join(words[:20]) + "..." if len(words) > 20 else response_text

    @staticmethod
    def deep_optimize_response(response_text):
        """Deeply optimize response by removing redundant phrases."""
        phrases_to_remove = [
            "has improved", "better ability to", "compared to", "in terms of", "offers improved",
            "provides", "includes", "while", "and also", "specializes in"
        ]
        for phrase in phrases_to_remove:
            response_text = response_text.replace(phrase, "")
        return ' '.join(response_text.split())

    @staticmethod
    def truncate_list(response_text):
        """Truncate a list in the response to the first three items."""
        items = response_text.split(",")
        cleaned_items = [item.split(":")[0].strip() for item in items]
        return ", ".join(cleaned_items[:3])


class SUSTAIN:
    '''SUSTAIN: A framework for sustainable AI interactions.'''

    def __init__(self, api_key):
        self.api_client = OpenAIClient(api_key)
        self.text_optimizer = TextOptimizer()
        self.cache = {}
        self.math_optimizer = MathOptimizer()

    def answer_math(self, user_input):
        """Answer math queries directly without calling the API."""
        if self.math_optimizer.recognize_math(user_input):
            result = self.math_optimizer.solve_math(user_input)
            # Fall back to the API for inputs that only looked like math
            # (e.g. hyphenated words such as "state-of-the-art")
            if result == MathOptimizer.INVALID:
                return None
            return result
        return None

    def get_response(self, user_input):
        """Get a response from the OpenAI API or handle math queries."""
        math_answer = self.answer_math(user_input)
        if math_answer is not None:
            return math_answer, 100  # Assume 100% token savings for math optimizations

        if user_input in self.cache:
            return self.cache[user_input]

        optimized_input = self.text_optimizer.optimize_text(user_input)
        original_tokens = self.count_tokens(user_input)
        optimized_tokens = self.count_tokens(optimized_input)
        percentage_saved = self.calculate_percentage_saved(
            original_tokens, optimized_tokens)

        response_text = self.api_client.get_openai_response(optimized_input)

        self.cache[user_input] = (response_text, percentage_saved)
        return response_text, percentage_saved

    @staticmethod
    def count_tokens(text):
        """Count the number of tokens in the text."""
        tokenizer = tiktoken.get_encoding("cl100k_base")
        return len(tokenizer.encode(text))

    @staticmethod
    def calculate_percentage_saved(original_tokens, optimized_tokens):
        """Calculate the percentage of tokens saved."""
        if original_tokens <= 0 or optimized_tokens < 0:
            return 0
        tokens_saved = original_tokens - optimized_tokens
        return max((tokens_saved / original_tokens) * 100, 0)
