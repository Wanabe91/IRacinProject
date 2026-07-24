"""OAuth2 grants iRacing: маскировка секретов, форма запроса, разбор ответа."""

from __future__ import annotations

import pytest

from iracing_coach.webdata import oauth


def test_mask_matches_documented_algorithm():
    # base64(sha256(secret + identifier.strip().lower())) — вектор посчитан вручную.
    assert oauth.mask("s3cret", "Me@Example.COM ") == "8oVnuyrcZNqC1R1/Gu7jU9/oiCPicKd04sJEwLEfwAE="
    assert oauth.mask("shh", "ABC-123") == "Z07bYwQ8sCSbz6fIJvqoavQqkyhCLDAPVMb6o0MQZuI="


def test_mask_normalizes_identifier_case_and_whitespace():
    assert oauth.mask("x", "ABC") == oauth.mask("x", "  abc ")


def test_invalid_grant_is_a_webdataerror_subtype():
    assert issubclass(oauth.InvalidGrantError, oauth.WebDataError)
