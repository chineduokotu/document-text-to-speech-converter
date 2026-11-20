"""Isolate platform speech drivers from the web server's threads and process."""
import os
import sys
import wave


def main():
    import pyttsx3

    output, speed = sys.argv[1], float(sys.argv[2])
    text = sys.stdin.buffer.read().decode("utf-8")
    engine = pyttsx3.init()
    engine.setProperty("rate", int(200 * speed))
    engine.save_to_file(text, output)
    engine.runAndWait()
    with wave.open(output, "rb") as audio:
        if audio.getnframes() <= 0:
            raise RuntimeError("The system speech engine produced an empty file")
    # SAPI COM callbacks can crash during interpreter teardown. The output has
    # already been closed and validated; end this dedicated child without
    # invoking Python/native finalizers. The OS releases its driver resources.
    os._exit(0)


if __name__ == "__main__":
    main()
