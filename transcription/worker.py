import json
import sys
from time import perf_counter

from transcription.local import FasterWhisper


def transcribe(pcm, rate, language, device, provider=None, *, model=None):
    if len(pcm) < rate // 2:
        return {"error": "Recording was too short."}
    if not any(pcm):
        return {"text": "", "seconds": 0}
    start = perf_counter()
    if provider is None:
        try:
            provider = FasterWhisper(model, device)
        except Exception as error:  # noqa: BLE001 - keep private data out of logs
            return load_error(device, error)
    try:
        transcript = provider.transcribe(pcm, rate, language or None)
    except Exception:  # noqa: BLE001 - keep private data out of logs
        if device == "cuda":
            return {
                "error": "NVIDIA GPU transcription failed. Check CUDA or select CPU in Settings."
            }
        return {"error": "Local transcription failed."}
    return {"text": transcript, "seconds": perf_counter() - start, "device": device}


def load_error(device, error):
    if device == "cuda" and isinstance(error, RuntimeError):
        return {
            "error": "Could not start NVIDIA GPU inference. Check CUDA or select CPU in Settings."
        }
    return {"error": "Could not load the local model. Check the cache or model folder."}


def main():
    model, rate, language, *options = sys.argv[1:]
    device = options[0] if options else "cpu"
    return transcribe(sys.stdin.buffer.read(), int(rate), language, device, model=model)


def serve(model):
    source = sys.stdin.buffer
    try:
        provider = FasterWhisper(model, "cuda")
        provider.warm_up()
    except Exception as error:  # noqa: BLE001 - keep private data out of logs
        print(json.dumps(load_error("cuda", error)), flush=True)
        return

    print('{"ready": true}', flush=True)
    # Each request is one JSON header followed by exactly that many PCM bytes.
    for header in iter(source.readline, b""):
        size, rate, language = json.loads(header)
        pcm = source.read(size)
        if len(pcm) != size:
            return
        print(json.dumps(transcribe(pcm, rate, language, "cuda", provider)), flush=True)
        del pcm


def run():
    if sys.argv[1] == "--resident":
        serve(sys.argv[2])
    else:
        print(json.dumps(main()))


if __name__ == "__main__":
    run()
