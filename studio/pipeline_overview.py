"""Published signal-chain order and implementation state for Studio.

The catalog describes the actual PCM/DSD runtime path. Noise reduction is
tracked separately: the offline Sandbox prototype is not a runtime denoiser.
"""

PIPELINE_ORDERS = {
    "pcm_dsp": ["input", "ring_buffer", "eq", "fir", "asrc", "gain", "dither", "quantizer", "output"],
    "pcm_to_dsd": ["input", "ring_buffer", "eq", "fir", "asrc", "gain", "halfband", "mod", "dop", "output"],
    "direct_bypass": ["input", "ring_buffer", "direct", "output"],
    "direct_to_dsd": ["input", "ring_buffer", "direct", "halfband", "mod", "dop", "output"],
    "pcm_direct": ["input", "pcm_direct", "output"],
}

PIPELINE_BYPASSED = {
    "pcm_dsp": ["halfband", "mod", "dop"],
    "pcm_to_dsd": ["dither", "quantizer"],
    "direct_bypass": ["eq", "fir", "asrc", "gain", "dither", "quantizer", "halfband", "mod", "dop"],
    "direct_to_dsd": ["eq", "fir", "asrc", "gain", "dither", "quantizer"],
    "pcm_direct": ["ring_buffer", "eq", "fir", "asrc", "gain", "dither", "quantizer", "halfband", "mod", "dop"],
}

COMPONENT_IMPLEMENTATION = {
    "ring_buffer": "implemented",
    "eq": "implemented",
    "fir": "implemented",
    "asrc": "implemented",
    "gain": "implemented",
    "dither": "implemented",
    "quantizer": "implemented",
    "halfband": "implemented",
    "mod": "implemented",
    "dop": "implemented",
    "noise_reduction": "not-implemented",
    "direct_bypass": "implemented",
    "pcm_direct": "sandbox-only",
    "pcm_direct_clock_compensation": "not-implemented",
}


def pipeline_catalog() -> dict:
    return {
        "orders": {key: list(value) for key, value in PIPELINE_ORDERS.items()},
        "bypassed": {key: list(value) for key, value in PIPELINE_BYPASSED.items()},
        "components": dict(COMPONENT_IMPLEMENTATION),
        "dither_position": "after-gain-before-final-pcm-quantizer",
        "dither_pcm_only": True,
        "noise_reduction_implemented": False,
        "noise_reduction_reason": "Il denoiser log-MMSE esiste solo come prototipo offline Sandbox; il runtime Engine non applica NR.",
        "noise_reduction_sandbox_prototype": True,
        "pcm_direct_runtime": False,
        "clock_compensation_runtime": False,
        "source": "dsp-evolution/src/dsp.hpp and chronaura.cpp",
    }
