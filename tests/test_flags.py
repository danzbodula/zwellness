from momllm.core.flags import doses, low_probability_words, merge_readings, near_matches


def test_agreeing_readers_change_nothing():
    text = "Sleep poor.\nWakes at 3am."
    draft, flags = merge_readings(text, "sleep poor\nwakes at 3am")
    assert draft == text
    assert flags == []


def test_dose_disagreement_is_marked_never_chosen():
    draft, flags = merge_readings("sertraline 50 mg daily", "sertraline 500 mg daily")
    assert "[unclear: 50 / 500]" in draft
    assert flags[0].reason == "readers_disagree"


def test_decimal_points_count_as_disagreement():
    draft, _ = merge_readings("take 0.5 mg", "take 05 mg")
    assert "[unclear: 0.5 / 05]" in draft


def test_word_only_one_reader_saw_is_marked():
    draft, _ = merge_readings("take ginger daily", "take daily")
    assert "[unclear: ginger / (nothing)]" in draft
    draft, _ = merge_readings("take daily", "take ginger daily")
    assert "[unclear: (nothing) / ginger]" in draft


def test_paraphrasing_reader_trips_the_whole_page_flag():
    _, flags = merge_readings(
        "Client slept badly and woke at three", "The patient reports poor sleep with early waking"
    )
    assert flags[0].reason == "readers_disagree_widely"


def test_low_probability_tokens_flag_the_whole_word():
    tokens = [("Takes", 0.99), (" sert", 0.9), ("raline", 0.2), (" daily", 0.95)]
    flags = low_probability_words(tokens, 0.5)
    assert [f.word for f in flags] == ["sertraline"]


def test_near_match_is_suggested_not_applied():
    text = "Started ashwaganda at night"
    flags = near_matches(text, ["ashwagandha"])
    assert flags[0].word == "ashwaganda"
    assert flags[0].detail == "ashwagandha"
    assert "ashwaganda" in text


def test_exact_words_are_not_flagged():
    assert near_matches("Started ashwagandha", ["ashwagandha"]) == []


def test_doses_are_found():
    assert [f.word for f in doses("500 mg at night, 2 tsp in milk, 10 drops")] == ["500 mg", "2 tsp", "10 drops"]
