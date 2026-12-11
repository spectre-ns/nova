"""What a passphrase must be (``CredentialsMixin._passphrase_problem``): a few words, long enough, not absurdly
long, not one repeated character and not the person's own id; and it is set only by the person it belongs to."""

import pytest

from conftest import M
from nova.hub import Denied, Invalid


def test_a_passphrase_that_is_too_short_long_or_easy_to_guess_is_refused_in_words_and_stores_nothing(hub):
    amara = M(hub, "amara")
    for words, said in (
            ("short words", "a passphrase is at least 12 characters: a few words you will remember"),
            (None, "a passphrase is at least 12 characters"),
            ("long words " * 100, "that passphrase is too long"),
            ("aaaaaaaaaaaaaaaaaa", "that passphrase is too easy to guess: use a few words, not your id or one repeated "
                                   "character"),
            ("abab abab abab abab", "too easy to guess"),   # four different characters, and a space
            ("my AMARA pass phrase", "too easy to guess")):  # her own id, in any case
        with pytest.raises(Invalid) as bad:
            hub.set_passphrase(amara, "amara", words)
        assert said in str(bad.value), (words, str(bad.value))
        assert not hub.has_passphrase("amara")
    hub.set_passphrase(amara, "amara", "harbour light burning bright")   # a few words is taken
    assert hub.has_passphrase("amara")


def test_a_passphrase_is_one_to_a_person_and_a_name_in_it_is_only_refused_for_that_person(hub):
    with pytest.raises(Denied):  # not set for another, not even by a member admin
        hub.set_passphrase(M(hub, "amara"), "liam", "harbour light burning bright")
    liam = M(hub, "liam")
    hub.set_passphrase(liam, "liam", "the amara lighthouse keeper")   # another person's id is no reason to refuse
    assert hub.has_passphrase("liam")
    with pytest.raises(Invalid) as bad:
        hub.set_passphrase(liam, "liam", "the liam lighthouse keeper", current="the amara lighthouse keeper")
    assert "too easy to guess" in str(bad.value)
