from transcription.local import has_hindi_evidence


def test_hinglish_detection_requires_hindi_evidence():
    assert has_hindi_evidence([("en", 0.686), ("hi", 0.198), ("ur", 0.020)])
    assert not has_hindi_evidence([("en", 0.980), ("hi", 0.005)])
    assert not has_hindi_evidence([("en", 0.560), ("ur", 0.220), ("hi", 0.170)])
