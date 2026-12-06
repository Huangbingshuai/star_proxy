from app.database import BUILTIN_DISABLED_MODEL_ALIASES, BUILTIN_MODEL_CATALOG, BUILTIN_REMOVED_MODEL_ALIASES
from app.platform_meter_registry import RULES, get_meter_rule, meter_rule_ready
from app.platform_meter_readiness import AVAILABLE_ALGORITHMS
from app.platform_tokenizer import TOKENIZER_VERSION


def test_all_builtin_model_operations_have_explicit_rules():
    excluded = set(BUILTIN_DISABLED_MODEL_ALIASES) | set(BUILTIN_REMOVED_MODEL_ALIASES)
    models = [row for row in BUILTIN_MODEL_CATALOG if row[0] not in excluded]
    assert {alias for alias, _ in RULES} == {row[0] for row in models}
    for alias, _, _, modality, protocol, _, capabilities in models:
        if modality == "text":
            expected = {name for name in ("chat", "responses") if capabilities.get(name)}
        elif modality == "image":
            expected = {"image", "image_task"} if capabilities.get("asyncTasks") else {"image"}
        elif modality == "video":
            expected = {"video"}
        elif modality == "embedding":
            expected = {"embeddings"} if capabilities.get("embeddings") else set()
            if capabilities.get("multimodal"):
                expected.add("embeddings_multimodal")
        else:
            expected = {{"speech_tts": "tts", "speech_asr": "transcription",
                         "speech_audio_generation": "audio_generation"}[protocol]}
        assert {operation for name, operation in RULES if name == alias} == expected


def test_rule_readiness_requires_algorithms_and_every_requested_price_dimension():
    rules = [{"metric": "input_tokens", "dimension": "", "unit_price_micros": 1, "unit_size": 1_000_000},
             {"metric": "output_tokens", "dimension": "", "unit_price_micros": 0, "unit_size": 1_000_000}]
    dimensions = frozenset({("input_tokens", ""), ("output_tokens", "")})
    algorithms = frozenset({TOKENIZER_VERSION})
    assert meter_rule_ready("glm-5.2", "chat", rules, required_dimensions=dimensions, available_algorithms=algorithms)
    assert not meter_rule_ready("glm-5.2", "chat", rules, required_dimensions=dimensions, available_algorithms=frozenset())
    assert not meter_rule_ready("glm-5.2", "chat", rules[:1], required_dimensions=dimensions, available_algorithms=algorithms)
    assert not meter_rule_ready("glm-5.2", "chat", rules, required_dimensions=frozenset({("input_tokens", "premium")}), available_algorithms=algorithms)
    assert not meter_rule_ready("future-model", "chat", rules, required_dimensions=dimensions, available_algorithms=algorithms)
    assert get_meter_rule("doubao-seed-translation", "chat") is None


def test_rule_readiness_rejects_missing_media_and_invalid_prices():
    alias = "vega-image-1.0-lite"
    price = {"metric": "image", "dimension": "output", "unit_price_micros": 0, "unit_size": 1}
    dimensions = frozenset({("image", "output")})
    assert not meter_rule_ready(alias, "image", [price], required_dimensions=dimensions,
                                available_algorithms=frozenset({TOKENIZER_VERSION}))
    algorithms = frozenset({TOKENIZER_VERSION, "image-items-v1"})
    assert meter_rule_ready(alias, "image", [price], required_dimensions=dimensions, available_algorithms=algorithms)
    for bad in ({**price, "unit_price_micros": None}, {**price, "unit_size": 0},
                {**price, "metric": "cached_input_tokens"}):
        assert not meter_rule_ready(alias, "image", [bad], required_dimensions=dimensions, available_algorithms=algorithms)


def test_video_and_audio_rules_require_implemented_local_duration_algorithm():
    assert "local-duration-v1" in AVAILABLE_ALGORITHMS
    for alias, operation in (("vega-1.0-lite", "video"), ("doubao-seedasr-2.0", "transcription"),
                             ("doubao-seed-audio-1.0", "audio_generation")):
        rule = get_meter_rule(alias, operation)
        assert rule is not None and rule.media_method == "local-duration-v1"
        prices = [{"metric": metric, "dimension": "", "unit_size": 1, "unit_price_micros": 0}
                  for metric in rule.required_sales_metrics]
        dimensions = frozenset((price["metric"], price["dimension"]) for price in prices)
        assert meter_rule_ready(alias, operation, prices, required_dimensions=dimensions,
                                available_algorithms=AVAILABLE_ALGORITHMS)
