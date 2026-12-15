from config_validation import canonical_profile, pcm_precision_supported


def test_pcm_precision_matrix():
    supported = {(16, 16), (16, 24), (16, 32), (24, 24), (24, 32), (32, 32)}
    for valid in (16, 24, 32):
        for container in (16, 24, 32):
            assert pcm_precision_supported(valid, container) is ((valid, container) in supported)


def test_pcm_precision_rejects_malformed_and_unsupported():
    for pair in ((12, 16), (24, 16), (32, 24), ("bad", 32), (None, 24)):
        assert pcm_precision_supported(*pair) is False


def test_profile_canonicalization_is_stable():
    assert canonical_profile(" CA_TEMPORAL_07 ") == "ca-temporal-07"
    assert canonical_profile("ca.ref.05") == "ca.ref.05"
