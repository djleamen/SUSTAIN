"""Tests for MathOptimizer, the local math path that skips the OpenAI call."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'application'))

from sustain import MathOptimizer  # noqa: E402  pylint: disable=wrong-import-position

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
    ("2 plus 2 x", 4),
    ("2 plus 2 xx", 4),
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
    # Scale words in the order w2n reads them
    ("nineteen hundred and five plus one", 1906),
    ("two million three hundred thousand and five plus one", 2300006),
    ("five million plus one", 5000001),
    ("thousand plus one", 1001),
    # An operand that starts with a sign, "(" or "."
    ("2 plus -3", -1),
    ("2 + .5", 2.5),
    ("2 times (3)", 6),
    ("(2) times 3", 6),
    ("2**3", 8),
    # A minus sign after a spaced x or a bracket
    ("ten x -10", -100),
    ("(2) x -2.5", -5.0),
    ("(10)x-1", -10),
    ("two x -two", -4),
])
def test_word_problems_are_answered_locally(math_optimizer, question, answer):
    assert math_optimizer.recognize_math(question)
    assert math_optimizer.solve_math(question) == answer


@pytest.mark.parametrize("text", [
    "state-of-the-art",
    "the box is 3 x 4 feet",
    "what is x plus 2",
    "what's the point of 2 plus 2",
    # w2n would add these up ("five two" -> 7), so they are not numbers
    "five two plus three",
    "nineteen eighty four minus four",
    "five-two plus one",
    # w2n multiplies "hundred" by one word and adds the rest, so these come
    # out wrong ("twenty five hundred" -> 200, "one hundred hundred" -> 200)
    "twenty five hundred plus one",
    "ninety-nine-hundred plus one",
    "one hundred hundred plus one",
    "three hundred two hundred plus one",
    "hundred and five plus one",
    "one thousand hundred plus one",
    # w2n counts the last scale word twice here ("one million five
    # thousand" -> 1006005)
    "one million five thousand plus one",
    # A scale word with nothing before it makes w2n raise IndexError
    "one million thousand plus one",
    "thousand-hundred plus one",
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
])
def test_float_noise_is_removed_without_losing_digits(math_optimizer, question, answer):
    assert math_optimizer.solve_math(question) == answer


def test_very_long_chains_go_to_the_api(math_optimizer):
    # Deeper than Python's parser goes: this raised RecursionError
    assert math_optimizer.solve_math("1 plus " * 20000 + "1") == INVALID


def test_long_sign_offs_are_stripped_in_one_pass(math_optimizer):
    # One word at a time over the whole message took over a minute for this
    assert math_optimizer.solve_math("2 plus 2" + " x" * 30000) == 4


def test_x_inside_words_is_not_an_operator(math_optimizer):
    assert math_optimizer.convert_ops("box 3 x 4") == "box 3 * 4"


def test_division_by_zero_is_reported(math_optimizer):
    assert math_optimizer.solve_math("what is 100 divided by 0") == "Error: division by zero"


def test_number_runs(math_optimizer):
    convert = math_optimizer.convert_numbers
    assert convert("twenty five plus five".split()) == ["25", "plus", "5"]
    assert convert("one hundred and five".split()) == ["105"]
    assert convert("five and six".split()) == ["5", "and", "6"]
    assert convert("the point".split()) == ["the", "point"]
    assert convert("three point five".split()) == ["3.5"]
    assert convert("five -two".split()) == ["5", "-", "2"]
    assert convert("one-hundred-and-five".split()) == ["105"]
    assert convert("five two".split()) == ["five", "two"]
    assert convert("twenty five thousand three hundred".split()) == ["25300"]
    assert convert("one hundred hundred".split()) == ["one", "hundred", "hundred"]
