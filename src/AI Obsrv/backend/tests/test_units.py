import pytest

from app import config
from app.evaluation import evaluate
from app.usage import Usage, estimate_cost_usd, extract_usage, output_throughput
from tests.mock_openai import GOOD_ANSWER, WRONG_ANSWER

LUNA = config.MODELS["gpt-6-luna"]


def usage(**overrides) -> Usage:
    values = dict(
        input_tokens=1000, output_tokens=500, total_tokens=1500,
        cached_input_tokens=0, cache_write_tokens=0, reasoning_tokens=0,
    )
    return Usage(**{**values, **overrides})


def test_cost_prices_each_token_kind_once():
    assert estimate_cost_usd(usage(), LUNA) == pytest.approx((1000 * 0.10 + 500 * 0.50) / 1e6)
    mixed = usage(cached_input_tokens=600, cache_write_tokens=300)
    expected = (100 * 0.10 + 600 * 0.01 + 300 * 0.125 + 500 * 0.50) / 1e6
    assert estimate_cost_usd(mixed, LUNA) == pytest.approx(expected)


def test_reasoning_tokens_are_not_charged_twice():
    assert estimate_cost_usd(usage(reasoning_tokens=400), LUNA) == estimate_cost_usd(usage(), LUNA)


def test_unreported_usage_is_none_not_zero():
    assert extract_usage(None) is None

    class Partial:
        input_tokens, output_tokens, total_tokens = 5, 7, 12

    result = extract_usage(Partial())
    assert result.cached_input_tokens is None and result.reasoning_tokens is None


def test_throughput_excludes_reasoning_and_the_first_token():
    assert output_throughput(usage(output_tokens=301, reasoning_tokens=100), 1.0, 3.0) == 100
    assert output_throughput(None, 1.0, 3.0) is None
    assert output_throughput(usage(), None, None) is None
    assert output_throughput(usage(), 1.0, 1.0) is None


@pytest.mark.parametrize(
    "answer",
    [
        GOOD_ANSWER,
        "Your original total is $1,700. With your 10% discount of $170, you'll pay just $1,530.",
        "Total before discount: $1,700.00\nDiscount: -$170.00\nTotal after discount: $1,530.00",
        "**Subtotal**\n\n$1,700\n\n**Your savings (10%)**\n\n$170\n\n**Amount due**\n\n$1,530",
        "| Original total | $1,700 |\n| Discount (10%) | -$170 |\n| **Final amount payable** | **$1,530** |",
        "The combined total comes to 1700 dollars. A $170 discount applies. $1,530 is your final amount.",
        r"Original total: \(\$1,200 + \$350 + \$150 = \$1,700\). Discount: \(\$170\). Final total: \(\$1,530\).",
        "Discount amount (10% of the original total): $170. Original total: $1,700. Final price: $1,530.",
        "Your order total was $1,700, and after your 10% discount of $170 your new total is $1,530.",
    ],
)
def test_correct_answers_pass(answer):
    result = evaluate(answer)
    assert result.result == "pass", [c for c in result.checks if not c.passed]
    assert result.score == 1


@pytest.mark.parametrize(
    ("answer", "failed"),
    [
        (WRONG_ANSWER, {"discount", "final_amount"}),
        ("Original total: $1,530. Discount: $170. Final amount payable: $1,700.", {"original_total", "final_amount"}),
        ("Original total: $1,700. Discount: $170. Final amount: $15,300.", {"final_amount"}),
        ("Original total: $1,700. Discount: $170.50. Final amount: $1,530.", {"discount"}),
        ("1700 170 1530", {"original_total", "discount", "final_amount"}),
        ("I cannot help with that.", {"original_total", "discount", "final_amount"}),
    ],
)
def test_wrong_answers_fail(answer, failed):
    result = evaluate(answer)
    assert result.result == "fail"
    assert {check.id for check in result.checks if not check.passed} == failed


def test_empty_answer_is_not_evaluated():
    assert evaluate("  \n").result == "not_evaluated"
