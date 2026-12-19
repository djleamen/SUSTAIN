"""Tests for MathOptimizer, the local math path that skips the OpenAI call."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'application'))

from sustain import SUSTAIN, MathOptimizer, _Parser  # noqa: E402  pylint: disable=wrong-import-position

INVALID = "Error: Invalid math expression"


@pytest.fixture(name="math_optimizer")
def fixture_math_optimizer():
    return MathOptimizer()


@pytest.mark.parametrize("question, answer", [
    ("what is 2 plus 2", 4),
    ("what is 9 minus 3?", 6),
    ("what's 3 times 3", 9),
    ("10 divided by 4", 2.5),
    ("2 to the power of 10", 1024),
    ("1.5 times 2", 3.0),
    # Operators that were in the conversion table but never recognized
    ("6 over 3", 2.0),
    ("what is 5 multiplied by 4", 20),
    ("3 x 4", 12),
    ("3x4", 12),
    ("what is 2 x 3 x 4", 24),
    ("(1+2) x 3", 9),
    ("10x5", 50),
    ("0 x 5", 0),
    ("1.0x2", 2.0),
    # Sign-offs at the end are dropped
    ("what's 6 x 7? ta luv x", 42),
    ("2 plus 2. x", 4),
    ("two plus two. x", 4),
    ("2 plus 2, x", 4),
    ("2 plus 2, thanks, mate x", 4),
    ("2 plus 2. luv x!", 4),
    ("thirty-one plus 1", 32),
    ("one-hundred plus 1", 101),
    ("three-point-five plus 1", 4.5),
    ("9007199254740991 divided by 2", 4503599627370495.5),
    ("1125899906842623 over 2", 562949953421311.5),
    # Spaces inside the operand
    ("2 times ( 3 )", 6),
    ("2 + - 3", -1),
    ("2 times ( ( 3 ) )", 6),
    ("2 plus 3,", 5),
    ("6 x 7? x", 42),
    ("2 plus 2 thanks x", 4),
    ("2 plus 2 xx", 4),
    ("2 plus 2 thanks...", 4),
    ("0 + 0.999.", 0.999),
    ("what is 10 over 4 please", 2.5),
    ("5 minus 3. cheers mate xoxo", 2),
    ("two plus two thank you", 4),
    ("2 plus 2.", 4),
    # Number words, including ones that span several words
    ("two plus two", 4),
    ("what is seven times eight", 56),
    ("fifteen over three", 5.0),
    ("twenty five plus five", 30),
    ("twenty-five minus five", 20),
    ("one hundred and five plus five", 110),
    ("three point five times two", 7.0),
    # Digits with leading zeros are normalized, as before
    ("007 plus 3", 10),
    ("what is 010 times 2", 20),
    # A hyphen in front of a number word is a minus sign
    ("five -two", 3),
    ("ten minus -three", 13),
    ("-five plus two", -3),
    ("one-hundred-and-five plus five", 110),
    # Scale words, largest first
    ("nineteen hundred and five plus one", 1906),
    ("two million three hundred thousand and five plus one", 2300006),
    ("one million five thousand plus one", 1005001),
    ("five million plus one", 5000001),
    ("thousand plus one", 1001),
    # An operand that starts with a sign, "(" or "."
    ("2 plus -3", -1),
    ("2 + .5", 2.5),
    ("2 times (3)", 6),
    ("(2) times 3", 6),
    ("2**3", 8),
    # A hyphen next to a digit or a bracket is a minus sign
    ("two-1", 1),
    ("1-two", -1),
    ("two-(three)", -1),
    ("twenty-five-5", 20),
    # The usual order of operations
    ("2 plus 3 times 4", 14),
    ("10 minus 4 minus 3", 3),
    ("2^3^2", 512),
    ("(0 minus 2)^2", 4),
    ("-(2^2)", -4),
    ("2 to the power of -1", 0.5),
    ("2 times -3", -6),
])
def test_word_problems_are_answered_locally(math_optimizer, question, answer):
    assert math_optimizer.recognize_math(question)
    assert math_optimizer.solve_math(question) == answer


@pytest.mark.parametrize("text", [
    "state-of-the-art",
    "the box is 3 x 4 feet",
    "what is x plus 2",
    "what's the point of 2 plus 2",
    # Words that don't name one number: not added up ("five two" is not 7)
    "five two plus three",
    "nineteen eighty four minus four",
    "twenty five hundred plus one",
    "one hundred hundred plus one",
    "three hundred two hundred plus one",
    "hundred and five plus one",
    "one thousand hundred plus one",
    "one million thousand plus one",
    # Number words joined by a hyphen that don't make one number:
    # "twenty-five-hundred" is 2500 to some and 25 - 100 to others
    "five-two plus one",
    "twenty-five-hundred plus one",
    "ninety-nine-hundred plus one",
    "thousand-hundred plus one",
    "ten-two",
    # Past Python's 4300-digit limit for int(); must not raise
    "9" * 5000 + " plus 1",
    # "x" only multiplies between two numbers: these are algebra and hex,
    # and were answered as 6, -6, 0 and 1
    "2x + 3",
    "2x - 3",
    "2x-3",
    "2x -3",
    "0x10",
    "0x10 plus 1",
    # A sign after "x" reads as algebra ("2x - 3"), so any of these goes to the API
    "ten x -10",
    "(2) x -2.5",
    "(10)x-1",
    "two x -two",
    # A sign before a power: -4 or 4?
    "-2^2",
    "-2.5 to the power of two",
    # Answers that would look whole without being whole
    "1 plus 2 to the power of -60",
    "123456789012345.999999 plus 0",
    "10 to the power of 20 plus 0.5",
    # No exact answer
    "2 to the power of 0.5",
    "2 to the power of (1 divided by 1000000000000000000)",
    "(0 minus 8) to the power of 0.5",
    # Only a sentence-ending period is dropped: this was read as 1.2 + 3
    "1..2 plus 3",
    # What is left after a sign-off must still be a sum
    "what's 6 x thanks",
    "6 x x",
    "2 times x",
    "love you 3000 x x",
])
def test_text_that_only_looks_like_math_is_left_to_the_api(math_optimizer, text):
    # recognize_math may say yes, but solve_math must not produce a number:
    # SUSTAIN.answer_math sends INVALID results to the API instead.
    if math_optimizer.recognize_math(text):
        assert math_optimizer.solve_math(text) == INVALID


@pytest.mark.parametrize("text", [
    "explain machine learning",
    "which one is bigger",
    "tell me about the xbox",
])
def test_plain_text_is_not_recognized(math_optimizer, text):
    assert not math_optimizer.recognize_math(text)


@pytest.mark.parametrize("question, answer", [
    ("0.1 plus 0.2", 0.3),
    ("1.1 times 1.1", 1.21),
    ("2.718281828459 times 1", 2.718281828459),
    ("1000000000000001 divided by 2", 500000000000000.5),
    ("1000000000000000.5 plus 0", 1000000000000000.5),
    ("0.12345678901234568 plus 0", 0.12345678901234568),
    # Each of these was off by a little when worked out with floats
    ("1.1 to the power of 3", 1.331),
    ("10 to the power of 16 plus 2.0", 10000000000000002),
    ("9007199254740993 minus 9007199254740992", 1),
    ("1 divided by 3 times 3", 1),
    ("1 plus 2 to the power of -52", 1.0000000000000002),
    ("3 to the power of 40", 12157665459056928801),
    # Rounded once, at the end
    ("1 divided by 3", 0.3333333333333333),
    # A fractional power only when its root is whole
    ("4 to the power of 0.5", 2),
    ("27 to the power of (2 over 3)", 9),
    ("0.25 to the power of 0.5", 0.5),
    ("(10 to the power of -400) to the power of 0.5", 1e-200),
    ("0 to the power of (1 over 10 to the power of 400)", 0),
    ("9007199254740993 plus 4 to the power of 0.5 minus 9007199254740992", 3),
    ("1234567890123456 plus (4 to the power of 0.5)", 1234567890123458),
])
def test_answers_are_exact(math_optimizer, question, answer):
    result = math_optimizer.solve_math(question)
    assert result == answer
    assert type(result) is type(answer)  # 2, not 2.0


def test_very_long_chains_go_to_the_api(math_optimizer):
    # Deeper than Python's parser goes: this raised RecursionError
    assert math_optimizer.solve_math("1 plus " * 20000 + "1") == INVALID


def test_long_sign_offs_are_stripped_in_one_pass(math_optimizer):
    # One word at a time over the whole message took over a minute for this
    assert math_optimizer.solve_math("2 plus 2." + " x" * 30000) == 4
    # Without the period the first "x" may be algebra ("2 plus 2 x")
    assert math_optimizer.solve_math("2 plus 2" + " x" * 30000) == INVALID


def test_x_inside_words_is_not_an_operator(math_optimizer):
    assert not math_optimizer.recognize_math("box 2")
    assert math_optimizer.solve_math("box 3 x 4") == INVALID


@pytest.mark.parametrize("question", [
    "9 to the power of 9 to the power of 9",
    "2 to the power of 4000",
    "10 to the power of 999 times 10",
])
def test_huge_answers_are_refused_quickly(math_optimizer, question):
    assert math_optimizer.solve_math(question) == "Error: number too large to compute"


def test_division_by_zero_is_reported(math_optimizer):
    assert math_optimizer.solve_math("what is 100 divided by 0") == "Error: division by zero"
    assert math_optimizer.solve_math("0 to the power of -1") == "Error: division by zero"


@pytest.mark.parametrize("question, answer", [
    ("\u22126 over 3", -2),  # a minus sign, not a hyphen
    ("6\u00d77 over 2", 21),
    ("6 \u00f7 3", 2),
    ("10 \u2212 4 \u00d7 2", 2),
    ("2+2=", 4),
    ("2 + 2 = ?", 4),
    ("what's 2 plus 2, thanks!", 4),
    ("What\u2019s 2+2?", 4),  # a phone's curly apostrophe
    ("6 over 3, thanks", 2),
    ("(2+3)?", 5), ("2+2 ?", 4), ("what is 2 plus 2??", 4), ("2 + 2 = ? thanks", 4),
    ("twenty\u2212five plus one", 16),  # the minus sign is not a hyphen
    ("6\u00d77", 42),
    ("2^\u22121", 0.5),
    ("6\u00d7\u22122", -12),
    ("5\u2212\u22123", 8),
])
def test_typed_operators_and_question_punctuation(math_optimizer, question, answer):
    # The app asks recognize_math first, so it has to see these as sums too
    assert math_optimizer.recognize_math(question)
    assert math_optimizer.solve_math(question) == answer


def test_a_hyphen_still_joins_number_words(math_optimizer):
    assert math_optimizer.solve_math("twenty-five plus one") == 26


@pytest.mark.parametrize("question, answer", [
    ("6\u00d77", 42), ("6 \u00f7 3", 2), ("10 \u2212 4", 6), ("twenty\u2212five plus one", 16),
    ("one plus four!", None),  # a factorial: the API answers it
    ("what's 2 plus 2, thanks!", 4),
])
def test_the_chat_answers_typed_operators_itself(question, answer):
    # The chat window calls answer_math; no API call is made for these
    assert SUSTAIN("test-key").answer_math(question) == answer


@pytest.mark.parametrize("question", [
    # These used to be deleted, which changed the question: "6×7 over 2" was
    # 67 over 2, "[2+3]*4" was 14 and "1 + 2x = 7" was 15
    "6 over 3%", "1 + 2x = 7", "2 plus 2 = 5", "[2+3]*4", "{2+3}*4", "\u221a9 plus 1", "2\u00b2 plus 1",
    "1,000 plus 1", "1,5 plus 1", "3! plus 1", "2 plus 2!",
    "one plus four!", "2 plus eleven!", "FOUR! plus 1",  # a factorial after a number word
    "twenty zero plus one", "zero hundred plus one", "one thousand zero plus one",  # not numbers
    "2+?+3", "2 plus ? plus 3", "2 times ? minus 3",  # a "?" may stand for a number
    "0 + 0.999...", "0 + 0.999...?", "1 divided by 3 = 0.333...", "2 plus 2...",  # may repeat
    # A lone "x" right after a number may be algebra, not a kiss
    "10 - 2 x", "3 + 2 x", "what is 6 x 7 x", "(2+3) x", "two plus two x", "one plus twenty-five x",
    "2\u00d7\u00d73", "2*\u00d73", "2\u00d7*3", "2\u00d7\u00d7-3", "2\u00f7\u00f73",  # two operators in a row, not a power
    "2 * (3, -4)", "one thousand, two hundred plus one", "2, 3 plus 1",  # a comma inside the question
    "2 + 3, - 1", "2 plus 2, times 3", "(1, -2) + (3, -4)", "twenty, five plus 1",
    # A hyphen joins tens to a unit and nothing else
    "one hundred-two plus one", "one hundred-twenty plus 1", "thirty-zero plus 1", "two thousand-five plus 1",
    "one point two-five plus 1",
    "2 x! 3", "2 plus 2 x!",  # "x!" may be a factorial
    # Past 2 ** 51 a float holds nothing finer than a half
    "9007199254740991 over 3", "10000000000000001 over 3", "2251799813685248.3 plus 0",
    # Not whole, and past the float range
    "10 to the power of 400 plus 0.5",
    "$5 plus 3", "5\u20133", "2?3", '"2+2"',
])
def test_unknown_symbols_go_to_the_api(math_optimizer, question):
    assert math_optimizer.solve_math(question) == INVALID


@pytest.mark.parametrize("question", [
    "1 divided by 0 plus",
    "1 divided by 0 plus 2x - 3",
    "(1 divided by 0",
    "9 to the power of 9 to the power of 9 plus",
    "2 to the power of 4000 times -2^2",
])
def test_whole_question_is_read_before_any_arithmetic(math_optimizer, question):
    # An error is shown only for a question that makes sense as a whole;
    # anything else goes to the API
    assert math_optimizer.solve_math(question) == INVALID


def test_deeply_nested_questions_are_answered_or_go_to_the_api(math_optimizer, monkeypatch):
    # 98 levels of brackets is the deepest question MAX_TOKENS allows
    assert math_optimizer.solve_math("(" * 98 + "1+1" + ")" * 98) == 2

    def too_deep(self):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(_Parser, "expression", too_deep)
    assert math_optimizer.solve_math("(1+1)") == INVALID


@pytest.mark.parametrize("words, number", [
    ("twenty five", 25),
    ("one hundred and five", 105),
    ("three point five", 3.5),
    ("point five", 0.5),
    ("twenty five thousand three hundred", 25300),
    ("thousand", 1000),
    ("five two", None),
    ("five and six", None),
    ("point", None),
    ("one hundred hundred", None),
    ("twenty five hundred", None),
    ("hundred and", None),
])
def test_words_to_number(words, number):
    assert MathOptimizer.words_to_number(words.split()) == number


def test_a_long_run_of_letters_is_read_quickly(math_optimizer):
    # Cleaning runs on every chat message, whatever its length
    start = time.perf_counter()
    assert math_optimizer.recognize_math('a' * 200000 + ' 2 plus 2')
    assert math_optimizer.solve_math('a' * 200000 + '!') == INVALID
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("question, answer", [
    ("zero plus one", 1), ("zero point five plus one", 1.5), ("one point zero five plus one", 2.05),
])
def test_zero_on_its_own_or_after_point(math_optimizer, question, answer):
    assert math_optimizer.solve_math(question) == answer
