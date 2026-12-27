import pytest

from recapbot.counting import count_message, is_hidden, is_interesting, split_words


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Bro, that GAME was good!!", ["bro", "that", "game", "was", "good"]),
        ("don't don\u2019t 'quoted'", ["don't", "don't", "quoted"]),
        ("snake_case and-dashes a/b", ["snake", "case", "and", "dashes", "a", "b"]),
        ("caf\u00e9 cafe\u0301", ["caf\u00e9", "caf\u00e9"]),
        ("\u041f\u0440\u0438\u0432\u0435\u0442 \u043c\u0438\u0440", ["\u043f\u0440\u0438\u0432\u0435\u0442", "\u043c\u0438\u0440"]),
        ("\u0939\u093f\u0928\u094d\u0926\u0940 \u092d\u093e\u0937\u093e", ["\u0939\u093f\u0928\u094d\u0926\u0940", "\u092d\u093e\u0937\u093e"]),
        ("555 1234 b2b", ["b2b"]),
        ("a" * 31, []),
        ("", []),
    ],
)
def test_split_words(text, expected):
    assert split_words(text) == expected


@pytest.mark.parametrize(
    "junk",
    [
        "https://example.com/some/page?q=words",
        "www.example.com/words",
        "someone@example.com",
        "<@123456> <@!123456> <@&123456> <#123456>",
        "<t:1700000000:R> </recap show:123456>",
        "<:custom_name:123456> <a:dancing:123456>",
        "`inline code`",
        "```py\nprint('code block')\n```",
        "\U0001f602\U0001f602 \u2764\ufe0f",
    ],
)
def test_non_words_are_not_counted(junk):
    assert dict(count_message(f"before {junk} after").words) == {"before": 1, "after": 1}


def test_emojis_are_counted():
    assert count_message("nice \U0001f602\U0001f602 <:pog:123> <a:wave:456>").emojis == 4


def test_question_marks_in_links_are_not_questions():
    assert count_message("are you coming?").is_question
    assert not count_message("look https://example.com/?a=b").is_question


def test_all_caps_needs_more_than_a_short_word():
    assert count_message("WHY WOULD YOU DO THAT").is_all_caps
    assert not count_message("LOL").is_all_caps
    assert not count_message("Why WOULD you").is_all_caps
    assert not count_message("12345 !!!").is_all_caps


def test_filler_and_hidden_words_are_not_interesting():
    assert is_interesting("pizza")
    assert not is_interesting("the")
    assert not is_interesting("dont")
    assert not is_interesting("secret", frozenset({"secret"}))
    assert is_hidden("secrets", frozenset({"secret"}))
