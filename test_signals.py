"""
test_signals.py — standalone calibration harness for the detection engine.

Run this directly to see how the three signals score the four canonical test
inputs from the project brief (clearly-AI, clearly-human, and two borderline
cases). It does NOT need the Flask server running.

    python test_signals.py

If GROQ_API_KEY is set in your environment (or .env), the LLM signal runs for
real and you will see genuine llm_score values — copy two rows from the table
below straight into the "Confidence scoring" section of your README as your two
example submissions. If no key is present, the LLM signal reports "unavailable"
and the engine falls back to its two-signal degraded mode (clearly labelled).
"""

from dotenv import load_dotenv
import detection

load_dotenv()

TEST_INPUTS = {
    "Clearly AI-generated": (
        "Artificial intelligence represents a transformative paradigm shift in "
        "modern society. It is important to note that while the benefits of AI "
        "are numerous, it is equally essential to consider the ethical "
        "implications. Furthermore, stakeholders across various sectors must "
        "collaborate to ensure responsible deployment."
    ),
    "Clearly human-written": (
        "ok so i finally tried that new ramen place downtown and honestly? "
        "underwhelming. the broth was fine but they put WAY too much sodium in "
        "it and i was thirsty for like three hours after. my friend got the "
        "spicy version and said it was better. probably won't go back unless "
        "someone drags me there"
    ),
    "Borderline: formal human": (
        "The relationship between monetary policy and asset price inflation has "
        "been extensively studied in the literature. Central banks face a "
        "fundamental tension between their mandate for price stability and the "
        "unintended consequences of prolonged low interest rates on equity and "
        "real estate valuations."
    ),
    "Borderline: edited AI": (
        "I've been thinking a lot about remote work lately. There are genuine "
        "tradeoffs — flexibility and no commute on one side, isolation and "
        "blurred work-life boundaries on the other. Studies show productivity "
        "varies widely by individual and role type."
    ),
}


def main() -> None:
    print("=" * 78)
    print("  Provenance Guard — signal calibration")
    print("=" * 78)

    header = f"{'input':26} {'llm':>6} {'style':>7} {'lex':>6} {'CONF':>7} {'attribution':>13}"
    print(header)
    print("-" * 78)

    for name, text in TEST_INPUTS.items():
        result = detection.classify_text(text)
        s = result["signals"]
        llm = "n/a" if s["llm_score"] is None else f"{s['llm_score']:.2f}"
        print(f"{name:26} {llm:>6} {s['stylometric_score']:7.3f} "
              f"{s['lexical_score']:6.3f} {result['confidence']:7.3f} "
              f"{result['attribution']:>13}")

    print("-" * 78)
    mode = "FULL (Groq active)" if detection.llm_signal("test")["available"] \
        else "DEGRADED (no GROQ_API_KEY — set it to activate signal 1)"
    print(f"  mode: {mode}")
    print("=" * 78)

    # Full label text for the two most separated cases, ready for the README.
    print("\nExample transparency labels:\n")
    for name in ("Clearly AI-generated", "Clearly human-written"):
        r = detection.classify_text(TEST_INPUTS[name])
        print(f"  {name}  (confidence {r['confidence']:.3f}):")
        print(f"    {r['label']}\n")


if __name__ == "__main__":
    main()
