from app import lang, numbers


def test_telugu_and_hindi_number_words_become_digits():
    assert numbers.normalize("aidu vandalu pampu") == "500 (aidu vandalu) pampu"
    assert numbers.normalize("paanch sau rupaye bhejo").startswith("500 (paanch sau)")
    assert numbers.normalize("rendu veyyi aidu vandalu") == "2500 (rendu veyyi aidu vandalu)"
    assert numbers.normalize("ఐదు వందలు") == "500 (ఐదు వందలు)"
    assert numbers.normalize("पाँच सौ") == "500 (पाँच सौ)"
    assert numbers.normalize("do lakh") == "200000 (do lakh)"


def test_ordinary_text_is_never_changed():
    for t in ("what do you want", "open youtube", "pay 500 rupees", "padi", "ek baat", ""):
        assert numbers.normalize(t) == t


def test_reply_language_follows_the_current_message():
    assert lang.detect("Open yt") == "en-IN"
    assert lang.detect("aidu vandalu entha") == "te-IN"          # romanised Telugu is Telugu, not English
    assert lang.detect("kitna paisa hai") == "hi-IN"
    assert lang.detect("నాకు డబ్బు కావాలి") == "te-IN"
    assert lang.detect("मुझे पैसे चाहिए") == "hi-IN"
    assert "CURRENT message is in English" in lang.prompt("Open yt")
    assert "Telugu" in lang.prompt("aidu vandalu entha") and "never change a number" in lang.prompt("aidu vandalu entha")


def test_tens_in_telugu_and_hindi():
    assert numbers.normalize("pachaas hazaar") == "50000 (pachaas hazaar)"
    assert numbers.normalize("ఇరవై వేలు") == "20000 (ఇరవై వేలు)"
    assert numbers.normalize("aidu vandalu pachaas").startswith("550 (aidu vandalu pachaas)")
