"""
Description: This module contains the SUSTAIN class that interacts with the 
OpenAI API to generate responses to user queries. The SUSTAIN class optimizes 
user input by removing unnecessary phrases and converting words to contractions 
before sending the input to the OpenAI API.
"""

import ast
import logging
import math
import operator
import os
import re

from openai import OpenAI, APIError, APIConnectionError, RateLimitError, AuthenticationError
import tiktoken
from word2number import w2n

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


class _Sign(str):
    """A minus sign that was written against its number, as in "-two"."""


class MathOptimizer:
    '''Optimize mathematical expressions to avoid using AI.'''

    # Answers longer than this are refused before they are worked out:
    # "9^9^9" has ~370 million digits and would freeze the app for hours.
    MAX_RESULT_DIGITS = 1000

    # Number words by role, for checking that a run names one number
    UNITS = {'zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven',
             'eight', 'nine'}
    TEENS = {'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen',
             'sixteen', 'seventeen', 'eighteen', 'nineteen'}
    TENS = {'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty',
            'ninety'}
    SCALES = {'hundred', 'thousand', 'million', 'billion'}
    # w2n splits a number at these, largest first
    LARGE_SCALES = ('billion', 'million', 'thousand')
    # An "x" right after a number or ")" and right before one
    TIMES_X = re.compile(r'([\d)])(\s*)x(\s*)(?=-?[\d(.])', re.IGNORECASE)
    # Sign-offs at the end of a message: "what's 6 x 7? ta luv x" asks 6 x 7
    SIGN_OFF_WORDS = frozenset({'thanks', 'thx', 'ty', 'ta', 'cheers', 'please', 'pls', 'plz',
                                'luv', 'love', 'mate', 'hun', 'babe'})
    KISSES = re.compile(r'x+|(?:xo)+x?', re.IGNORECASE)

    def __init__(self):
        # Initialize word-to-operator mappings
        self.word_to_operator = {
            'plus': '+',
            'minus': '-',
            'times': '*',
            'multiplied by': '*',
            'x': '*',
            'X': '*',
            'divided by': '/',
            'over': '/',
            'to the power of': '**',
            '^': '**'
        }

    def convert_number(self, user_input):
        """Convert word-based numbers to numeric values."""
        try:
            return w2n.word_to_num(user_input)
        except ValueError:
            return user_input  # Return as-is if it's not a valid word-to-number

    @classmethod
    def _is_number_word(cls, token):
        """True for words w2n can read ("five", "hundred", "twenty-five").

        A hyphen at either end, or two in a row, means it is not one word:
        "-two" is a minus sign and a number. Inside a hyphenated number,
        "and" may follow a scale word, as in "one-hundred-and-five".
        """
        parts = token.lower().split('-')
        if not all(parts):
            return False
        for i, part in enumerate(parts):
            if part in w2n.american_number_system:
                continue
            if (part == 'and' and i < len(parts) - 1
                    and any(p in cls.SCALES for p in parts[:i])):
                continue
            return False
        return True

    @classmethod
    def _below_hundred(cls, words):
        """"five", "nineteen", "twenty", "twenty five"."""
        if len(words) == 1:
            return words[0] in cls.UNITS | cls.TEENS | cls.TENS
        return (len(words) == 2 and words[0] in cls.TENS
                and words[1] in cls.UNITS)

    @classmethod
    def _below_thousand(cls, words):
        """A group w2n reads correctly: "five", "nineteen hundred and five".

        w2n multiplies "hundred" by one word and adds everything else, so
        "twenty five hundred" comes out as 200, "one hundred hundred" as 200
        and "hundred five" as 500: require one word before "hundred" and
        at most a number below 100 after it.
        """
        if 'hundred' not in words:
            return cls._below_hundred(words)
        i = words.index('hundred')
        head, tail = words[:i], words[i + 1:]
        return (len(head) == 1 and cls._below_hundred(head)
                and (not tail or cls._below_hundred(tail)))

    @classmethod
    def _reads_as_one_number(cls, words):
        """Whether number words name a single number that w2n reads correctly.

        w2n adds up whatever it is given ("five two" -> 7, "nineteen eighty
        four" -> 1524) and raises IndexError for a scale word with nothing
        before it ("one million thousand"). So check the shape first: groups
        below a thousand, each followed by a smaller scale word than the one
        before, and only units after "point".
        """
        words = [w for w in words if w != 'and']
        if 'point' in words:
            i = words.index('point')
            decimals = words[i + 1:]
            return (bool(decimals) and all(w in cls.UNITS for w in decimals)
                    and (i == 0 or cls._reads_as_one_number(words[:i])))
        if len(words) == 1:
            return True  # any one number word, "thousand" included
        scales = 0
        for scale in cls.LARGE_SCALES:
            if scale in words:
                i = words.index(scale)
                if not cls._below_thousand(words[:i]):
                    return False
                scales += 1
                words = words[i + 1:]
        if not words:
            # Ending on a smaller scale word makes w2n count it twice:
            # "one million five thousand" -> 1006005
            return scales == 1
        return cls._below_thousand(words)

    @classmethod
    def _split_signs(cls, tokens):
        """Split a leading minus off a number word: "-two" -> "-", "two"."""
        for token in tokens:
            if (len(token) > 1 and token[0] == '-'
                    and cls._is_number_word(token[1:])):
                yield _Sign('-')
                yield token[1:]
            else:
                yield token

    @staticmethod
    def _normalize_digits(token):
        """Turn "007" into "7": Python rejects integer literals with leading zeros."""
        try:
            return str(int(token))
        except ValueError:
            # Past Python's 4300-digit limit for int(); the parser rejects it
            return token

    def convert_numbers(self, tokens):
        """Replace each run of number words with its value.

        Converting word by word turns "twenty five" into "20 5"; the whole run
        has to go to w2n at once. "and" only continues a run after a scale
        word, as in "one hundred and five"; "five and six" stays three tokens.
        """
        result, run = [], []

        def flush():
            trailing = []
            while run and run[-1].lower() == 'and':
                trailing.insert(0, run.pop())
            words = ' '.join(run).lower().replace('-', ' ').split()
            # w2n reads a lone "point" as 0 ("what's the point" is not math)
            if (any(w != 'point' for w in words)
                    and self._reads_as_one_number(words)):
                try:
                    result.append(str(w2n.word_to_num(' '.join(run))))
                except (ValueError, IndexError):
                    # w2n raises IndexError on some malformed input
                    result.extend(run)
            else:
                result.extend(run)
            result.extend(trailing)
            run.clear()

        for token in self._split_signs(tokens):
            continues_number = (token.lower() == 'and'
                                and any(t.lower() in self.SCALES for t in run))
            if self._is_number_word(token) or continues_number:
                run.append(token)
            elif token.isdecimal():
                flush()
                result.append(self._normalize_digits(token))
            else:
                flush()
                result.append(token)
        flush()
        return result

    def clean_input(self, user_input):
        """Clean up the input to remove unnecessary parts like question words and punctuation."""
        user_input = re.sub(
            r'^(what is|what\'s|whats|please|can you|please tell me)\s*',
            '',
            user_input,
            flags=re.IGNORECASE
        )
        user_input = re.sub(r'[^\w\s\+\-\*/\^\(\)\.]', '',
                            user_input)  # Remove invalid characters
        user_input = ' '.join(user_input.split())  # Remove excessive spaces
        # Drop sign-offs and a sentence-ending period ("2 plus 2. thanks x").
        # Any other period stays, so "1..2" is still invalid rather than 1.2.
        return self._remove_sign_offs(user_input)

    def _remove_sign_offs(self, text):
        """Drop sign-offs and periods from the end, a word at a time."""
        words = text.split(' ')
        while words:
            last = words[-1] = words[-1].rstrip('.')
            if not last or last.lower() in self.SIGN_OFF_WORDS or self.KISSES.fullmatch(last):
                words.pop()
            elif len(words) > 1 and f'{words[-2]} {last}'.lower() == 'thank you':
                del words[-2:]
            else:
                break
        return ' '.join(words)

    def recognize_math(self, user_input):
        """Recognize a math expression by looking for numbers and operators."""
        # One character on each side of the operator; the right operand may
        # start with a sign, "(" or "." ("2 plus -3", "2 times (3)", "2 + .5")
        math_pattern = (
            r'[\w).]\s*'
            r'(\*\*|[+\-*/^]'
            r'|\bplus\b|\bminus\b|\btimes\b|\bmultiplied\s+by\b|\bdivided\b|\bover\b'
            r'|\bto\s+the\s+power\s+of\b'
            r'|(?<![a-z])x(?![a-z]))'  # "3 x 4" and "3x4", but not the x in "box"
            r'\s*[-+(.]{0,3}\w'
        )
        return bool(re.search(math_pattern, user_input, re.IGNORECASE))

    def convert_ops(self, user_input):
        """Convert word-based operators (e.g., 'plus') to mathematical symbols (e.g., '+')."""
        for word, op in self.word_to_operator.items():
            if word == '^':
                user_input = user_input.replace(word, op)
            elif word not in ('x', 'X'):
                # Whole words only: a plain replace turned "box" into "bo*".
                user_input = re.sub(rf'(?<![a-z]){re.escape(word)}(?![a-z])', op,
                                    user_input, flags=re.IGNORECASE)
        return self.TIMES_X.sub(self._times_x, user_input)

    @staticmethod
    def _times_x(match):
        """"x" multiplies only between two numbers ("3x4", "3 x 4", "(1+2) x 3").

        Not in "2x + 3" or "2x-3", which are algebra, nor in a hex number like
        "0x10". A minus sign may follow a spaced x or one after a bracket:
        "10 x -2", "(2)x-3".
        """
        digit, spaces, after = match.group(1), match.group(2), match.group(3)
        negative = match.string[match.end():match.end() + 1] == '-'
        if negative and not (spaces and after) and digit != ')':
            return match.group(0)
        start = match.start()
        # Only the character before the 0 matters: "0x10" vs "10x5" or "1.0x2"
        part_of_number = start > 0 and re.match(r'[\w.]', match.string[start - 1])
        if digit == '0' and not spaces and not part_of_number:
            return match.group(0)
        return f'{digit}{spaces}*{after}'

    def solve_math(self, user_input):
        """Solve the mathematical expression."""
        user_input = self.clean_input(user_input)  # Step 1: Clean the input
        # What a sign-off leaves must still be a sum: "what's 6 x thanks" is not 6
        if not self.recognize_math(user_input):
            return "Error: Invalid math expression"
        # Step 2: Turn number words ("twenty five") into digits
        input_parts = self.convert_numbers(user_input.split())

        # Step 3: Reconstruct the input. A sign stays against its number, so
        # "ten x -two" reads "10 x -2", as "ten x -2" does.
        user_input = ''.join(
            part if i == 0 or isinstance(input_parts[i - 1], _Sign) else f' {part}'
            for i, part in enumerate(input_parts))
        user_input = self.convert_ops(user_input)  # Step 4: Convert operators

        # Step 5: Safely evaluate the mathematical expression
        try:
            if re.match(r'^[\d+\-*/(). ]+$', user_input):
                return self._safe_eval(user_input)
            return "Error: Invalid math expression"
        except (ZeroDivisionError, OverflowError) as e:
            # Genuine runtime math errors are reported directly
            return f"Error: {str(e)}"
        except (SyntaxError, ValueError, RecursionError):
            # Parse/validation failure: the input only looked like math, or is
            # a chain of thousands of operations, deeper than the parser goes
            return "Error: Invalid math expression"

    def _safe_eval(self, expr):
        """Safely evaluate mathematical expressions using AST."""
        try:
            # Supported operations
            operators = {
                ast.Add: operator.add,
                ast.Sub: operator.sub,
                ast.Mult: operator.mul,
                ast.Div: operator.truediv,
                ast.Pow: operator.pow,
                ast.USub: operator.neg,
                ast.UAdd: operator.pos,
            }

            def _eval(node):
                # ast.Num was removed in Python 3.14; Constant covers 3.8+
                if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                    return node.value
                elif isinstance(node, ast.BinOp) and type(node.op) in operators:
                    left, right = _eval(node.left), _eval(node.right)
                    if isinstance(node.op, ast.Pow) and self._pow_too_large(left, right):
                        raise OverflowError("number too large to compute")
                    return operators[type(node.op)](left, right)
                elif isinstance(node, ast.UnaryOp) and type(node.op) in operators:
                    return operators[type(node.op)](_eval(node.operand))
                else:
                    raise ValueError(f"Unsupported operation: {type(node)}")

            result = _eval(ast.parse(expr, mode='eval').body)
            # Products of large powers can still outgrow what can be displayed
            if isinstance(result, int) and abs(result) >= 10 ** self.MAX_RESULT_DIGITS:
                raise OverflowError("number too large to compute")
            if isinstance(result, float):
                if not math.isfinite(result):
                    raise OverflowError("number too large to compute")
                result = self._remove_float_noise(result, expr)
            return result
        except ZeroDivisionError as e:
            # SyntaxError/ValueError propagate: solve_math turns them into the
            # invalid-expression signal so the query falls back to the API.
            return f"Error: {str(e)}"
        except OverflowError:
            # Float overflow reports "(34, 'Numerical result out of range')"
            return "Error: number too large to compute"

    @staticmethod
    def _remove_float_noise(result, expr):
        """Show 0.1 * 3 as 0.3, not 0.30000000000000004.

        A float holds any number of up to 15 significant digits exactly, so when
        every number given has at most 15, digits past the 15th that differ by one
        unit in the last place are floating-point error. Otherwise they may be real
        (1000000000000001 / 2 is 500000000000000.5) and the result stays as it is.
        """
        literals = re.findall(r'[\d.]+', expr)
        if any(len(literal.replace('.', '').lstrip('0')) > 15 for literal in literals):
            return result
        rounded = float(f"{result:.15g}")
        return rounded if abs(rounded - result) <= math.ulp(result) else result

    @classmethod
    def _pow_too_large(cls, base, exponent):
        """Whether base ** exponent would have more than MAX_RESULT_DIGITS digits."""
        if not isinstance(base, (int, float)) or not isinstance(exponent, (int, float)):
            return False
        if abs(base) <= 1 or exponent <= 0:
            return False
        return exponent * math.log10(abs(base)) > cls.MAX_RESULT_DIGITS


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
            if result == "Error: Invalid math expression":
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
